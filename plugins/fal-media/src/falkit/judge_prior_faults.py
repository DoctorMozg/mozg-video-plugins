"""Questions about the faults an earlier request of a chain was sent back for."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.judge_shows import Asked
from falkit.text import one_line

LOG = logging.getLogger(__name__)

# A redraw is sent to the judge with a sheet already long; the nearest faults are asked first.
MAX_FAULT_QUESTIONS = 6
FAULT_KEY = "earlier_fault"
# Share of a fault's words that another question's text already holds, from which it is dropped.
_COVERED = 0.6
_STEM = 4


def _words(text: str) -> set[str]:
    """The longer words of a text, cut to a stem so a plural matches its singular."""
    found = re.findall(r"[a-z]+", text.casefold())
    return {word[:_STEM] for word in found if len(word) >= _STEM}


def _already_asked(fault: str, others: Sequence[Asked]) -> bool:
    words = _words(fault)
    if not words:
        return False
    return any(
        len(words & _words(f"{other.ask} {other.look_for}")) / len(words) >= _COVERED
        for other in others
    )


@dataclass(frozen=True)
class EditPictures:
    """The labels of an edit's two comparison pictures: the one it repairs and the chain's root."""

    repaired: str
    root: str


def _edit_ask(pictures: EditPictures) -> str:
    if pictures.repaired == pictures.root:
        return (
            f" Compare with {pictures.repaired} (the picture this edit repairs, which is also "
            "the root, the picture before any fix)."
        )
    return (
        f" Compare with {pictures.repaired} (the picture this edit repairs) and with "
        f"{pictures.root} (the root, the picture before any fix)."
    )


def _edit_look(pictures: EditPictures) -> str:
    return (
        f" Say in the evidence how the fault shows in {pictures.repaired}, in {pictures.root} and "
        "here. A gain that builds over chained edits is judged against where it started as well "
        "as against the step before: a change too small to see against the step before can be a "
        "clear one against the root."
    )


def fault_question(
    fault: str, number: int, *, take: bool, pictures: EditPictures | None = None
) -> Asked:
    # Whole, not clipped as a message quote is: the judge cannot look for half a fault.
    shown = repr(one_line(fault))
    where = "every cell, not only the first and last" if take else "the whole picture"
    ask = (
        f"Does this {'take' if take else 'picture'} show {shown}, a fault an earlier "
        "request of this shot was sent back for, at any point?"
    )
    look = (
        f"Look at {where}. Fail when the fault shows anywhere, even for a moment, and name the "
        "cells or the place where it shows. A pass says what was seen there instead."
    )
    labels: tuple[str, ...] = ()
    if pictures is not None:
        ask += _edit_ask(pictures)
        look += _edit_look(pictures)
        labels = tuple(dict.fromkeys((pictures.repaired, pictures.root)))
    return Asked(
        f"{FAULT_KEY}:{number}",
        "major",
        "other",
        ask,
        look,
        evidence_required=True,
        labels=labels,
        timed=take,
    )


def fault_questions(
    faults: Sequence[str],
    others: Sequence[Asked],
    *,
    take: bool,
    pictures: EditPictures | None = None,
) -> list[Asked]:
    """One question for each earlier fault no other question already asks, at most six.

    An edit passes its `pictures`, so each question compares with the step before and the root.
    """
    open_faults = [each for each in faults if not _already_asked(each, others)]
    kept = open_faults[:MAX_FAULT_QUESTIONS]
    LOG.debug("%d of %d earlier fault(s) are asked", len(kept), len(faults))
    return [
        fault_question(each, number, take=take, pictures=pictures)
        for number, each in enumerate(kept, start=1)
    ]
