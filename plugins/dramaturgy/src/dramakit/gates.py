"""The gates of a run by runtime, and the skill that puts each question to the user."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from dramakit.evidence import Evidence
from dramakit.stages import STAGES
from dramakit.validate import is_number, is_whole

_GATE_ID = re.compile(r"G[1-9][0-9]*")
# The order the skills work in is the order of the stages, written down once, there.
_WORKFLOW = tuple(stage.skill for stage in STAGES)

# Tells whether a skill takes part in the run of one package.
Runs = Callable[[str], bool]


@dataclass(frozen=True)
class Gate:
    """One approval of the workflow and the skills that work toward it, in workflow order."""

    id: str
    skills: tuple[str, ...]
    evidence: tuple[Evidence, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or _GATE_ID.fullmatch(self.id) is None:
            raise ValueError(f"{self.id!r} is not a gate id: a G and a number such as G3")
        object.__setattr__(self, "skills", tuple(self.skills))
        object.__setattr__(self, "evidence", tuple(self.evidence))
        if not self.skills:
            raise ValueError(f"{self.id} needs at least one skill")
        for skill in self.skills:
            if skill not in _WORKFLOW:
                raise ValueError(
                    f"{self.id} names the skill {skill!r}, which writes no stage; "
                    f"the skills are {list(_WORKFLOW)}"
                )
        positions = [_WORKFLOW.index(skill) for skill in self.skills]
        if positions != sorted(set(positions)):
            raise ValueError(f"the skills of {self.id} must be listed once each, in workflow order")
        if not self.evidence:
            raise ValueError(f"{self.id} needs at least one evidence entry")


@dataclass(frozen=True)
class Question:
    """What the user is asked once: one gate, or several merged into a single answer."""

    gates: tuple[str, ...]
    per_act: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "gates", tuple(self.gates))
        if not self.gates:
            raise ValueError("a question names at least one gate")

    @property
    def label(self) -> str:
        return "+".join(self.gates) + (" per act" if self.per_act else "")


@dataclass(frozen=True)
class GateRow:
    """The questions of a run whose runtime is above the row before this one and up to `up_to_s`."""

    up_to_s: int
    questions: tuple[Question, ...]

    def __post_init__(self) -> None:
        if not is_whole(self.up_to_s) or self.up_to_s < 1:
            raise ValueError(f"a gate row ends at a whole number of seconds, got {self.up_to_s!r}")
        object.__setattr__(self, "questions", tuple(self.questions))
        if not self.questions:
            raise ValueError(f"the row up to {self.up_to_s} s asks no question")


def keep_first(row: GateRow) -> GateRow:
    """The row's first question as it stands and every later gate in one question, asked once."""
    first, *rest = row.questions
    if not rest:
        return row
    return GateRow(row.up_to_s, (first, Question(tuple(g for q in rest for g in q.gates))))


def one_question(row: GateRow) -> GateRow:
    """Every gate of the row in one question, asked once by the last skill that runs."""
    return GateRow(row.up_to_s, (Question(tuple(g for q in row.questions for g in q.gates)),))


@dataclass(frozen=True)
class Asked:
    """A question, the skill that puts it, and the skills of its set that run and ask nothing."""

    question: Question
    asked_by: str
    silent: tuple[str, ...]


@dataclass(frozen=True)
class GatePlan:
    """Every gate and every row of the table of gates by runtime."""

    gates: tuple[Gate, ...]
    rows: tuple[GateRow, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "gates", tuple(self.gates))
        object.__setattr__(self, "rows", tuple(self.rows))
        if not self.gates or not self.rows:
            raise ValueError("a gate plan needs at least one gate and one row")
        ids = [gate.id for gate in self.gates]
        if len(set(ids)) != len(ids):
            raise ValueError(f"gate ids must be unique, got {ids}")
        for before, after in zip(self.rows, self.rows[1:], strict=False):
            if before.up_to_s >= after.up_to_s:
                raise ValueError(
                    "rows must run from the shortest runtime to the longest; "
                    f"{after.up_to_s} s comes after {before.up_to_s} s"
                )
        for row in self.rows:
            asked = [gate for question in row.questions for gate in question.gates]
            if asked != ids:
                raise ValueError(
                    f"the row up to {row.up_to_s} s asks {asked}, but the gates are {ids}, "
                    "each asked once and in order"
                )

    def row_for(self, runtime_s: float) -> GateRow:
        """The first row that reaches `runtime_s`: a runtime between two rows takes the longer."""
        if not is_number(runtime_s) or runtime_s <= 0:
            raise ValueError(f"a runtime is a positive number of seconds, got {runtime_s!r}")
        for row in self.rows:
            if runtime_s <= row.up_to_s:
                return row
        raise ValueError(
            f"a runtime of {runtime_s:g} s is longer than the last row of the gate table, "
            f"{self.rows[-1].up_to_s} s"
        )

    def ask(self, row: GateRow, runs: Runs) -> tuple[Asked, ...]:
        """Who puts each question of `row`: the last skill of its set that `runs` in the project."""
        return tuple(self._asked(question, runs) for question in row.questions)

    def _asked(self, question: Question, runs: Runs) -> Asked:
        working = {skill for gate_id in question.gates for skill in self._gate(gate_id).skills}
        taking_part = [skill for skill in _WORKFLOW if skill in working and runs(skill)]
        if not taking_part:
            raise ValueError(f"no skill that works toward {question.label} runs in this project")
        return Asked(question, taking_part[-1], tuple(taking_part[:-1]))

    def _gate(self, gate_id: str) -> Gate:
        for gate in self.gates:
            if gate.id == gate_id:
                return gate
        raise ValueError(
            f"there is no gate {gate_id!r}; the gates are {[g.id for g in self.gates]}"
        )

    def evidence_rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        """The evidence of the gates; a row rests on the evidence of its runtime class."""
        for gate in self.gates:
            yield gate.id, gate.evidence
