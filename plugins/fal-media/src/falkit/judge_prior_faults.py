"""Questions about the faults an earlier request of a chain was sent back for."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence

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


def fault_question(fault: str, number: int, *, take: bool) -> Asked:
    # Whole, not clipped as a message quote is: the judge cannot look for half a fault.
    shown = repr(one_line(fault))
    where = "every cell, not only the first and last" if take else "the whole picture"
    return Asked(
        f"{FAULT_KEY}:{number}",
        "major",
        "other",
        f"Does this {'take' if take else 'picture'} show {shown}, a fault an earlier "
        "request of this shot was sent back for, at any point?",
        f"Look at {where}. Fail when the fault shows anywhere, even for a moment, and name the "
        "cells or the place where it shows. A pass says what was seen there instead.",
        evidence_required=True,
        timed=take,
    )


def fault_questions(faults: Sequence[str], others: Sequence[Asked], *, take: bool) -> list[Asked]:
    """One question for each earlier fault no other question already asks, at most six."""
    open_faults = [each for each in faults if not _already_asked(each, others)]
    kept = open_faults[:MAX_FAULT_QUESTIONS]
    LOG.debug("%d of %d earlier fault(s) are asked", len(kept), len(faults))
    return [fault_question(each, number, take=take) for number, each in enumerate(kept, start=1)]
