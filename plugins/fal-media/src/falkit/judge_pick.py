"""The pick between two passed takes: one answer for each order, checked against its sheet, and a
pick that holds only when both orders name the same take."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.judge_pick_sheet import ORDERS, PICKS, Pick
from falkit.text import quoted

LOG = logging.getLogger(__name__)

ANSWER_KEYS = frozenset({"sheet", "pick", "why"})


@dataclass(frozen=True)
class SetOut:
    """One order as its sheet showed it: the sheet's code, and the takes by their call ids."""

    code: str
    order: int
    first: str
    second: str


@dataclass(frozen=True)
class PickAnswer:
    sheet: str
    pick: Pick
    why: str


def check_pick_answer(document: object) -> PickAnswer:
    """The answer a pick agent gave to one sheet; ValueError says what is wrong with it."""
    if not isinstance(document, dict):
        raise ValueError(f"the answer must be a JSON object, got {quoted(document)}")
    keys = set(document)
    if keys != ANSWER_KEYS:
        found = ", ".join(sorted(str(key) for key in keys)) or "nothing"
        raise ValueError(f"the answer must hold sheet, pick and why and nothing else, got {found}")
    sheet, pick, why = document["sheet"], document["pick"], document["why"]
    if not isinstance(sheet, str) or not sheet.strip():
        raise ValueError(f"sheet must be the sheet code, got {quoted(sheet)}")
    if pick not in PICKS:
        raise ValueError(f"pick must be one of {', '.join(PICKS)}, got {quoted(pick)}")
    if not isinstance(why, str) or not why.strip():
        raise ValueError(f"why must be a sentence, got {quoted(why)}")
    return PickAnswer(sheet, pick, why)


def named(set_out: SetOut, answer: PickAnswer) -> str | None:
    """The take an answer names, by its call id; None for either."""
    if answer.pick == "first":
        return set_out.first
    if answer.pick == "second":
        return set_out.second
    return None


@dataclass(frozen=True)
class PickVerdict:
    """What the two orders say together; `take` is the one named, None when neither or both."""

    take: str | None
    over: tuple[str, ...]
    both_orders: bool
    why: str

    @property
    def holds(self) -> bool:
        return self.take is not None and self.both_orders


def _ordered(answered: Sequence[tuple[SetOut, PickAnswer]]) -> tuple[SetOut, SetOut]:
    if len(answered) != len(ORDERS):
        raise ValueError(f"a pick needs one answer for each of the two orders, got {len(answered)}")
    one, two = sorted((set_out for set_out, _ in answered), key=lambda each: each.order)
    if (one.order, two.order) != ORDERS or (one.first, one.second) != (two.second, two.first):
        raise ValueError("the two answers must be to the two orders of the same two takes")
    return one, two


def decide_pick(answered: Sequence[tuple[SetOut, PickAnswer]]) -> PickVerdict:
    """The pick holds when both orders name the same take; otherwise it is either, and a take
    named in one order only is kept as named once, so the page can say so."""
    one, two = _ordered(answered)
    answers = {set_out.order: answer for set_out, answer in answered}
    names = (named(one, answers[one.order]), named(two, answers[two.order]))
    takes = (one.first, one.second)

    def other(take: str) -> tuple[str, ...]:
        return tuple(each for each in takes if each != take)

    if names[0] is not None and names[0] == names[1]:
        LOG.info("both orders named %s", names[0])
        return PickVerdict(names[0], other(names[0]), True, answers[one.order].why)
    once = [
        (take, answers[order].why)
        for take, order in zip(names, ORDERS, strict=True)
        if take is not None
    ]
    if len(once) == 1:
        take, why = once[0]
        LOG.info("%s was named in one order only, so the pick does not hold", take)
        return PickVerdict(take, other(take), False, why)
    LOG.info("the orders named no same take: %s", ", ".join(str(name) for name in names))
    # With no take to name, the first order's sentence is the one kept.
    return PickVerdict(None, (), False, answers[one.order].why)
