"""Where the stages of the structure template fall in time: hook, catalyst and exposition."""

from __future__ import annotations

from collections.abc import Sequence

from dramakit.band import Band
from dramakit.budget_common import num, percent, runtime_of, seconds
from dramakit.families import Template
from dramakit.findings import FixKind, Issue
from dramakit.package import Beat
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import EPSILON

# A beat of a stage with its place in the list, since a finding points at the list entry.
Placed = tuple[int, Beat]


def hook_deadline(subject: Subject) -> list[Issue]:
    """The hook beat starts by the hook deadline of the family.
    That is the first beat of the template's hook stage, or the first beat when it has none.
    """
    template = subject.template
    found = _hook_beat(subject.package.script.beats, template)
    if found is None:
        raise Unavailable(_no_hook_beat(template))
    runtime = runtime_of(subject)
    deadline = subject.params.hook_deadline.at(runtime)
    index, beat = found
    if beat.start_s <= deadline + EPSILON:
        return []
    family = subject.brief.family
    path = f"script.beats[{index}].start_s"
    carried = (
        f"the {template.hook_stage} stage of {template.ref}"
        if template.hook_stage
        else f"the first beat, since {template.ref} has no hook stage"
    )
    return [
        Issue(
            path,
            f"The hook beat {beat.id} starts at {seconds(beat.start_s)}, after the hook deadline "
            f"of {seconds(deadline)} for the {family} family",
            f"{path} is {num(beat.start_s)}; the hook ({carried}) starts by {num(deadline)}, "
            f"the {family} hook deadline at brief.runtime_s {num(runtime)}",
            FixKind.CREATIVE,
            f"Open on the hook: start {beat.id} by {seconds(deadline)}, or make an earlier beat "
            "the hook.",
        )
    ]


def catalyst_position(subject: Subject) -> list[Issue]:
    """A beat of the catalyst stage reaches the share of the runtime that the template allows.
    The catalyst may land anywhere in a beat, so only a stage that misses the share whole counts.
    """
    template = subject.template
    placement = template.catalyst
    if placement is None:
        raise Unavailable(f"the structure template {template.ref} places no catalyst")
    stage = _beats_of(subject.package.script.beats, placement.stage)
    if not stage:
        raise Unavailable(_no_stage_beat(placement.stage, "catalyst", template))
    runtime = runtime_of(subject)
    window = placement.share.scaled(runtime)
    if any(_reaches(beat, window) for _, beat in stage):
        return []
    index, first = stage[0]
    path = f"script.beats[{index}].start_s"
    return [
        Issue(
            path,
            f"The {placement.stage} stage of {template.ref}, {_spans(stage)}, lies outside the "
            f"{seconds(window.low)} to {seconds(window.high)} where the template puts the "
            f"catalyst ({percent(placement.share.low)} to {percent(placement.share.high)} of "
            f"{seconds(runtime)})",
            f"{path} is {num(first.start_s)}; a beat of the {placement.stage} stage reaches "
            f"{num(window.low)} to {num(window.high)}, "
            f"{num(placement.share.low * 100)} to {num(placement.share.high * 100)} % of "
            f"brief.runtime_s {num(runtime)}",
            FixKind.CREATIVE,
            f"Place the {placement.stage} stage so that a beat of it reaches "
            f"{seconds(window.low)} to {seconds(window.high)}, or choose another template.",
        )
    ]


def exposition_deadline(subject: Subject) -> list[Issue]:
    """The template's exposition stage is reached by the end of its share of the runtime.
    Only the timing is decided; what the stage tells the viewer is for a reviewer.
    """
    template = subject.template
    placement = template.exposition
    if placement is None:
        raise Unavailable(f"the structure template {template.ref} places no exposition")
    first = _first_of(subject.package.script.beats, placement.stage)
    if first is None:
        raise Unavailable(_no_stage_beat(placement.stage, "exposition", template))
    runtime = runtime_of(subject)
    deadline = placement.share.high * runtime
    index, beat = first
    if beat.start_s <= deadline + EPSILON:
        return []
    path = f"script.beats[{index}].start_s"
    return [
        Issue(
            path,
            f"The {placement.stage} stage of {template.ref}, where the exposition is done, is "
            f"first reached by beat {beat.id} at {seconds(beat.start_s)}, after the exposition "
            f"deadline of {seconds(deadline)} ({percent(placement.share.high)} of "
            f"{seconds(runtime)})",
            f"{path} is {num(beat.start_s)}; the {placement.stage} stage starts by "
            f"{num(deadline)}, {num(placement.share.high * 100)} % of brief.runtime_s "
            f"{num(runtime)}",
            FixKind.CREATIVE,
            f"Reach the {placement.stage} stage by {seconds(deadline)}. This check measures the "
            "timing only; whether the stage tells who the hero cares about, what happened and "
            "what connects them is for a reviewer.",
        )
    ]


def _beats_of(beats: Sequence[Beat], stage: str) -> list[Placed]:
    return [(index, beat) for index, beat in enumerate(beats) if beat.function == stage]


def _first_of(beats: Sequence[Beat], stage: str) -> Placed | None:
    found = _beats_of(beats, stage)
    return found[0] if found else None


def _hook_beat(beats: Sequence[Beat], template: Template) -> Placed | None:
    if template.hook_stage is None:
        return (0, beats[0]) if beats else None
    return _first_of(beats, template.hook_stage)


def _no_hook_beat(template: Template) -> str:
    if template.hook_stage is None:
        return f"the script map has no beat, and {template.ref} takes its first beat as the hook"
    return _no_stage_beat(template.hook_stage, "hook", template)


def _no_stage_beat(stage: str, role: str, template: Template) -> str:
    return f"no beat has the function {stage}, the {role} stage of {template.ref}"


def _reaches(beat: Beat, window: Band) -> bool:
    """Whether the beat, from its start up to but not including its end, meets the window."""
    return beat.start_s <= window.high + EPSILON and beat.end_s > window.low + EPSILON


def _spans(stage: Sequence[Placed]) -> str:
    named = [f"{beat.id} ({num(beat.start_s)} to {seconds(beat.end_s)})" for _, beat in stage]
    return ("beat " if len(named) == 1 else "beats ") + ", ".join(named)
