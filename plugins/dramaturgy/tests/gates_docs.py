"""Gate plans for tests: parts to build a small plan from, the shipped data and a run."""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import cast

import pytest
from document_edits import Json
from dramakit.cli import CommandLine
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.gates import Gate, GatePlan, GateRow, Question
from dramakit.gates_cli import gates_command
from dramakit.gates_loader import DEFAULT_PATH, GatePlanSource, load_gates
from dramakit.review_data import ReviewData
from dramakit.review_loader import load_review
from dramakit.strict_json import read_json_file
from fixtures_rules import TODAY

RunGates = Callable[..., tuple[int, str, str]]

SUPPORT = Evidence(EvidenceKind.DEFINITION, "a test table", "a plan made for a test", None, TODAY)


def gate(gate_id: str, *skills: str) -> Gate:
    return Gate(gate_id, skills, (SUPPORT,))


def row(up_to_s: int, *questions: Question) -> GateRow:
    return GateRow(up_to_s, questions)


def ask(*gates: str, per_act: bool = False) -> Question:
    return Question(gates, per_act)


def small_plan() -> GatePlan:
    """Two gates: G1 after the brief, G2 after the story and the bible; merged up to a minute."""
    return GatePlan(
        (gate("G1", "drama-brief"), gate("G2", "drama-story", "drama-bible")),
        (row(60, ask("G1", "G2")), row(120, ask("G1"), ask("G2", per_act=True))),
    )


def one_gate_plan(review: ReviewData) -> GatePlan:
    """G1 alone, asked by every runtime class of `review`, as the small review file asks it."""
    rows = tuple(row(item.seconds, *item.questions) for item in review.classes)
    return GatePlan((gate("G1", "drama-brief"),), rows)


def shipped_data() -> Json:
    """The gates file as decoded JSON, afresh on every call so that a test may edit it."""
    return cast(Json, read_json_file(DEFAULT_PATH, "the gates file"))


def shipped_plan() -> GatePlan:
    """The shipped gates with the rows of the shipped runtime classes."""
    return load_gates(load_review())


@pytest.fixture(scope="module")
def shipped_gates() -> GatePlan:
    return shipped_plan()


@pytest.fixture
def run_gates() -> RunGates:
    """Runs `dramakit gates` on the arguments; `plan` serves another table than the shipped one."""

    def run(*argv: str, plan: GatePlanSource = shipped_plan) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = CommandLine("dramakit", [gates_command(plan)]).run(["gates", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run
