"""The review data as entries: the passes of each runtime class, the cut-offs of the rubric, the
label kinds and the excerpts a finding of some rules needs.
"""

from __future__ import annotations

import logging

from dramakit.data_entry import Entry, jsonable
from dramakit.data_text import value_text
from dramakit.review_data import (
    RUBRIC_ROWS,
    ExcerptRule,
    LabelKind,
    ReviewData,
    Rubric,
    RuntimeClass,
)

LOG = logging.getLogger(__name__)


def review_entries(review: ReviewData) -> tuple[Entry, ...]:
    """The assignment of rules to passes, each class as `class.120`, each cut-off as
    `rubric.ship_from`, each label kind as `label.beat` and each excerpt rule as
    `excerpts.SCR-039`: the ids the evidence checks of the review file use.
    """
    entries = (
        _assignment(review),
        *(_runtime_class(review, level) for level in review.classes),
        *(_cut_off(review.rubric, name) for name in RUBRIC_ROWS),
        *(_label_kind(kind) for kind in review.labels),
        *(_excerpt_rule(item) for item in review.excerpts),
    )
    LOG.info("%d review entries for %d runtime classes", len(entries), len(review.classes))
    return entries


def _assignment(review: ReviewData) -> Entry:
    return Entry(
        "assignment",
        review.assignment.what,
        {"fallback": review.fallback},
        summary=f"fallback {review.fallback}",
        evidence=review.assignment.evidence,
    )


def _runtime_class(review: ReviewData, level: RuntimeClass) -> Entry:
    passes = review.passes_at(level)
    values = {
        "seconds": level.seconds,
        "joins": level.joins,
        "passes": passes,
        "audition": level.audition,
        "questions": tuple(question.label for question in level.questions),
    }
    return Entry(
        f"class.{level.seconds}",
        level.fact.what,
        values,
        summary=", ".join(passes) + ("; audition" if level.audition else ""),
        evidence=level.fact.evidence,
    )


def _cut_off(rubric: Rubric, name: str) -> Entry:
    # The field that holds the guarded criteria is not named like its row.
    value = {
        "ship_from": rubric.ship_from,
        "revise_from": rubric.revise_from,
        "guarded_criteria": rubric.guarded,
    }[name]
    fact = rubric.facts[name]
    return Entry(
        f"rubric.{name}",
        fact.what,
        {"value": value},
        summary=value_text(jsonable(value)),
        evidence=fact.evidence,
    )


def _label_kind(kind: LabelKind) -> Entry:
    return Entry(
        f"label.{kind.name}",
        kind.fact.what,
        {"of": kind.unit, "values": kind.values},
        summary=f"{kind.unit} {', '.join(kind.values)}",
        evidence=kind.fact.evidence,
    )


def _excerpt_rule(item: ExcerptRule) -> Entry:
    return Entry(
        f"excerpts.{item.rule}",
        item.fact.what,
        {"least": item.least},
        summary=f"{item.least} excerpts",
        evidence=item.fact.evidence,
    )
