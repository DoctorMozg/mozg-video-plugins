"""The rubric a judge scores a piece with: a total, the criteria scored zero, and the band."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from dramakit.review_answer import evidenced
from dramakit.review_data import CRITERIA, MAX_TOTAL, SCORES, Rubric

LOG = logging.getLogger(__name__)

NUMBERS = range(1, CRITERIA + 1)
RUBRIC_PROBLEM = (
    f"rubric needs one entry per criterion 1 to {CRITERIA}: "
    f"score {', '.join(map(str, SCORES[:-1]))} or {SCORES[-1]}, evidence"
)


class Verdict(StrEnum):
    """The three ways a review can end; the band of the rubric and the verdict use the same."""

    SHIP = "ship"
    REVISE = "revise"
    REDO = "redo"


class RubricError(ValueError):
    """A rubric that is not one entry per criterion with a score and a line of evidence."""


@dataclass(frozen=True)
class Band:
    """The verdict a total and its zeros lead to, with the reason when it is not `ship`."""

    verdict: Verdict
    reason: str | None = None

    def __str__(self) -> str:
        return (
            self.verdict.value if self.reason is None else f"{self.verdict.value} ({self.reason})"
        )


@dataclass(frozen=True)
class RubricScore:
    """A scored rubric: the score of each criterion and the band the cut-offs give."""

    scores: Mapping[int, int]
    band: Band

    @property
    def total(self) -> int:
        return sum(self.scores.values())

    @property
    def zeros(self) -> tuple[int, ...]:
        return tuple(number for number in sorted(self.scores) if self.scores[number] == 0)

    def line(self) -> str:
        zeros = ", ".join(map(str, self.zeros)) or "none"
        return f"rubric: {self.total} of {MAX_TOTAL}; zero on {zeros}; band {self.band}"


def band_of(scores: Mapping[int, int], rubric: Rubric) -> Band:
    """The band of a total: below `revise_from` redo, below `ship_from` revise, and a zero on a
    guarded criterion keeps a high total from shipping.
    """
    total = sum(scores.values())
    if total < rubric.revise_from:
        return Band(Verdict.REDO, f"total below {rubric.revise_from}")
    if total < rubric.ship_from:
        return Band(Verdict.REVISE, f"total below {rubric.ship_from}")
    zeros = [str(number) for number in rubric.guarded if scores.get(number) == 0]
    if zeros:
        return Band(Verdict.REVISE, f"zero on guarded criterion {', '.join(zeros)}")
    return Band(Verdict.SHIP)


def score_rubric(raw: object, rubric: Rubric) -> RubricScore:
    """Scores the entries of a judge's rubric; raises `RubricError` unless there is exactly one,
    with a whole score from the grid and some evidence, for each of the criteria.
    """
    entries = [each for each in raw if isinstance(each, Mapping)] if isinstance(raw, list) else []
    scores = {
        each["criterion"]: each["score"]
        for each in entries
        if _whole(each.get("criterion")) and each["criterion"] in NUMBERS
        if _whole(each.get("score")) and each["score"] in SCORES
        if evidenced(each)
    }
    if len(entries) != CRITERIA or sorted(scores) != list(NUMBERS):
        raise RubricError(RUBRIC_PROBLEM)
    result = RubricScore(scores, band_of(scores, rubric))
    LOG.info("the rubric scores %d of %d, band %s", result.total, MAX_TOTAL, result.band)
    return result


def _whole(value: object) -> bool:
    # A bool is an int to Python, but a score of True is no score.
    return type(value) is int
