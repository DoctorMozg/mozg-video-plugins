"""TIM-018: every shot holds within the band of seconds of the register the brief names, and a key
shot at least the base hold of that register; an insert over a shot cuts its hold in two."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.budget_common import num
from dramakit.families import HoldBand
from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.package_terms import Register
from dramakit.package_timeline import Timeline
from dramakit.shot_list import ListedShot, listed_shots, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def hold_bands(subject: Subject) -> list[Issue]:
    """TIM-018: each shot of the main line lasts from the shortest to the longest hold of the
    register, and a key shot at least its base; inserts take their length from what they cover.
    """
    register = subject.brief.register
    if register is None:
        raise Unavailable("the brief names no register in brief.register")
    bands = subject.catalog.families.registers
    if bands is None:
        raise Unavailable("the family table has no hold bands for the registers")
    band = bands[register]
    played = main_line(subject.package)
    timeline = subject.package.timeline
    inserts = sorted(
        (timeline.start_of(each.shot), timeline.end_of(each.shot))
        for each in listed_shots(subject.package)
        if each.shot.is_insert and timeline.placement_fault(each.shot) is None
    )
    issues = [
        issue
        for listed in played
        for issue in _outside(listed, register, band, _open_stretch(listed.shot, timeline, inserts))
    ]
    LOG.debug(
        "%s: %d of %d shots outside the %s band",
        subject.package.package_id,
        len(issues),
        len(played),
        register,
    )
    return issues


def _open_stretch(
    shot: Shot, timeline: Timeline, inserts: list[tuple[float, float]]
) -> tuple[float, float]:
    """The longest part of the shot that plays with no insert over it, as start and end seconds;
    an insert that cuts over the shot ends the stretch before it and starts the next after it.
    """
    start, end = timeline.start_of(shot), timeline.end_of(shot)
    best = (start, start)
    cursor = start
    for first, last in inserts:
        if last <= cursor + EPSILON or first >= end - EPSILON:
            continue
        if first - cursor > best[1] - best[0]:
            best = (cursor, first)
        cursor = max(cursor, last)
    if end - cursor > best[1] - best[0]:
        best = (cursor, end)
    return best


def _outside(
    listed: ListedShot, register: Register, band: HoldBand, stretch: tuple[float, float]
) -> Iterator[Issue]:
    shot = listed.shot
    held = shot.planned_s
    open_s = stretch[1] - stretch[0]
    covered = held - open_s > EPSILON
    quote = (
        f"shots[].planned_s of {shown(shot.id)} is {num(held)}; brief.register is "
        f"{shown(register.value)}, whose shots hold {num(band.min_s)} to {num(band.max_s)} s "
        f"with a base of {num(band.base_s)} s"
    )
    if open_s > band.max_s + EPSILON:
        place = f"{num(stretch[0])} to {num(stretch[1])} s of the piece"
        yield Issue(
            path=f"{listed.path}.planned_s",
            message=(
                f"Shot {shown(shot.id)} plays {num(open_s)} s with no insert over it, from "
                f"{place}, and the {register} register holds a shot {num(band.max_s)} s at most."
                if covered
                else f"Shot {shown(shot.id)} lasts {num(held)} s, and the {register} register "
                f"holds a shot {num(band.max_s)} s at most."
            ),
            quote=f"{quote}; the longest stretch with no insert over it is {num(open_s)} s, {place}"
            if covered
            else quote,
            fix_kind=FixKind.CREATIVE,
            suggested_fix=(
                f"Place an insert over the stretch of {shown(shot.id)} from {place}, or cut it "
                f"to {num(band.max_s)} s or less."
                if covered
                else f"Cut {shown(shot.id)} to {num(band.max_s)} s or less, or split it into "
                "two shots."
            ),
        )
    elif shot.key is not None and held < band.base_s - EPSILON:
        yield Issue(
            path=f"{listed.path}.planned_s",
            message=f"Key shot {shown(shot.id)} ({shot.key}) lasts {num(held)} s, below the base "
            f"hold of {num(band.base_s)} s of the {register} register.",
            quote=f"{quote}; a key shot holds at least the base",
            fix_kind=FixKind.CREATIVE,
            suggested_fix=f"Hold {shown(shot.id)} for {num(band.base_s)} s or more.",
        )
    elif held < band.min_s - EPSILON:
        yield Issue(
            path=f"{listed.path}.planned_s",
            message=f"Shot {shown(shot.id)} lasts {num(held)} s, and the {register} register holds "
            f"a shot {num(band.min_s)} s at least.",
            quote=quote,
            fix_kind=FixKind.CREATIVE,
            suggested_fix=f"Hold {shown(shot.id)} for {num(band.min_s)} s or more, or fold it into "
            "a shot beside it.",
        )
