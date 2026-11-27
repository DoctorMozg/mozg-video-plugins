"""The clip plan as text: the numbers it was made with, then the clips of each scene."""

from __future__ import annotations

from dramakit.clip_plan import TIME_FROM_BEATS, TIME_FROM_DURATION, ClipPlan, ScenePlan, SceneTime
from dramakit.clip_plan_split import Stretch
from dramakit.text import clipped, counted
from dramakit.tolerance import EPSILON
from dramakit.validate import require_text

# How much of a scene title one line shows; the JSON keeps the whole title.
TITLE_LIMIT = 60


def plan_text(plan: ClipPlan, source: str) -> str:
    """The headline, then each scene with its clips, its notes and a closing line of totals."""
    require_text(source, "source")
    lines = [_headline(plan, source)]
    for scene in plan.scenes:
        lines += ["", *_scene_lines(scene)]
    lines += [f"! {note}" for note in plan.notes]
    if plan.scenes:
        lines += ["", _totals(plan)]
    return "\n".join(lines)


def _headline(plan: ClipPlan, source: str) -> str:
    limits = plan.limits
    if limits is None:
        return f"{source}: no clips planned for a {plan.mode.value} brief"
    clips = limits.clips
    return (
        f"{source}: clip plan for {limits.generator} (clips of {clips.shortest_s} to "
        f"{clips.longest_s} s, {clips.beat_price_s:g} s a beat, scenes up to "
        f"{limits.scene_limit_s:g} s)"
    )


def _scene_lines(scene: ScenePlan) -> list[str]:
    title = f"  {clipped(scene.title, TITLE_LIMIT)}" if scene.title else ""
    lines = [f"{scene.scene_id}{title}"]
    if scene.planned:
        lines += _part_lines(scene)
    lines += [f"  ! {note}" for note in scene.notes]
    return lines


def _part_lines(scene: ScenePlan) -> list[str]:
    parts = scene.parts
    seconds = f"{sum(part.seconds for part in parts)} s{_origin(scene.time)}"
    if len(parts) == 1:
        return [f"  {seconds}, {_stretch_text(parts[0])}"]
    lines = [f"  {seconds}, {counted(scene.beats, 'beat')}, in {len(parts)} scenes:"]
    for number, part in enumerate(parts, start=1):
        lines.append(f"    part {number} of {len(parts)}: {part.seconds} s, {_stretch_text(part)}")
    return lines


def _origin(time: SceneTime | None) -> str:
    """Where the seconds came from, when that is not just the duration the package gives."""
    if time is None:
        return ""
    if time.source == TIME_FROM_BEATS:
        return f" (from the times of its beats, {time.given_s:g} s)"
    if time.source == TIME_FROM_DURATION and time.given_s != time.whole_s:
        return f" (duration_s {time.given_s:g})"
    return ""


def _stretch_text(part: Stretch) -> str:
    held = counted(sum(clip.beats for clip in part.clips), "beat")
    clips = " + ".join(f"{clip.length_s} s ({counted(clip.beats, 'beat')})" for clip in part.clips)
    return f"{held}: {counted(len(part.clips), 'clip')}: {clips}"


def _totals(plan: ClipPlan) -> str:
    # Clips are whole seconds, so scenes cut on bars or left out give another sum than the clips.
    given = (
        ""
        if abs(plan.given_s - plan.planned_s) <= EPSILON
        else f" (the scenes give {plan.given_s:g} s)"
    )
    return (
        f"{counted(plan.clip_count, 'clip')} for {plan.planned_s} s{given}, against a runtime of "
        f"{plan.runtime_s:g} s; {counted(plan.note_count, 'note')}"
    )
