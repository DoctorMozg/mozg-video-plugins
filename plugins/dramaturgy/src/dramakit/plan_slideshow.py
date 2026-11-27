"""SHT-028: the plan does not read as a slideshow; its limits are design decisions, UNTESTED."""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from dramakit.findings import FixKind, Issue
from dramakit.package_terms import Origin
from dramakit.plan_shots import movement_of, size_of
from dramakit.shot_list import ListedShot, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, folded, shown, words

LOG = logging.getLogger(__name__)

# Design decisions of 2026-10-25, measured on no population. From this many shots on,
# one shot moves a share by less than 20 points.
MIN_SHOTS = 6
# "Mostly" in plain terms: a sameness counts when it covers more than half of the shots.
MAJORITY = 0.5
# From this share of shared words two descriptions name the same action in other words.
NEAR_DUPLICATE = 0.8
# A majority of the five signs, so a calm piece that repeats itself in one or two ways passes.
SIGNS_TO_FLAG = 3

Value = TypeVar("Value", bound=Hashable)


@dataclass(frozen=True)
class Sign:
    """One kind of sameness that covers more than half of the shots, and how to undo it."""

    name: str
    count: int
    found: str
    remedy: str


# Gets the plan in play order and the most shots one sameness may cover; None when within it.
SignFinder = Callable[[Sequence[ListedShot], int], Sign | None]


def slideshow_score(subject: Subject) -> list[Issue]:
    """SHT-028: the plan does not repeat itself in most of the five kinds that make a slideshow."""
    played = main_line(subject.package)
    total = len(played)
    if total < MIN_SHOTS:
        raise Unavailable(
            f"the plan has {counted(total, 'shot')}; "
            f"a slideshow needs at least {MIN_SHOTS} of them to repeat"
        )
    limit = math.floor(total * MAJORITY)
    signs = [sign for find in FINDERS if (sign := find(played, limit)) is not None]
    LOG.debug("slideshow score of %d shots: %d of %d signs", total, len(signs), len(FINDERS))
    if len(signs) < SIGNS_TO_FLAG:
        return []
    return [_issue(signs, total)]


def _issue(signs: Sequence[Sign], total: int) -> Issue:
    found = "; ".join(f"{sign.found} ({sign.count})" for sign in signs)
    remedies = "; ".join(sign.remedy for sign in signs)
    undo = counted(len(signs) - SIGNS_TO_FLAG + 1, "sign")
    return Issue(
        path="shots",
        message=f"The plan reads as a slideshow: {len(signs)} of {len(FINDERS)} kinds of sameness "
        f"cover more than half of its {total} shots ({', '.join(sign.name for sign in signs)}).",
        quote=f"more than half of the {total} shots: {found}",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Undo at least {undo}: {remedies}.",
    )


def _over(values: Iterable[Value | None], limit: int) -> tuple[Value, int] | None:
    """The value more shots than the limit share and how many do; None when no value does."""
    top = Counter(value for value in values if value is not None).most_common(1)
    return top[0] if top and top[0][1] > limit else None


def _sizes(played: Sequence[ListedShot], limit: int) -> Sign | None:
    over = _over((size_of(each.picture.shot) for each in played), limit)
    if over is None:
        return None
    size, count = over
    return Sign(
        name="shot sizes",
        count=count,
        found=f"shots[].camera.size is {shown(size)}",
        remedy=f"give {count - limit} of {count} {shown(size)} shots another size",
    )


def _movements(played: Sequence[ListedShot], limit: int) -> Sign | None:
    over = _over((movement_of(each.picture.shot) for each in played), limit)
    if over is None:
        return None
    movement, count = over
    return Sign(
        name="camera movements",
        count=count,
        found=f"shots[].camera.movement is {shown(movement)}",
        remedy=f"give {count - limit} of {count} {shown(movement)} shots another movement",
    )


def _lengths(played: Sequence[ListedShot], limit: int) -> Sign | None:
    over = _over((each.shot.planned_s for each in played), limit)
    if over is None:
        return None
    length, count = over
    return Sign(
        name="shot lengths",
        count=count,
        found=f"shots[].planned_s is {length}",
        remedy=f"give {count - limit} of {count} shots planned at {length} s another length",
    )


def _descriptions(played: Sequence[ListedShot], limit: int) -> Sign | None:
    earlier: list[frozenset[str]] = []
    repeats = 0
    for each in played:
        said = _words(each.picture.shot.action)
        if not said:
            continue
        if any(_shared(said, before) >= NEAR_DUPLICATE for before in earlier):
            repeats += 1
        earlier.append(said)
    if repeats <= limit:
        return None
    return Sign(
        name="shot descriptions",
        count=repeats,
        found="shots[].action repeats an earlier action",
        remedy=f"rewrite {repeats - limit} of {repeats} repeated descriptions",
    )


def _stills(played: Sequence[ListedShot], limit: int) -> Sign | None:
    count = sum(each.shot.origin is Origin.STILL for each in played)
    if count <= limit:
        return None
    return Sign(
        name="still images",
        count=count,
        found="shots[].origin is still",
        remedy=f"replace {count - limit} of {count} stills by moving shots",
    )


def _words(text: str | None) -> frozenset[str]:
    return frozenset(words(folded(text))) if text else frozenset()


def _shared(first: frozenset[str], second: frozenset[str]) -> float:
    """The share of the words of either text that both texts have."""
    return len(first & second) / len(first | second)


FINDERS: tuple[SignFinder, ...] = (_sizes, _movements, _lengths, _descriptions, _stills)
