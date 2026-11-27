"""Scenes and beats for the clip planner tests, to edit an example package, and a look at a plan."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from dramakit.catalog import Catalog
from dramakit.clip_plan import ClipPlan, plan_clips
from dramakit.package import Package

Json = dict[str, Any]
Edits = dict[str, object]
MakePackage = Callable[..., Package]
PlanOf = Callable[..., ClipPlan]

NO_TIME_NOTE = (
    "has no duration_s and no beat with a time, so there are no seconds to lay clips over"
)


def beat(beat_id: str, start_s: float, end_s: float) -> Json:
    return {"id": beat_id, "start_s": start_s, "end_s": end_s}


def scene(
    scene_id: str,
    beat_ids: Sequence[str] = (),
    duration_s: float | None = None,
    title: str | None = None,
) -> Json:
    """A scene of the package; a duration or a title of None leaves the member out."""
    document: Json = {"id": scene_id, "beat_ids": list(beat_ids)}
    if duration_s is not None:
        document["duration_s"] = duration_s
    if title is not None:
        document["title"] = title
    return document


def beats_of(scene_id: str, count: int) -> list[str]:
    """The ids of `count` beats of a scene, which the package need not hold: a plan only counts."""
    return [f"{scene_id}-b{number}" for number in range(1, count + 1)]


def counted_scene(scene_id: str, beats: int, duration_s: float | None = None) -> Json:
    return scene(scene_id, beats_of(scene_id, beats), duration_s)


def layout(*scenes: Json, beats: Sequence[Json] = ()) -> Edits:
    """The edit that gives the package these scenes and beats instead of those of the example."""
    return {"scenes": list(scenes), "script.beats": list(beats)}


def planner(make_package: MakePackage, shipped: Catalog) -> PlanOf:
    """A function that plans the example package with edits, by the shipped data or another."""

    def plan(
        edits: Edits | None = None, *, base: str = "harbour", catalog: Catalog | None = None
    ) -> ClipPlan:
        return plan_clips(make_package(edits, base=base), catalog or shipped)

    return plan


def parts_of(plan: ClipPlan, index: int = 0) -> list[list[int]]:
    """The lengths of the clips of each part of a scene of the plan."""
    return [[clip.length_s for clip in part.clips] for part in plan.scenes[index].parts]


def beats_of_parts(plan: ClipPlan, index: int = 0) -> list[list[int]]:
    """The number of beats in each clip of each part of a scene of the plan."""
    return [[clip.beats for clip in part.clips] for part in plan.scenes[index].parts]


def lone(plan: ClipPlan) -> list[list[int]]:
    """The lengths of the clips of the one scene of a plan, by part."""
    assert len(plan.scenes) == 1
    return parts_of(plan)
