"""What the family allows, against the package: its runtime range, beats a minute, place changes."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple, Protocol

from dramakit.budget_common import num, runtime_of, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package_staged import is_written
from dramakit.plan_story import in_time_order
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, counted
from dramakit.tolerance import whole_above, whole_below, within

LOG = logging.getLogger(__name__)

# How much of the list of place changes a message spells out.
_LIST_LIMIT = 120


class _Placed(Protocol):
    """A scene or a beat: a record with an id that may say where it takes place."""

    @property
    def id(self) -> str: ...

    @property
    def location_id(self) -> str | None: ...


class _Source(NamedTuple):
    """The records that tell the places of the piece, and what a message calls them."""

    path: str
    field: str
    noun: str


_SCENES = _Source("scenes", "scenes[].location_id", "scenes")
_BEATS = _Source("script.beats", "script.beats[].location_id", "beats")


def runtime_range(subject: Subject) -> list[Issue]:
    """The runtime of the brief lies in the range that the family gives."""
    band = subject.params.runtime_s
    runtime = subject.brief.runtime_s
    if within(band, runtime):
        return []
    family = subject.brief.family
    side = "below" if runtime < band.low else "above"
    return [
        Issue(
            "brief.runtime_s",
            f"The runtime is {seconds(runtime)}, {side} the {seconds(band.low)} to "
            f"{seconds(band.high)} of the {family} family",
            f"brief.runtime_s is {num(runtime)}; the {family} family runs from {num(band.low)} "
            f"to {num(band.high)} s",
            FixKind.CREATIVE,
            f"Choose a runtime from {num(band.low)} to {num(band.high)} s, or a family that "
            f"suits {seconds(runtime)}.",
        )
    ]


def beats_per_minute(subject: Subject) -> list[Issue]:
    """The beats stay in the band of the family, scaled to the runtime and rounded outward."""
    runtime = runtime_of(subject)
    band = subject.params.beats_per_minute
    count = len(subject.package.script.beats)
    if count == 0:
        raise Unavailable("the script map has no beat to count")
    fewest = whole_below(band.low * runtime / 60)
    most = whole_above(band.high * runtime / 60)
    if fewest <= count <= most:
        return []
    family = subject.brief.family
    return [
        Issue(
            "script.beats",
            f"The script map has {counted(count, 'beat')} in {seconds(runtime)}, "
            f"{num(round(count * 60 / runtime, 1))} a minute; the {family} family holds "
            f"{num(band.low)} to {num(band.high)} a minute, which is {fewest} to {most} beats at "
            "this runtime",
            f"script.beats lists {count}; the {family} family holds {fewest} to {most} at "
            f"brief.runtime_s {num(runtime)}",
            FixKind.CREATIVE,
            f"Keep between {fewest} and {most} beats, or change the runtime of the brief.",
        )
    ]


def location_changes(subject: Subject) -> list[Issue]:
    """The piece changes place no more often than the runtime pays for, rounded up.
    That is as many changes as fit a full interval apart, so a short piece may still turn once.
    """
    runtime = runtime_of(subject)
    rate = subject.params.location_changes_per_minute
    source, changes = _places_of(subject)
    allowed = whole_above(rate * runtime / 60)
    if len(changes) <= allowed:
        return []
    shortest = (len(changes) - 1) * 60 / rate
    listing = clipped(", ".join(changes), _LIST_LIMIT)
    return [
        Issue(
            source.path,
            f"The {source.noun} change location {counted(len(changes), 'time')} ({listing}); "
            f"{seconds(runtime)} at {num(rate)} a minute pays for {allowed}",
            f"{source.field} changes {len(changes)} times; at {num(rate)} a minute "
            f"brief.runtime_s {num(runtime)} pays for {allowed}",
            FixKind.CREATIVE,
            f"Keep at most {counted(allowed, 'change')} of location, or give the piece more than "
            f"{seconds(shortest)}.",
        )
    ]


def _places_of(subject: Subject) -> tuple[_Source, list[str]]:
    """The changes of place, by the scenes once any of them names a place, else by the beats.
    When nothing names a place the check is skipped, or refused first if the scenes are not
    written yet.
    """
    package = subject.package
    if is_written(package, "scenes") and any(each.location_id for each in package.scenes):
        LOG.debug("budget.location_changes: the places are those of the scenes")
        return _SCENES, _changes(package.scenes)
    beats = [placed.beat for placed in in_time_order(package)]
    if any(each.location_id for each in beats):
        LOG.debug("budget.location_changes: the places are those of the beats")
        return _BEATS, _changes(beats)
    # Counting the scenes refuses while they are not written yet, and that reason comes first.
    unplaced = f"{counted(len(package.scenes), 'scene')} and {counted(len(beats), 'beat')}"
    raise Unavailable(
        f"the {unplaced} of the package name no location, so no change of place can be counted"
    )


def _changes(records: Sequence[_Placed]) -> list[str]:
    """Each switch of place between records that name one, as `harbour to market at sc2`."""
    changes: list[str] = []
    here: str | None = None
    for record in records:
        if record.location_id is None:
            continue
        if here is not None and record.location_id != here:
            changes.append(f"{here} to {record.location_id} at {record.id}")
        here = record.location_id
    return changes
