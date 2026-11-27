"""SHT-024: a shot that continues another starts from the staging, levels and state it ends on."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_common import places_of
from dramakit.ledger_text import opposition
from dramakit.package import StagedSubject, Staging
from dramakit.package_terms import Transition
from dramakit.shot_list import ListedShot, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, folded, is_blank, shown

LOG = logging.getLogger(__name__)

_CUT = "change the transition to a cut"
Place = tuple[int, StagedSubject]


class Join(NamedTuple):
    """Two shots with no cut between them: the later one carries on from the earlier one."""

    earlier: ListedShot
    later: ListedShot


@dataclass(frozen=True)
class Mismatch:
    """A way a continuing shot differs from the one it continues; `path` is its own field."""

    path: str
    what: str
    condition: str
    fix: str


def continuous_joins(played: Sequence[ListedShot]) -> list[Join]:
    """Each shot with a continuous transition and the shot it continues, if that plays before it."""
    place = {each.shot.id: index for index, each in enumerate(played)}
    joins: list[Join] = []
    for index, later in enumerate(played):
        if later.shot.transition is not Transition.CONTINUOUS:
            continue
        source = _source(later, index, place)
        if source is not None:
            joins.append(Join(played[source], later))
    return joins


def mismatches_of(join: Join) -> list[Mismatch]:
    """Everything the later shot of the join shows differently from the earlier one."""
    return [*_staging(join), *_levels(join), *_states(join)]


def is_comparable(join: Join) -> bool:
    """Whether the two shots of the join hold anything that can be set side by side."""
    earlier, later = join.earlier.shot, join.later.shot
    seen = {(each.id, folded(each.state)) for each in earlier.tracked}
    return (
        (earlier.staging is not None and later.staging is not None)
        or any((each.id, folded(each.state)) in seen for each in later.tracked)
        or not (is_blank(earlier.end_state) or is_blank(later.start_state))
    )


def continuous_states(subject: Subject) -> list[Issue]:
    """SHT-024: the later shot of each continuous join shows what the earlier one ends on."""
    joins = continuous_joins(main_line(subject.package))
    LOG.debug("%d continuous joins in %s", len(joins), subject.package.package_id)
    if not joins:
        raise Unavailable("no shot of the package continues another, so no join can be compared")
    if not any(is_comparable(join) for join in joins):
        raise Unavailable("the continuous shots carry no staging, levels or states to compare")
    return [_issue(join, found) for join in joins for found in mismatches_of(join)]


def _source(later: ListedShot, index: int, place: dict[str, int]) -> int | None:
    """The place in play order of the shot that `later` continues, if there is one."""
    named = later.shot.continuity_from
    if named is None:
        return index - 1 if index > 0 else None
    found = place.get(named)
    return found if found is not None and found < index else None


def _staging(join: Join) -> list[Mismatch]:
    before, after = join.earlier.shot.staging, join.later.shot.staging
    if before is None or after is None:
        return []
    if before.camera_side is not after.camera_side:
        return [_side(join, before, after)]
    then, now = places_of(before), places_of(after)
    return [
        each for name in then if name in now for each in _subject(join, name, then[name], now[name])
    ]


def _side(join: Join, before: Staging, after: Staging) -> Mismatch:
    earlier, later = join.earlier, join.later
    return Mismatch(
        path=f"{later.path}.staging.camera_side",
        what=f"it is staged on camera side {after.camera_side}, and {shown(earlier.shot.id)} "
        f"on side {before.camera_side}",
        condition=f"{later.path}.staging.camera_side is {after.camera_side.value!r} and "
        f"{earlier.path}.staging.camera_side is {before.camera_side.value!r}",
        fix=f"Stage {shown(later.shot.id)} on camera side {before.camera_side} as "
        f"{shown(earlier.shot.id)} is, or {_CUT}.",
    )


def _subject(join: Join, name: str, was: Place, now: Place) -> list[Mismatch]:
    """How one subject that is staged in both shots stands and faces differently in the later."""
    found = (_screen(join, name, was, now), _facing(join, name, was, now))
    return [each for each in found if each is not None]


def _screen(join: Join, name: str, was: Place, now: Place) -> Mismatch | None:
    (was_at, before), (now_at, after) = was, now
    if before.screen is after.screen:
        return None
    earlier, later = join.earlier, join.later
    return Mismatch(
        path=f"{later.path}.staging.subjects[{now_at}].screen",
        what=f"it puts {shown(name)} at the {after.screen} of the frame, and "
        f"{shown(earlier.shot.id)} puts {shown(name)} at the {before.screen}",
        condition=f"{later.path}.staging.subjects[{now_at}].screen is {after.screen.value!r} and "
        f"{earlier.path}.staging.subjects[{was_at}].screen is {before.screen.value!r}",
        fix=f"Put {shown(name)} at the {before.screen} of the frame in {shown(later.shot.id)}, "
        f"or {_CUT}.",
    )


def _facing(join: Join, name: str, was: Place, now: Place) -> Mismatch | None:
    (was_at, before), (now_at, after) = was, now
    if before.facing is after.facing:
        return None
    earlier, later = join.earlier, join.later
    return Mismatch(
        path=f"{later.path}.staging.subjects[{now_at}].facing",
        what=f"it has {shown(name)} facing {after.facing}, and {shown(earlier.shot.id)} has "
        f"{shown(name)} facing {before.facing}",
        condition=f"{later.path}.staging.subjects[{now_at}].facing is {after.facing.value!r} and "
        f"{earlier.path}.staging.subjects[{was_at}].facing is {before.facing.value!r}",
        fix=f"Have {shown(name)} face {before.facing} in {shown(later.shot.id)}, or {_CUT}.",
    )


def _levels(join: Join) -> list[Mismatch]:
    earlier, later = join.earlier, join.later
    then: dict[tuple[str, str], tuple[int, int]] = {}
    for place, each in enumerate(earlier.shot.tracked):
        then.setdefault((each.id, folded(each.state)), (place, each.level))
    found: list[Mismatch] = []
    for place, each in enumerate(later.shot.tracked):
        was = then.get((each.id, folded(each.state)))
        if was is None or was[1] == each.level:
            continue
        name = f"the {shown(each.state)} of {shown(each.id)}"
        found.append(
            Mismatch(
                path=f"{later.path}.tracked[{place}].level",
                what=f"it shows {name} at level {each.level}, and {shown(earlier.shot.id)} "
                f"shows it at level {was[1]}",
                condition=f"{later.path}.tracked[{place}].level is {each.level} and "
                f"{earlier.path}.tracked[{was[0]}].level is {was[1]}",
                fix=f"Show {name} at level {was[1]} in {shown(later.shot.id)}, or {_CUT}.",
            )
        )
    return found


def _states(join: Join) -> list[Mismatch]:
    earlier, later = join.earlier, join.later
    ends, starts = earlier.shot.end_state, later.shot.start_state
    if ends is None or starts is None:
        return []
    found = opposition(ends, starts)
    if found is None:
        return []
    negated = "end state" if found.first_is_negated else "start state"
    words = clipped(", ".join(found.words), SHOWN_LIMIT)
    return [
        Mismatch(
            path=f"{later.path}.start_state",
            what=f"its start state {shown(starts)} and the end state {shown(ends)} of "
            f"{shown(earlier.shot.id)} use the same words in the same order, but only the "
            f"{negated} carries the negation {found.negation!r}",
            condition=f"{earlier.path}.end_state is {shown(ends)} and {later.path}.start_state is "
            f"{shown(starts)}: the words ({words}) are the same in the same order, and only "
            f"the {negated} has {found.negation!r}",
            fix=f"Reword the start state of {shown(later.shot.id)} or the end state of "
            f"{shown(earlier.shot.id)} so that they agree, or {_CUT}.",
        )
    ]


def _issue(join: Join, found: Mismatch) -> Issue:
    return Issue(
        path=found.path,
        message=f"{shown(join.later.shot.id)} continues {shown(join.earlier.shot.id)}, but "
        f"{found.what}.",
        quote=f"{found.condition}; {join.later.path}.transition is 'continuous'",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=found.fix,
    )
