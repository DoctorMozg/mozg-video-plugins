"""SCR-034: the beats name their acts all or none, from the first act, never back, none left out."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from itertools import pairwise

from dramakit.budget_common import seconds
from dramakit.findings import FixKind, Issue
from dramakit.plan_story import PlacedBeat, in_time_order
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_Numbered = tuple[PlacedBeat, int]


def beat_acts(subject: Subject) -> list[Issue]:
    """Acts are optional, but the per-act gates split the piece by them, so a half-numbered or
    misnumbered list would split it wrongly without a word.
    """
    beats = in_time_order(subject.package)
    numbered: list[_Numbered] = []
    for placed in beats:
        if placed.beat.act is not None:
            numbered.append((placed, placed.beat.act))
    if not numbered:
        raise Unavailable("no beat of the script map names an act")
    if len(numbered) < len(beats):
        LOG.debug(
            "%s: %d of %d beats name an act", subject.package.package_id, len(numbered), len(beats)
        )
        return list(_unnamed(subject, len(numbered)))
    return list(_breaks(numbered))


def _unnamed(subject: Subject, named: int) -> Iterator[Issue]:
    beats = subject.package.script.beats
    for position, beat in enumerate(beats):
        if beat.act is None:
            path = f"script.beats[{position}].act"
            yield Issue(
                path,
                f"Beat {shown(beat.id)} names no act, though other beats do.",
                f"{path} is not set, and {named} of {len(beats)} beats name an act",
                FixKind.CREATIVE,
                "Name the act of every beat, or of none.",
            )


def _breaks(numbered: list[_Numbered]) -> Iterator[Issue]:
    first, act = numbered[0]
    if act != 1:
        yield _not_first(first, act)
    for (before, was), (placed, act) in pairwise(numbered):
        if act < was:
            yield _went_back(placed, act, before, was)
        elif act > was + 1:
            yield _skipped(placed, act, before, was)


def _path(placed: PlacedBeat) -> str:
    return f"script.beats[{placed.position}].act"


def _not_first(placed: PlacedBeat, act: int) -> Issue:
    return Issue(
        _path(placed),
        f"The first beat {shown(placed.beat.id)} is in act {act}, and the story begins in act 1.",
        f"{_path(placed)} is {act}, and it is the beat that starts first, "
        f"at {seconds(placed.beat.start_s)}",
        FixKind.CREATIVE,
        "Number the acts from 1, so that the beat that opens the story is in act 1.",
    )


def _went_back(placed: PlacedBeat, act: int, before: PlacedBeat, was: int) -> Issue:
    return Issue(
        _path(placed),
        f"Beat {shown(placed.beat.id)} is in act {act}, after beat {shown(before.beat.id)} in "
        f"act {was}; the acts do not go back.",
        f"{_path(placed)} is {act}, and {_path(before)}, the beat before it in time, is {was}",
        FixKind.CREATIVE,
        "Give each beat the act it belongs to, so that from one beat to the next the act stays "
        "or goes up by one.",
    )


def _skipped(placed: PlacedBeat, act: int, before: PlacedBeat, was: int) -> Issue:
    return Issue(
        _path(placed),
        f"Beat {shown(placed.beat.id)} jumps from act {was} to act {act}; "
        f"no beat is in act {was + 1}.",
        f"{_path(placed)} is {act}, and {_path(before)}, the beat before it in time, is {was}",
        FixKind.CREATIVE,
        "Number the acts one after another, with none left out.",
    )
