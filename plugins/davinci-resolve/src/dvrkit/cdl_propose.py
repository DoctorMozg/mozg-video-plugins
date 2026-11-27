"""A CDL that brings a shot toward the hero of its scene, its key shot or else its longest: a slope
per channel, the ratio of the two shots' mean code values on the master. On one film (2026-11-05)
a cast set on node 1 was proposed back within 1.1 % of its exact undo, and one application took
the shot from ΔE2000 6.9 to 0.6 off its scene's longest shot; UNTESTED beyond that film, a cube or
a managed timeline."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dvrkit.cdl_edl import Cdl
from dvrkit.cut_frames import Layer
from dvrkit.probe_rules import QcFinding

LOG = logging.getLogger(__name__)

Triple = tuple[float, float, float]

# Past these the two shots differ by what they show more than by a grade (UNTESTED).
SLOPE_RANGE = (0.67, 1.5)
# A channel mean under this share of full scale is too dark to give a ratio worth applying.
DARKEST = 0.02
# A slope this close to 1 in every channel is not proposed: on one film (2026-11-05) the proposal
# missed the exact undo of a known cast by 1.1 %, and the shot it fixed was then proposed a slope
# 1.1 % off 1. UNTESTED beyond that film.
NEAR_ONE = 0.02
NODE = 1
DECIMALS = 4


def scenes(shots: Sequence[Layer]) -> dict[str, list[Layer]]:
    """The V1 shots of each scene that has more than one, in time order."""
    found: dict[str, list[Layer]] = {}
    for layer in shots:
        found.setdefault(layer.scene_id, []).append(layer)
    return {scene: layers for scene, layers in found.items() if len(layers) > 1}


def hero_of(shots: Sequence[Layer]) -> Layer:
    """The key shot, else the longest shot; of several key shots the longest, and of shots as
    long, the first. A plan written before keys has none, so its longest shot leads."""
    if not shots:
        raise ValueError("a scene without a shot has no hero")
    keyed = [layer for layer in shots if layer.key is not None]
    return max(
        keyed or shots, key=lambda layer: (layer.end_frame - layer.start_frame, -layer.start_frame)
    )


def hero_role(hero: Layer) -> str:
    """How a finding names the hero: what made it the target."""
    return "longest shot" if hero.key is None else f"key shot ({hero.key})"


def slope_toward(shot: Triple, hero: Triple) -> Cdl | str:
    """The slope that takes the shot's channel means to the hero's; a text says why none fits."""
    if min(*shot, *hero) < DARKEST:
        return f"a channel mean is under {DARKEST:g} of full scale"
    slope = (
        round(hero[0] / shot[0], DECIMALS),
        round(hero[1] / shot[1], DECIMALS),
        round(hero[2] / shot[2], DECIMALS),
    )
    low, high = SLOPE_RANGE
    if not all(low <= value <= high for value in slope):
        shown = " ".join(f"{value:.{DECIMALS}f}" for value in slope)
        return f"slope {shown} lies outside {low:g}-{high:g}: they differ by more than a grade"
    return Cdl(slope=slope)


def proposal(
    shot: Layer, clip: int, hero: Layer, means: tuple[Triple, Triple], why: str
) -> QcFinding | None:
    """The finding for one shot off its hero; `means` are the shot's and the hero's, `why` how far
    off it is. None when the slope is within NEAR_ONE of 1 in every channel: no grade to apply."""
    cdl = slope_toward(*means)
    target = f"{hero.shot_id}, the {hero_role(hero)} of scene {shot.scene_id} ({why})"
    if isinstance(cdl, str):
        LOG.info("no CDL for shot %s: %s", shot.shot_id, cdl)
        message = f"shot {shot.shot_id} (V1 clip {clip}) is off {target}, but no CDL is proposed: "
        return QcFinding("warn", "cut_colour_no_cdl", message + cdl)
    slope = " ".join(f"{value:.{DECIMALS}f}" for value in cdl.slope)
    if all(round(abs(value - 1), DECIMALS) <= NEAR_ONE for value in cdl.slope):
        LOG.info("no CDL for shot %s: slope %s is within %g of 1", shot.shot_id, slope, NEAR_ONE)
        return None
    LOG.info("CDL slope %s proposed for shot %s", slope, shot.shot_id)
    return QcFinding(
        "warn",
        "cut_colour_cdl",
        f"shot {shot.shot_id} (V1 clip {clip}): SetCDL slope {slope} on node {NODE} brings it "
        f"toward {target}; measured on one film, UNTESTED beyond it",
    )
