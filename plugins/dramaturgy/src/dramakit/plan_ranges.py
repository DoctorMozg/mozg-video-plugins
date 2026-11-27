"""TIM-014: a cue or an overlay that names a shot and a range keeps the range inside the shot."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.audio_timing import PLACEMENT_TOLERANCE_S, Placed, Timeline
from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, TimeRange
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Named:
    """A cue or an overlay that names a shot and a range of the piece."""

    path: str
    label: str
    shot_id: str
    span: TimeRange


def ranges_in_shot(subject: Subject) -> list[Issue]:
    """TIM-014: each range that leaves the shot its cue or overlay names, since the export drops
    the link to the shot then and counts the range from the start of the piece.
    """
    package = subject.package
    named = list(_named(package))
    if not named:
        raise Unavailable("no audio cue or overlay names both a shot and a range")
    timeline = Timeline(package)
    issues: list[Issue] = []
    for each in named:
        placed = timeline.place(each.shot_id, None)
        # A shot that does not exist is for the reference check to name.
        if placed is not None and not placed.holds(each.span):
            issues.append(_outside(each, placed))
    LOG.debug("%s: %d of %d ranges leave their shot", package.package_id, len(issues), len(named))
    return issues


def _named(package: Package) -> Iterator[_Named]:
    for place, cue in enumerate(package.audio_cues):
        if cue.shot_id is not None and cue.range_s is not None:
            yield _Named(
                f"audio_cues[{place}].range_s",
                f"{cue.kind.value} cue {clipped(cue.id, SHOWN_LIMIT)}",
                cue.shot_id,
                cue.range_s,
            )
    for place, overlay in enumerate(package.overlays):
        if overlay.shot_id is not None and overlay.range_s is not None:
            yield _Named(
                f"overlays[{place}].range_s",
                f"overlay {clipped(overlay.id, SHOWN_LIMIT)}",
                overlay.shot_id,
                overlay.range_s,
            )


def _outside(each: _Named, placed: Placed) -> Issue:
    first, last = each.span.start_s, each.span.end_s
    shot = clipped(each.shot_id, SHOWN_LIMIT)
    window = f"{seconds(placed.start_s)} to {seconds(placed.end_s)}"
    return Issue(
        each.path,
        f"The {each.label} names shot {shot}, which plays from {window} of the piece, but its "
        f"range runs from {seconds(first)} to {seconds(last)}, so the export drops the link to "
        f"the shot and places it by the range alone.",
        f"{each.path} is {first:g} to {last:g}; shot {each.shot_id} plays from "
        f"{num(placed.start_s)} to {num(placed.end_s)}, and a range counts in seconds of the whole "
        "piece",
        FixKind.CREATIVE,
        _fix(placed, each.span, window),
    )


def _fix(placed: Placed, span: TimeRange, window: str) -> str:
    counted_from_the_shot = (
        placed.start_s > 0 and span.end_s <= placed.shot.planned_s + PLACEMENT_TOLERANCE_S
    )
    if counted_from_the_shot:
        return (
            "The range fits the shot when counted from its start: add the "
            f"{seconds(placed.start_s)} at which the shot starts, since a range counts from the "
            "start of the piece."
        )
    return (
        f"Write the range in seconds of the whole piece, inside {window}, or leave the shot out "
        "when the sound or the text is meant to run across shots."
    )
