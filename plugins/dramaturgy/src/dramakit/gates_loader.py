"""Reads data/gates.json, and the runtime classes of the review data, into a GatePlan."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.gates import Gate, GatePlan, GateRow
from dramakit.jsondata import (
    as_list,
    as_object,
    as_text,
    as_texts,
    broken,
    guarded,
    read_each,
    read_evidence_list,
)
from dramakit.review_data import ReviewData
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "gates.json"

# The rows of the table are the runtime classes of the review data, so the loader is handed them.
GatesSource = Callable[[ReviewData], GatePlan]
# Commands take the finished plan as a function, so a test can serve a small one.
GatePlanSource = Callable[[], GatePlan]


def load_gates(review: ReviewData, path: Path | None = None) -> GatePlan:
    """Loads the shipped gates, or the file at `path`, with the rows of `review`.
    A broken file raises DataFileError.
    """
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the gates file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    plan = parse_gates(data, str(target), review)
    LOG.info("loaded %d gates from %s, with %d rows", len(plan.gates), target, len(plan.rows))
    return plan


def parse_gates(data: object, source: str, review: ReviewData) -> GatePlan:
    """Builds the plan from decoded JSON; `source` only names the file in messages.
    Each runtime class of `review` is a row: it ends at the class's seconds and asks its questions.
    """
    try:
        top = as_object(data, "the file", ("gates",))
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    raw_gates: list[object] = guarded(problems, lambda: as_list(top["gates"], "gates"), [])
    gates = read_each(problems, "gates", raw_gates, _gate)
    if problems:
        raise broken(source, problems)
    try:
        rows = tuple(GateRow(item.seconds, item.questions) for item in review.classes)
        return GatePlan(tuple(gates), rows)
    except ValueError as error:
        message = f"{error}; the rows are the runtime classes of the review data"
        raise broken(source, [message]) from error


def _gate(value: object) -> Gate:
    obj = as_object(value, "the gate", ("id", "skills", "evidence"))
    return Gate(
        id=as_text(obj["id"], "id"),
        skills=as_texts(obj["skills"], "skills"),
        evidence=read_evidence_list(obj["evidence"], "evidence"),
    )
