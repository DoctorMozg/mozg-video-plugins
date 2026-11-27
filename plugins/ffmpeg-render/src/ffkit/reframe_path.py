"""Crop paths: where a window of the output's aspect sits in the source over time, as keyframes per
shot. Pure: the analysis writes them, the render compiles them into a `crop` filter."""

from __future__ import annotations

import itertools
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ffkit.errors import ManifestError

LOG = logging.getLogger(__name__)

SCHEMA = "ffkit-reframe/1"
ALL_SHOTS = "*"
# Beyond any real file: a fixed crop has one shot that never ends.
ENDLESS_S = 1.0e6


@dataclass(frozen=True)
class Key:
    """The crop window's top-left corner in source pixels at `t` seconds of the source file."""

    t: float
    x: float
    y: float


@dataclass(frozen=True)
class CropShot:
    """A window of `w` x `h` source pixels moving between keys, from `start` to `end` seconds."""

    start: float
    end: float
    w: int
    h: int
    keys: tuple[Key, ...]

    def __post_init__(self) -> None:
        if self.w < 2 or self.h < 2:
            raise ValueError(f"a crop window is at least 2x2 pixels, got {self.w}x{self.h}")
        if not self.keys or any(a.t >= b.t for a, b in zip(self.keys, self.keys[1:], strict=False)):
            raise ValueError("a crop shot needs keys in rising time order")

    def at(self, t: float) -> tuple[float, float]:
        """The corner at `t`, held at the first and last key outside them."""
        keys = self.keys
        if t <= keys[0].t:
            return keys[0].x, keys[0].y
        for before, after in itertools.pairwise(keys):
            if t <= after.t:
                part = (t - before.t) / (after.t - before.t)
                return before.x + (after.x - before.x) * part, before.y + (
                    after.y - before.y
                ) * part
        return keys[-1].x, keys[-1].y


@dataclass(frozen=True)
class Reframe:
    """The crop of one source file; `source_size` is the picture as shown, after any rotation,
    None for a fixed window that names no source."""

    shots: tuple[CropShot, ...]
    source_size: tuple[int, int] | None = None

    def shot_at(self, t: float) -> CropShot:
        """The shot that holds source time `t`; the first and last extend past their ends."""
        found = self.shots[0]
        for each in self.shots[1:]:
            if each.start <= t:
                found = each
        return found

    def split(self, begin: float, end: float) -> list[tuple[CropShot, float, float]]:
        """The stretch of source time `begin` to `end` cut at the starts of the shots inside it."""
        edges = [each.start for each in self.shots[1:] if begin < each.start < end]
        bounds = [begin, *edges, end]
        return [
            (self.shot_at(low), low, high) for low, high in itertools.pairwise(bounds) if high > low
        ]


def fixed(x: float, y: float, w: int, h: int) -> Reframe:
    return Reframe((CropShot(0.0, ENDLESS_S, w, h, (Key(0.0, x, y),)),))


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ManifestError(f"{where} must be a number, got {value!r}")
    return float(value)


def parse_path(document: object, where: str) -> Reframe:
    """A crop path file's content; the schema, keys and sizes are checked."""
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ManifestError(f"{where}: not a {SCHEMA} crop path file")
    listed = document.get("shots")
    if not isinstance(listed, list) or not listed:
        raise ManifestError(f"{where}: a crop path needs a non-empty list of shots")
    shots = []
    for index, entry in enumerate(listed):
        label = f"{where}: shot {index}"
        if not isinstance(entry, dict) or not isinstance(entry.get("keys"), list):
            raise ManifestError(f"{label} must be an object with keys")
        keys = tuple(
            Key(
                _number(k.get("t") if isinstance(k, dict) else None, f"{label} key t"),
                _number(k.get("x") if isinstance(k, dict) else None, f"{label} key x"),
                _number(k.get("y") if isinstance(k, dict) else None, f"{label} key y"),
            )
            for k in entry["keys"]
        )
        try:
            shots.append(
                CropShot(
                    _number(entry.get("start"), f"{label} start"),
                    _number(entry.get("end"), f"{label} end"),
                    int(_number(entry.get("w"), f"{label} w")),
                    int(_number(entry.get("h"), f"{label} h")),
                    keys,
                )
            )
        except ValueError as error:
            raise ManifestError(f"{label}: {error}") from error
    if any(a.start >= b.start for a, b in itertools.pairwise(shots)):
        raise ManifestError(f"{where}: shots must start in rising order")
    size = None
    if "src_w" in document or "src_h" in document:
        size = (
            int(_number(document.get("src_w"), f"{where} src_w")),
            int(_number(document.get("src_h"), f"{where} src_h")),
        )
    return Reframe(tuple(shots), size)


