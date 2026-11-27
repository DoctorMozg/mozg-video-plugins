"""Scope checks of a rendered picture, shot by shot. Every threshold is a HEURISTIC taken from
the research notes and UNTESTED against a person's eye; they produce warnings, never failures.

Pure: it takes the numbers that sampling measured and says what is worth a look."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field

from ffkit.colour import LUMA_WEIGHTS, Lab, Rgb, delta_e, lab_stats

# A pixel is clipped high or low when its decoded luma is within half a code value of the end.
CLIP_HIGH_LUMA = 254.5 / 255
CLIP_LOW_LUMA = 0.5 / 255
HIGHS_WARN_PCT = 0.5
LOWS_WARN_PCT = 1.0
BRNG_WARN_PCT = 0.1
# Mean saturation of adjacent shots of one scene should stay within this ratio; below this
# saturation (signalstats units) a shot is grey and the ratio means nothing.
SATURATION_RATIO = (0.9, 1.1)
SATURATION_FLOOR = 1.0
# Mean non-skin Lab of adjacent shots of one scene: up to PASS is fine, above WARN is a warning.
DELTA_E_PASS = 3.0
DELTA_E_WARN = 6.0
# Shots cut from one file within this many seconds of each other are one take: auto exposure and
# punch-in crops move their colour, which the render did not cause. Measured on one handheld take,
# UNTESTED on other footage.
SAME_TAKE_S = 5.0
# A brng warning is "as shot" when the source frames measure at least this share of the output's.
BRNG_AS_SHOT_RATIO = 0.8


@dataclass(frozen=True)
class ShotScope:
    """What was measured of one shot: clipped highs and lows and out-of-range pixels in percent,
    mean saturation, and the mean Lab of its non-skin pixels."""

    shot_id: str
    scene_id: str
    highs_pct: float
    lows_pct: float
    brng_pct: float
    satavg: float
    mean_lab: Lab
    # The file the shot is cut from and where, and the out-of-range share its source frames
    # measure; empty or None when not known.
    source: str = ""
    source_s: float = 0.0
    source_brng_pct: float | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "shot_id": self.shot_id,
            "scene_id": self.scene_id,
            "highs_pct": round(self.highs_pct, 3),
            "lows_pct": round(self.lows_pct, 3),
            "brng_pct": round(self.brng_pct, 3),
            "satavg": round(self.satavg, 3),
            "mean_lab": [round(each, 2) for each in self.mean_lab],
        }


@dataclass(frozen=True)
class Notice:
    """A scope finding; `warn` is worth a look, `info` is only reported."""

    severity: str
    code: str
    message: str
    data: dict[str, object] = field(default_factory=dict)


def luma(pixel: Rgb) -> float:
    return sum(w * c for w, c in zip(LUMA_WEIGHTS, pixel, strict=True))


def clip_percentages(frames: Sequence[Sequence[Rgb]]) -> tuple[float, float]:
    """Percent of pixels clipped high and low, over the frames."""
    lumas = [luma(pixel) for frame in frames for pixel in frame]
    if not lumas:
        raise ValueError("clip_percentages needs at least one pixel")
    highs = sum(1 for each in lumas if each >= CLIP_HIGH_LUMA)
    lows = sum(1 for each in lumas if each <= CLIP_LOW_LUMA)
    return 100 * highs / len(lumas), 100 * lows / len(lumas)


def measure_shot(
    shot_id: str,
    scene_id: str,
    frames: Sequence[Sequence[Rgb]],
    brng_pct: float,
    satavg: float,
    origin: tuple[str, float] = ("", 0.0),
) -> ShotScope:
    highs, lows = clip_percentages(frames)
    pooled = [pixel for frame in frames for pixel in frame]
    return ShotScope(
        shot_id, scene_id, highs, lows, brng_pct, satavg, lab_stats(pooled).mean, *origin
    )


def _single(scope: ShotScope) -> list[Notice]:
    found: list[Notice] = []
    for value, limit, code, what in (
        (scope.highs_pct, HIGHS_WARN_PCT, "clipped_highs", "clipped highs"),
        (scope.lows_pct, LOWS_WARN_PCT, "crushed_lows", "crushed lows"),
        (scope.brng_pct, BRNG_WARN_PCT, "brng", "pixels out of broadcast range"),
    ):
        if value > limit:
            found.append(_over_limit(scope, value, limit, code, what))
    return found


def _over_limit(scope: ShotScope, value: float, limit: float, code: str, what: str) -> Notice:
    text = f"shot {scope.shot_id}: {value:.2f} % {what} (heuristic limit {limit:g} %)"
    data: dict[str, object] = {"shot_id": scope.shot_id, "pct": round(value, 3)}
    source = scope.source_brng_pct
    if code == "brng" and source is not None and source >= BRNG_AS_SHOT_RATIO * value:
        data["source_pct"] = round(source, 3)
        return Notice(
            "info", code, f"{text}; as shot: the source frames measure {source:.2f} %", data
        )
    return Notice("warn", code, text, data)


def same_take(first: ShotScope, second: ShotScope) -> bool:
    return (
        bool(first.source)
        and first.source == second.source
        and abs(second.source_s - first.source_s) <= SAME_TAKE_S
    )


def _pair(first: ShotScope, second: ShotScope) -> list[Notice]:
    found: list[Notice] = []
    names = f"{first.shot_id} to {second.shot_id}"
    if min(first.satavg, second.satavg) >= SATURATION_FLOOR:
        ratio = second.satavg / first.satavg
        if not SATURATION_RATIO[0] <= ratio <= SATURATION_RATIO[1]:
            found.append(
                Notice(
                    "warn",
                    "saturation_jump",
                    f"scene {first.scene_id}, {names}: saturation ratio {ratio:.2f}, "
                    f"outside {SATURATION_RATIO[0]:g} to {SATURATION_RATIO[1]:g}",
                    {"from": first.shot_id, "to": second.shot_id, "ratio": round(ratio, 3)},
                )
            )
    distance = delta_e(first.mean_lab, second.mean_lab)
    data: dict[str, object] = {
        "from": first.shot_id,
        "to": second.shot_id,
        "delta_e": round(distance, 2),
    }
    if distance > DELTA_E_WARN:
        found.append(
            Notice(
                "warn",
                "colour_jump",
                f"scene {first.scene_id}, {names}: mean colour differs by dE {distance:.1f} "
                f"(heuristic: up to {DELTA_E_PASS:g} matches, over {DELTA_E_WARN:g} is a jump)",
                data,
            )
        )
    elif distance > DELTA_E_PASS:
        found.append(
            Notice(
                "info",
                "colour_drift",
                f"scene {first.scene_id}, {names}: mean colour differs by dE {distance:.1f}",
                data,
            )
        )
    return found


def scope_notices(scopes: Sequence[ShotScope]) -> list[Notice]:
    """Per-shot clipping and range warnings, and, for neighbours in one scene, the saturation
    ratio and the difference of mean non-skin colour."""
    found: list[Notice] = []
    for scope in scopes:
        found += _single(scope)
    for first, second in itertools.pairwise(scopes):
        if first.scene_id == second.scene_id and not same_take(first, second):
            found += _pair(first, second)
    return found
