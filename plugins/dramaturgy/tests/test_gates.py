"""The gates by runtime: the row of a runtime, who asks each question, the faults of a file."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from document_edits import Json, edited
from dramakit.errors import DataFileError
from dramakit.gates import Gate, GatePlan, GateRow, Runs
from dramakit.gates_loader import load_gates, parse_gates
from dramakit.review_data import ReviewData
from dramakit.review_loader import parse_review
from fixtures_review import review_json as review_json  # the fixture
from fixtures_review import shipped_review as shipped_review  # the fixture
from fixtures_review import small_review as small_review  # the fixture
from gates_docs import ask, gate, row, shipped_data, small_plan
from gates_docs import shipped_gates as shipped_gates  # the fixture

Who = list[tuple[str, str, tuple[str, ...]]]

# Question, the skill that asks it, and the skills of its set that run and ask nothing.
ASKED_WITH_BIBLE: dict[int, Who] = {
    30: [
        ("G1+G2", "drama-bible", ("drama-brief", "drama-story")),
        ("G3+G4+G5", "drama-package", ("drama-script", "drama-shots", "drama-audio")),
    ],
    60: [
        ("G1+G2", "drama-bible", ("drama-brief", "drama-story")),
        ("G3", "drama-script", ()),
        ("G4+G5", "drama-package", ("drama-shots", "drama-audio")),
    ],
    120: [
        ("G1", "drama-brief", ()),
        ("G2", "drama-bible", ("drama-story",)),
        ("G3", "drama-script", ()),
        ("G4+G5", "drama-package", ("drama-shots", "drama-audio")),
    ],
    300: [
        ("G1", "drama-brief", ()),
        ("G2", "drama-bible", ("drama-story",)),
        ("G3 per act", "drama-script", ()),
        ("G4 per act", "drama-audio", ("drama-shots",)),
        ("G5", "drama-package", ()),
    ],
}

# The same rows when nothing is invented: the story skill holds G2.
ASKED_WITHOUT_BIBLE: dict[int, Who] = {
    30: [
        ("G1+G2", "drama-story", ("drama-brief",)),
        ("G3+G4+G5", "drama-package", ("drama-script", "drama-shots", "drama-audio")),
    ],
    60: [
        ("G1+G2", "drama-story", ("drama-brief",)),
        ("G3", "drama-script", ()),
        ("G4+G5", "drama-package", ("drama-shots", "drama-audio")),
    ],
    120: [
        ("G1", "drama-brief", ()),
        ("G2", "drama-story", ()),
        ("G3", "drama-script", ()),
        ("G4+G5", "drama-package", ("drama-shots", "drama-audio")),
    ],
    300: [
        ("G1", "drama-brief", ()),
        ("G2", "drama-story", ()),
        ("G3 per act", "drama-script", ()),
        ("G4 per act", "drama-audio", ("drama-shots",)),
        ("G5", "drama-package", ()),
    ],
}


def every_skill(skill: str) -> bool:
    return True


def without_bible(skill: str) -> bool:
    return skill != "drama-bible"


def who(plan: GatePlan, runtime_s: float, runs: Runs) -> Who:
    return [
        (asked.question.label, asked.asked_by, asked.silent)
        for asked in plan.ask(plan.row_for(runtime_s), runs)
    ]


class TestRowOfARuntime:
    @pytest.mark.parametrize(
        ("runtime_s", "up_to_s"),
        [
            (1, 30),
            (29.9, 30),
            (30, 30),
            (30.1, 60),
            (45, 60),
            (60, 60),
            (61, 120),
            (120, 120),
            (121, 300),
            (299.5, 300),
            (300, 300),
        ],
    )
    def test_a_runtime_takes_the_next_longer_row_and_a_short_one_the_first(
        self, shipped_gates: GatePlan, runtime_s: float, up_to_s: int
    ) -> None:
        assert shipped_gates.row_for(runtime_s).up_to_s == up_to_s

    @pytest.mark.parametrize("runtime_s", [300.5, 301, 420])
    def test_a_runtime_longer_than_the_last_row_is_refused_with_that_row(
        self, shipped_gates: GatePlan, runtime_s: float
    ) -> None:
        with pytest.raises(ValueError, match=r"longer than the last row of the gate table, 300 s"):
            shipped_gates.row_for(runtime_s)

    @pytest.mark.parametrize("runtime_s", [0, -5, math.nan, math.inf, True, "30", None])
    def test_a_runtime_that_is_no_positive_number_is_refused(
        self, shipped_gates: GatePlan, runtime_s: object
    ) -> None:
        with pytest.raises(ValueError, match="positive number of seconds"):
            shipped_gates.row_for(cast(float, runtime_s))


class TestWhoAsks:
    @pytest.mark.parametrize("up_to_s", list(ASKED_WITH_BIBLE))
    def test_the_last_skill_of_each_set_asks_when_the_bible_runs(
        self, shipped_gates: GatePlan, up_to_s: int
    ) -> None:
        assert who(shipped_gates, up_to_s, every_skill) == ASKED_WITH_BIBLE[up_to_s]

    @pytest.mark.parametrize("up_to_s", list(ASKED_WITHOUT_BIBLE))
    def test_the_story_skill_holds_the_second_gate_when_nothing_is_invented(
        self, shipped_gates: GatePlan, up_to_s: int
    ) -> None:
        assert who(shipped_gates, up_to_s, without_bible) == ASKED_WITHOUT_BIBLE[up_to_s]

    def test_a_gate_is_asked_by_the_last_skill_of_its_set_that_runs_whatever_the_data_says(
        self,
    ) -> None:
        plan = small_plan()

        assert who(plan, 60, lambda skill: skill == "drama-brief") == [("G1+G2", "drama-brief", ())]

    def test_a_set_in_which_no_skill_runs_is_refused_by_name(self) -> None:
        plan = small_plan()

        with pytest.raises(ValueError, match=r"no skill that works toward G1\+G2 runs"):
            plan.ask(plan.row_for(60), lambda skill: False)


class TestPlanFaults:
    @pytest.mark.parametrize(
        ("build", "message"),
        [
            (lambda: gate("g1", "drama-brief"), "not a gate id"),
            (lambda: gate("G0", "drama-brief"), "not a gate id"),
            (lambda: gate("G1"), "needs at least one skill"),
            (lambda: gate("G1", "drama-poetry"), "writes no stage"),
            (lambda: gate("G1", "drama-story", "drama-brief"), "in workflow order"),
            (lambda: gate("G1", "drama-brief", "drama-brief"), "once each"),
            (lambda: Gate("G1", ("drama-brief",), ()), "at least one evidence entry"),
            (lambda: ask(), "at least one gate"),
            (lambda: row(0, ask("G1")), "whole number of seconds"),
            (lambda: row(cast(int, 30.5), ask("G1")), "whole number of seconds"),
            (lambda: row(30), "asks no question"),
        ],
    )
    def test_a_part_that_breaks_its_own_rules_is_refused(
        self, build: Callable[[], object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            build()

    @pytest.mark.parametrize(
        ("gates", "rows", "message"),
        [
            ((), (row(60, ask("G1")),), "at least one gate"),
            ((gate("G1", "drama-brief"),), (), "at least one gate"),
            (
                (gate("G1", "drama-brief"), gate("G1", "drama-story")),
                (row(60, ask("G1", "G1")),),
                "gate ids must be unique",
            ),
            (
                (gate("G1", "drama-brief"),),
                (row(60, ask("G1")), row(60, ask("G1"))),
                "shortest runtime to the longest",
            ),
            (
                (gate("G1", "drama-brief"),),
                (row(120, ask("G1")), row(60, ask("G1"))),
                "shortest runtime to the longest",
            ),
            (
                (gate("G1", "drama-brief"), gate("G2", "drama-story")),
                (row(60, ask("G1")),),
                r"asks \['G1'\], but the gates are \['G1', 'G2'\]",
            ),
            (
                (gate("G1", "drama-brief"), gate("G2", "drama-story")),
                (row(60, ask("G2"), ask("G1")),),
                "each asked once and in order",
            ),
            (
                (gate("G1", "drama-brief"), gate("G2", "drama-story")),
                (row(60, ask("G1", "G2"), ask("G2")),),
                "each asked once and in order",
            ),
        ],
    )
    def test_a_table_that_skips_repeats_or_reorders_a_gate_is_refused(
        self, gates: tuple[Gate, ...], rows: tuple[GateRow, ...], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            GatePlan(gates, rows)


class TestLoader:
    def test_the_shipped_plan_holds_the_five_gates_and_a_row_for_each_runtime_class(
        self, shipped_gates: GatePlan
    ) -> None:
        assert [g.id for g in shipped_gates.gates] == ["G1", "G2", "G3", "G4", "G5"]
        assert [r.up_to_s for r in shipped_gates.rows] == [30, 60, 120, 300]

    def test_a_row_is_read_with_its_questions_and_the_acts_they_are_asked_by(
        self, shipped_gates: GatePlan
    ) -> None:
        questions = shipped_gates.row_for(300).questions

        assert [(q.gates, q.per_act) for q in questions] == [
            (("G1",), False),
            (("G2",), False),
            (("G3",), True),
            (("G4",), True),
            (("G5",), False),
        ]

    def test_the_rows_are_the_runtime_classes_of_the_review_with_their_questions(
        self, small_review: ReviewData
    ) -> None:
        data = edited(shipped_data(), {"gates": lambda old: old[:1]})

        plan = parse_gates(data, "gates.json", small_review)

        assert [(r.up_to_s, [q.label for q in r.questions]) for r in plan.rows] == [
            (30, ["G1"]),
            (60, ["G1"]),
            (120, ["G1"]),
        ]

    def test_a_question_that_names_a_gate_the_file_lacks_is_refused_with_its_row(
        self, review_json: Callable[[], Json]
    ) -> None:
        edits = {"classes": lambda old: old[:1], "classes[0].questions": [{"gates": ["G9"]}]}
        review = parse_review(edited(review_json(), edits), "the small review")
        data = edited(shipped_data(), {"gates": lambda old: old[:1]})

        with pytest.raises(
            DataFileError, match=r"the row up to 30 s asks \['G9'\], but the gates are \['G1'\]"
        ):
            parse_gates(data, "gates.json", review)

    def test_every_fault_of_the_file_is_reported_at_once(
        self, tmp_path: Path, shipped_review: ReviewData
    ) -> None:
        data = edited(
            shipped_data(),
            {
                "gates[0].id": "first",
                "gates[2].skills": ["drama-poetry"],
                "gates[3].evidence": None,
            },
        )
        path = tmp_path / "gates.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(DataFileError) as caught:
            load_gates(shipped_review, path)

        message = str(caught.value)
        assert "3 problem(s)" in message
        assert "gates[0] (first)" in message
        assert "gates[2] (G3)" in message
        assert "gates[3] (G4): evidence must be a list" in message

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            ({"gates[0].extra": 1}, "unknown keys"),
            ({"gates[0].evidence": None}, "evidence must be a list"),
            ({"gates[0].skills": "drama-brief"}, "skills must be a list"),
            ({"rows": []}, r"the file has unknown keys \['rows'\]"),
        ],
    )
    def test_a_shape_the_file_may_not_take_is_named(
        self, shipped_review: ReviewData, edits: dict[str, object], message: str
    ) -> None:
        with pytest.raises(DataFileError, match=message):
            parse_gates(edited(shipped_data(), edits), "gates.json", shipped_review)

    def test_gates_that_the_rows_do_not_ask_make_the_file_refuse_to_load(
        self, shipped_review: ReviewData
    ) -> None:
        data = edited(shipped_data(), {"gates": lambda old: old[:4]})

        with pytest.raises(
            DataFileError,
            match=r"the row up to 30 s asks \['G1', 'G2', 'G3', 'G4', 'G5'\], but the gates are "
            r"\['G1', 'G2', 'G3', 'G4'\].*the rows are the runtime classes of the review data",
        ):
            parse_gates(data, "gates.json", shipped_review)

    @pytest.mark.parametrize("data", [[], "gates", None, {}, {"gates": []}, {"rows": []}])
    def test_a_file_that_is_not_an_object_with_the_list_of_gates_is_refused(
        self, shipped_review: ReviewData, data: object
    ) -> None:
        with pytest.raises(DataFileError, match=r"gates\.json"):
            parse_gates(data, "gates.json", shipped_review)

    def test_a_file_that_is_not_there_is_a_data_file_error(
        self, tmp_path: Path, shipped_review: ReviewData
    ) -> None:
        missing = tmp_path / "gates.json"

        with pytest.raises(DataFileError, match=re.escape(f"the gates file not found: {missing}")):
            load_gates(shipped_review, missing)

    def test_text_that_is_not_json_is_a_data_file_error(
        self, tmp_path: Path, shipped_review: ReviewData
    ) -> None:
        path = tmp_path / "gates.json"
        path.write_text("{", encoding="utf-8")

        with pytest.raises(DataFileError, match="is not valid JSON"):
            load_gates(shipped_review, path)


class TestEvidenceOfThePlan:
    def test_every_gate_hands_over_its_evidence_once_and_a_row_has_none_of_its_own(
        self, shipped_gates: GatePlan
    ) -> None:
        rows: list[tuple[str, int]] = [
            (name, len(entries)) for name, entries in shipped_gates.evidence_rows()
        ]

        assert [name for name, _ in rows] == ["G1", "G2", "G3", "G4", "G5"]
        assert all(count > 0 for _, count in rows)
