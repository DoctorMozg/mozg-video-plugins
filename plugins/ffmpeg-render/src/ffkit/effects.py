"""The effect catalogue and the side file that lays effects on shots and joints.

An effect is data: a transition between two pictures (an xfade), a shot effect (filters on one
take) or a sound. Entries live in `data/effects.json`; this module reads them, checks the side
file against them and expands their filter templates into text. Nothing here runs ffmpeg."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from ffkit.errors import ManifestError

CATALOGUE = Path(__file__).resolve().parents[2] / "data" / "effects.json"
JOINT_SEPARATOR = ">"
KINDS = ("transition", "shot", "audio")
# The speeds a use of a retime effect may state: a ramp outside them is a different effect.
RETIME_SPEEDS = (0.25, 4.0)
# Sounds made by ffmpeg itself, so that an effect needs no sound file. `{dur}` is the length in
# seconds and `{half}` half of it; the noise is seeded, so a render repeats.
SFX = {
    "whoosh": (
        "anoisesrc=d={dur}:c=pink:r={rate}:seed=5,highpass=f=400,lowpass=f=7000,"
        "afade=t=in:d={half}:curve=qsin,afade=t=out:st={half}:d={half}:curve=qsin"
    ),
    "hit": ("sine=f=55:r={rate}:d={dur},afade=t=out:d={dur}:curve=exp,lowpass=f=160"),
}


@dataclass(frozen=True)
class Layer:
    """A second picture blended over the shot: its own filtered copy (`source` self), or a
    generated source. `chain` filters the layer in RGB before it is blended."""

    source: str
    chain: tuple[str, ...]
    mode: str
    # The name of the param that holds the blend opacity.
    opacity: str


@dataclass(frozen=True)
class SoundSpec:
    sfx: str
    lead_s: float
    gain_db: float
    duration_s: float


@dataclass(frozen=True)
class Effect:
    effect_id: str
    kind: Literal["transition", "shot", "audio"]
    description: str
    duration_s: float
    params: Mapping[str, float]
    requires: tuple[str, ...]
    deterministic: bool
    transition: str | None = None
    # An xfade expression for `transition` "custom", with {param} fields; ffmpeg's own dips and
    # zoom are not centred on the cut, so the ones that need a peak on it are written out. No
    # st() or ld(): xfade's slice threads share them and a render then differs from run to run.
    expr: str | None = None
    # The colour a transition dips through at its peak, for the checks of the render.
    dip: Literal["black", "white"] | None = None
    # Where inside a transition its visual peak falls, as a share of its length.
    peak_at: float = 0.5
    video: tuple[str, ...] = ()
    video_post: tuple[str, ...] = ()
    layer: Layer | None = None
    # Segments of a retime as (share of the shot's length, speed).
    retime: tuple[tuple[float, float], ...] = ()
    sound: SoundSpec | None = None


@dataclass(frozen=True)
class AppliedEffect:
    """An effect with the parameters and length one use of it asked for."""

    effect: Effect
    params: Mapping[str, float] = field(default_factory=dict)
    duration_s: float = 0.0
    # Segments a use of the effect states itself, in place of the entry's own.
    retime_use: tuple[tuple[float, float], ...] = ()

    @property
    def retime(self) -> tuple[tuple[float, float], ...]:
        return self.retime_use or self.effect.retime


@dataclass(frozen=True)
class Joint:
    """A transition between two main-line pieces: `frames` long, centred on their cut."""

    frames: int
    applied: AppliedEffect

    @property
    def head(self) -> int:
        """Frames before the cut, played from the head of the picture that comes in, so that the
        peak at `peak_at` of the joint falls on the cut frame."""
        return peak_head(self.frames, self.applied.effect.peak_at)

    @property
    def peak_lead(self) -> float:
        """Frames the visual peak falls before the cut, within half a frame either way."""
        return self.head - self.frames * self.applied.effect.peak_at

    @property
    def tail(self) -> int:
        """Frames after the cut, played from the tail of the picture that goes out."""
        return self.frames - self.head


def peak_head(frames: int, peak_at: float) -> int:
    """Frames in front of the cut for a transition of `frames` whose peak is at `peak_at`: the
    peak lands on the cut frame, half-frames rounding toward the earlier one."""
    return math.ceil(frames * peak_at - 0.5 - 1e-9)


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ManifestError(f"{where} must be a number, got {value!r}")
    return float(value)


def _strings(entry: Mapping[str, Any], key: str, where: str) -> tuple[str, ...]:
    found = entry.get(key, [])
    if not isinstance(found, list) or not all(isinstance(each, str) for each in found):
        raise ManifestError(f"{where}: {key} must be a list of strings")
    return tuple(found)


def _layer(entry: Mapping[str, Any], where: str) -> Layer | None:
    raw = entry.get("layer")
    if raw is None:
        return None
    return Layer(
        str(raw["source"]),
        _strings(raw, "chain", where),
        str(raw.get("mode", "screen")),
        str(raw["opacity"]),
    )


def _sound(entry: Mapping[str, Any], where: str) -> SoundSpec | None:
    raw = entry.get("audio")
    if raw is None:
        return None
    name = str(raw["sfx"])
    if name not in SFX:
        raise ManifestError(f"{where}: unknown sfx {name!r}, the sounds are {', '.join(SFX)}")
    return SoundSpec(
        name,
        _number(raw.get("lead_s", 0.0), f"{where}: audio lead_s"),
        _number(raw.get("gain_db", 0.0), f"{where}: audio gain_db"),
        _number(raw.get("duration_s", 0.4), f"{where}: audio duration_s"),
    )


def _effect(entry: Mapping[str, Any]) -> Effect:
    effect_id = str(entry["id"])
    where = f"effect {effect_id}"
    kind = entry.get("kind")
    if kind not in KINDS:
        raise ManifestError(f"{where}: kind must be one of {', '.join(KINDS)}, got {kind!r}")
    params = {
        key: _number(value, f"{where}: param {key}")
        for key, value in dict(entry.get("params", {})).items()
    }
    retime = tuple(
        (_number(share, where), _number(speed, where)) for share, speed in entry.get("retime", [])
    )
    peak_at = _number(entry.get("peak_at", 0.5), f"{where}: peak_at")
    if not 0 < peak_at < 1:
        raise ManifestError(f"{where}: peak_at must lie between 0 and 1, got {peak_at:g}")
    expr, dip = entry.get("expr"), entry.get("dip")
    if (expr is None) != (entry.get("transition") != "custom"):
        raise ManifestError(f"{where}: an expr goes with the transition custom, and only there")
    if dip not in (None, "black", "white"):
        raise ManifestError(f"{where}: dip must be black or white, got {dip!r}")
    return Effect(
        effect_id,
        cast("Literal['transition', 'shot', 'audio']", kind),
        str(entry.get("description", "")),
        _number(entry.get("duration_s", 0.0), f"{where}: duration_s"),
        params,
        _strings(entry, "requires", where),
        bool(entry.get("deterministic", True)),
        transition=entry.get("transition"),
        expr=expr,
        dip=dip,
        peak_at=peak_at,
        video=_strings(entry, "video", where),
        video_post=_strings(entry, "video_post", where),
        layer=_layer(entry, where),
        retime=retime,
        sound=_sound(entry, where),
    )


class Catalogue:
    """The shipped effects by id."""

    def __init__(self, effects: list[Effect]) -> None:
        ids = [each.effect_id for each in effects]
        if len(set(ids)) != len(ids):
            raise ManifestError("the effect catalogue repeats an id")
        self._by_id = {each.effect_id: each for each in effects}

    @classmethod
    def load(cls, path: Path = CATALOGUE) -> Catalogue:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ManifestError(f"the effect catalogue {path} cannot be read: {error}") from error
        return cls([_effect(entry) for entry in document["effects"]])

    def __iter__(self) -> Iterator[Effect]:
        return iter(self._by_id.values())

    def get(self, effect_id: str, where: str, kind: str | None = None) -> Effect:
        found = self._by_id.get(effect_id)
        if found is None:
            raise ManifestError(
                f"{where}: unknown effect {effect_id!r}; `ffkit effects list` names them"
            )
        if kind is not None and found.kind not in kind.split("|"):
            raise ManifestError(f"{where}: {effect_id} is a {found.kind} effect, not a {kind} one")
        return found

    def apply(self, spec: object, where: str, kind: str) -> AppliedEffect:
        """One use of an effect from the side file: an id, or an object with `effect` and
        optional `params` and `duration_s`."""
        if isinstance(spec, str):
            spec = {"effect": spec}
        if not isinstance(spec, dict) or "effect" not in spec:
            raise ManifestError(f"{where}: an effect is an id or an object with an `effect` key")
        unknown = set(spec) - {"effect", "params", "duration_s", "retime"}
        if unknown:
            raise ManifestError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
        effect = self.get(str(spec["effect"]), where, kind)
        params = dict(effect.params)
        for key, value in dict(spec.get("params", {})).items():
            if key not in params:
                names = ", ".join(params) or "none"
                raise ManifestError(f"{where}: {effect.effect_id} has no param {key!r} ({names})")
            params[key] = _number(value, f"{where}: param {key}")
        length = effect.duration_s
        if "duration_s" in spec:
            length = _number(spec["duration_s"], f"{where}: duration_s")
            if length <= 0:
                raise ManifestError(f"{where}: duration_s must be positive, got {length}")
        return AppliedEffect(effect, params, length, self._retime_use(spec, effect, where))

    @staticmethod
    def _retime_use(
        spec: Mapping[str, Any], effect: Effect, where: str
    ) -> tuple[tuple[float, float], ...]:
        if "retime" not in spec:
            return ()
        if not effect.retime:
            raise ManifestError(f"{where}: {effect.effect_id} has no retime to state")
        raw = spec["retime"]
        if not isinstance(raw, list) or not raw:
            raise ManifestError(f"{where}: retime is a list of [share, speed] pairs")
        segments = []
        for pair in raw:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ManifestError(f"{where}: a retime segment is [share, speed], got {pair!r}")
            share, speed = _number(pair[0], f"{where}: retime share"), _number(pair[1], where)
            if share <= 0 or not RETIME_SPEEDS[0] <= speed <= RETIME_SPEEDS[1]:
                low, high = RETIME_SPEEDS
                raise ManifestError(
                    f"{where}: retime share must be positive and speed within {low:g} to "
                    f"{high:g}, got [{share:g}, {speed:g}]"
                )
            segments.append((share, speed))
        return tuple(segments)


@dataclass(frozen=True)
class Selections:
    """What the side file lays on the film: effects of a shot by id, one per joint by
    (outgoing, incoming) ids."""

    shots: Mapping[str, tuple[AppliedEffect, ...]] = field(default_factory=dict)
    joints: Mapping[tuple[str, str], AppliedEffect] = field(default_factory=dict)


def load_selections(path: Path, catalogue: Catalogue) -> Selections:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ManifestError(f"effects file {path} cannot be read: {error}") from error
    except json.JSONDecodeError as error:
        raise ManifestError(f"effects file {path} is not JSON: {error}") from error
    if not isinstance(document, dict):
        raise ManifestError(f"effects file {path} must be an object keyed by shot id or joint")
    shots: dict[str, tuple[AppliedEffect, ...]] = {}
    joints: dict[tuple[str, str], AppliedEffect] = {}
    for key, value in document.items():
        where = f"effects {key}"
        if JOINT_SEPARATOR in key:
            out, _, into = key.partition(JOINT_SEPARATOR)
            joints[(out.strip(), into.strip())] = catalogue.apply(value, where, "transition")
        else:
            uses = value if isinstance(value, list) else [value]
            shots[key] = tuple(catalogue.apply(each, where, "shot|audio") for each in uses)
    return Selections(shots, joints)


def seconds_text(value: float) -> str:
    return f"{value:.6f}"


_FIELD = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def expand(template: str, values: Mapping[str, object], where: str) -> str:
    """The template with each {name} replaced; a name nothing defines is an error, not text."""

    def replace(found: re.Match[str]) -> str:
        name = found.group(1)
        if name not in values:
            raise ManifestError(f"{where}: the template {template!r} uses unknown {{{name}}}")
        value = values[name]
        return seconds_text(value) if isinstance(value, float) else str(value)

    return _FIELD.sub(replace, template)


def sfx_source(name: str, duration_s: float, rate: int) -> str:
    values = {"dur": duration_s, "half": duration_s / 2, "rate": rate}
    return expand(SFX[name], values, f"sfx {name}")


def missing_filters(applied: list[AppliedEffect], available: set[str]) -> list[str]:
    needed = {name for each in applied for name in each.effect.requires}
    return sorted(needed - available)


def effect_row(effect: Effect) -> str:
    extra = f"  params: {dict(effect.params)}" if effect.params else ""
    seconds = f"{effect.duration_s:g} s" if effect.duration_s else "-"
    return f"{effect.effect_id:<14} {effect.kind:<10} {seconds:>7}  {effect.description}{extra}"