def path_document(
    reframe: Reframe, source: str, aspect: str, extra: Mapping[str, object] | None = None
) -> dict[str, object]:
    assert reframe.source_size is not None
    document: dict[str, object] = {
        "schema": SCHEMA,
        "source": source,
        "src_w": reframe.source_size[0],
        "src_h": reframe.source_size[1],
        "aspect": aspect,
        **(extra or {}),
        "shots": [
            {
                "start": round(each.start, 3),
                "end": round(each.end, 3),
                "w": each.w,
                "h": each.h,
                "keys": [
                    {"t": round(k.t, 3), "x": round(k.x, 2), "y": round(k.y, 2)} for k in each.keys
                ],
            }
            for each in reframe.shots
        ],
    }
    return document


def load_reframes(path: Path) -> dict[str, Reframe]:
    """Reads a `--reframe` file: {"<shot_id or *>": "<crop path file>" | {"x","y","w","h"}}. A path
    file is looked up beside this file when its name is relative."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ManifestError(f"reframe file {path} cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise ManifestError(f"reframe file {path} must hold a JSON object")
    found: dict[str, Reframe] = {}
    for key, entry in document.items():
        where = f"{path.name}[{key}]"
        if isinstance(entry, str):
            target = Path(entry) if Path(entry).is_absolute() else path.parent / entry
            try:
                content = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ManifestError(
                    f"{where}: crop path {target} cannot be read: {error}"
                ) from error
            found[key] = parse_path(content, str(target))
        elif isinstance(entry, dict):
            try:
                found[key] = fixed(
                    _number(entry.get("x"), f"{where}.x"),
                    _number(entry.get("y"), f"{where}.y"),
                    int(_number(entry.get("w"), f"{where}.w")),
                    int(_number(entry.get("h"), f"{where}.h")),
                )
            except ValueError as error:
                raise ManifestError(f"{where}: {error}") from error
        else:
            raise ManifestError(f"{where} must be a crop path file name or an object x, y, w, h")
    LOG.info("reframe: %d entr(ies) from %s", len(found), path)
    return found


def _num(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") if value else "0"


def _lerp(t0: float, a: float, t1: float, b: float) -> str:
    if a == b:
        return _num(a)
    shift = _num(t0)
    elapsed = f"t-{shift}" if t0 >= 0 else f"t+{_num(-t0)}"
    return f"({_num(a)}+({_num(b - a)})*({elapsed})/{_num(t1 - t0)})"


def _tree(times: list[float], values: list[float], low: int, high: int) -> str:
    """Segments `low` to `high` (exclusive) of the polyline as a balanced if() tree, so that a long
    path nests as deep as its logarithm."""
    if high - low == 1:
        return _lerp(times[low], values[low], times[low + 1], values[low + 1])
    mid = (low + high) // 2
    return (
        f"if(lt(t,{_num(times[mid])}),{_tree(times, values, low, mid)},"
        f"{_tree(times, values, mid, high)})"
    )


def position_expr(keys: tuple[Key, ...], axis: str, offset_s: float) -> str:
    """The expression of one axis ('x' or 'y') in the stream time `t`, where t = 0 is source time
    `offset_s`; held before the first key and after the last."""
    values = [getattr(each, axis) for each in keys]
    if len(set(values)) == 1:
        return _num(round(values[0]))
    times = [each.t - offset_s for each in keys]
    padded_times = [times[0] - 1.0e3, *times, times[-1] + 1.0e6]
    padded_values = [values[0], *values, values[-1]]
    return f"round({_tree(padded_times, padded_values, 0, len(padded_times) - 1)})"


def crop_filter(shot: CropShot, offset_s: float) -> str:
    """The `crop` filter that follows `shot` in a stream whose time 0 is source time `offset_s`.
    exact=1 keeps odd offsets on subsampled chroma instead of rounding them down."""
    x = position_expr(shot.keys, "x", offset_s)
    y = position_expr(shot.keys, "y", offset_s)
    return f"crop=w={shot.w}:h={shot.h}:x='{x}':y='{y}':exact=1"
