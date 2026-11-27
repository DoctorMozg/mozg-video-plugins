"""Loading the review file: what it turns into, and how each fault of the file is reported."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.errors import DataFileError, DramaError
from dramakit.review_data import LabelUnit, ReviewData
from dramakit.review_loader import DEFAULT_PATH, load_review, parse_review
from fixtures_review import review_json as review_json  # the fixture
from fixtures_review import row_json

SOURCE = "review.json"
ReviewJson = Callable[[], Json]


def label_json(**changes: object) -> Json:
    return {"kind": "beat", "of": "beat", "values": ["driver", "static"]} | row_json() | changes


def excerpts_json(**changes: object) -> Json:
    return {"rule": "SCR-039", "least": 2} | row_json() | changes


def refused(data: object) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_review(data, SOURCE)
    return str(caught.value)


class TestParseReview:
    def test_the_classes_keep_their_passes_and_the_order_of_the_file(
        self, review_json: ReviewJson
    ) -> None:
        review = parse_review(review_json(), SOURCE)

        assert [(item.seconds, item.joins, item.audition) for item in review.classes] == [
            (30, ("general",), False),
            (60, ("pacing",), False),
            (120, ("theme-tone", "continuity"), True),
        ]

    def test_the_questions_of_a_class_keep_their_gates_their_acts_and_their_order(
        self, review_json: ReviewJson
    ) -> None:
        data = edited(
            review_json(),
            {
                "classes[1].questions": [
                    {"gates": ["G1", "G2"]},
                    {"gates": ["G3"], "per_act": True},
                ]
            },
        )

        review = parse_review(data, SOURCE)

        assert [(each.gates, each.per_act) for each in review.classes[1].questions] == [
            (("G1", "G2"), False),
            (("G3",), True),
        ]

    def test_the_fallback_pass_and_the_statement_of_the_assignment_are_read(
        self, review_json: ReviewJson
    ) -> None:
        review = parse_review(review_json(), SOURCE)

        assert (review.fallback, review.assignment.what) == ("general", "Who reads what.")

    def test_each_excerpt_row_gives_its_rule_the_number_it_needs(
        self, review_json: ReviewJson
    ) -> None:
        data = edited(review_json(), {"excerpts": [excerpts_json(least=3)]})

        assert dict(parse_review(data, SOURCE).least_excerpts) == {"SCR-039": 3}

    def test_the_label_kinds_keep_their_unit_and_their_values(
        self, review_json: ReviewJson
    ) -> None:
        data = edited(review_json(), {"labels": [label_json(of="fact", values=["kept", "broken"])]})

        assert [
            (kind.name, kind.unit, kind.values) for kind in parse_review(data, SOURCE).labels
        ] == [("beat", LabelUnit.FACT, ("kept", "broken"))]

    def test_the_rubric_keeps_its_totals_and_its_guarded_criteria(
        self, review_json: ReviewJson
    ) -> None:
        rubric = parse_review(review_json(), SOURCE).rubric

        assert (rubric.ship_from, rubric.revise_from, rubric.guarded) == (20, 15, (1, 4))

    def test_every_row_keeps_the_evidence_it_was_given(self, review_json: ReviewJson) -> None:
        review = parse_review(review_json(), SOURCE)

        entry = review.classes[0].fact.evidence[0]
        assert (entry.source, entry.verified_on.isoformat() if entry.verified_on else None) == (
            "contracts/production-package/schema.json",
            "2026-10-19",
        )

    def test_a_row_without_a_day_is_untested(self, review_json: ReviewJson) -> None:
        data = edited(review_json(), {"rubric.ship_from.evidence[0].verified_on": None})

        entry = parse_review(data, SOURCE).rubric.facts["ship_from"].evidence[0]

        assert entry.verified_on is None


TOP_LEVEL_FAULTS = [
    pytest.param({"classes": None}, "classes must be a list, got null", id="classes null"),
    pytest.param({"assignment": None}, "the assignment must be an object, got null", id="no row"),
    pytest.param({"rubric": []}, "the rubric must be an object, got a list", id="rubric list"),
]

FIELD_FAULTS = [
    pytest.param(
        {"assignment.fallback": 3},
        "the assignment.fallback must be text, got a number",
        id="fallback number",
    ),
    pytest.param(
        {"assignment.extra": 1}, "the assignment has unknown keys ['extra']", id="assignment key"
    ),
    pytest.param(
        {"classes[1].seconds": 60.5},
        "classes[1]: seconds must be a whole number, got 60.5",
        id="seconds float",
    ),
    pytest.param(
        {"classes[1].seconds": "60"},
        "classes[1]: seconds must be a whole number, got text",
        id="seconds text",
    ),
    pytest.param(
        {"classes[1].joins": "pacing"},
        "classes[1]: joins must be a list, got text",
        id="joins text",
    ),
    pytest.param(
        {"classes[1].joins": [3]},
        "classes[1]: joins[0] must be text, got a number",
        id="join number",
    ),
    pytest.param(
        {"classes[1].joins": ["Pacing"]},
        "classes[1]: a pass joining the 60 s class is a lower case word",
        id="join spelling",
    ),
    pytest.param(
        {"classes[1].audition": "yes"},
        "classes[1]: audition must be true or false, got text",
        id="audition text",
    ),
    pytest.param(
        {"classes[1].audition": None},
        "classes[1]: audition must be true or false, got null",
        id="audition null",
    ),
    pytest.param(
        {"classes[1].questions": None},
        "classes[1]: questions must be a list, got null",
        id="questions null",
    ),
    pytest.param(
        {"classes[1].questions": [{"gates": "G1"}]},
        "classes[1]: questions[0].gates must be a list, got text",
        id="question gates text",
    ),
    pytest.param(
        {"classes[1].questions": [{"gates": ["G1"], "per_act": "yes"}]},
        "classes[1]: questions[0].per_act must be true or false, got text",
        id="question per_act text",
    ),
    pytest.param(
        {"classes[1].questions": [{"gates": ["G1"], "extra": 1}]},
        "classes[1]: questions[0] has unknown keys ['extra']",
        id="question key",
    ),
    pytest.param(
        {"classes[1].questions": [{"gates": []}]},
        "classes[1]: a question names at least one gate",
        id="question without a gate",
    ),
    pytest.param(
        {"classes[1].questions": []},
        "classes[1]: the 60 s class puts no question to the user",
        id="class without a question",
    ),
    pytest.param(
        {"classes[2].evidence": []},
        "classes[2]: the row 'A row of the review file.' needs at least one evidence entry",
        id="class without evidence",
    ),
    pytest.param(
        {"classes[0].what": "two\nlines"},
        "classes[0]: what a data row says must be a single clean line",
        id="what with a break",
    ),
    pytest.param(
        {"rubric.ship_from.value": 20.5},
        "rubric.ship_from.value must be a whole number, got 20.5",
        id="ship_from float",
    ),
    pytest.param(
        {"rubric.guarded_criteria.value": 4},
        "rubric.guarded_criteria.value must be a list, got a number",
        id="guarded number",
    ),
    pytest.param(
        {"rubric.guarded_criteria.value": ["1"]},
        "rubric.guarded_criteria.value[0] must be a whole number, got text",
        id="guarded text",
    ),
    pytest.param(
        {"rubric.revise_from": None},
        "rubric.revise_from must be an object, got null",
        id="revise_from null",
    ),
    pytest.param(
        {"rubric.ship_from.evidence[0].kind": "rumour"},
        "rubric.ship_from.evidence[0].kind must be one of",
        id="evidence kind",
    ),
    pytest.param(
        {"labels": [label_json(of="scene")]},
        "labels[0]: of must be one of ['beat', 'fact', 'line', 'piece'], got 'scene'",
        id="label of no unit",
    ),
    pytest.param(
        {"excerpts": [excerpts_json(least="two")]},
        "excerpts[0]: least must be a whole number, got text",
        id="excerpts in words",
    ),
    pytest.param(
        {"excerpts": [excerpts_json(why="two lines")]},
        "excerpts[0]: the excerpt rule has unknown keys ['why']",
        id="excerpt row with an unknown key",
    ),
]

SHAPE_FAULTS = [
    pytest.param(
        {"classes": lambda old: list(reversed(old))},
        "the runtime classes run from the shortest, once each; got [120, 60, 30]",
        id="classes reversed",
    ),
    pytest.param(
        {"classes[1].seconds": 30},
        "the runtime classes run from the shortest, once each; got [30, 30, 120]",
        id="class twice",
    ),
    pytest.param(
        {"classes[1].joins": ["general", "pacing"]},
        "the passes ['general'] join the review at more than one class",
        id="pass twice",
    ),
    pytest.param(
        {"assignment.fallback": "pacing"},
        "the fallback pass 'pacing' must join at the shortest class",
        id="fallback late",
    ),
    pytest.param(
        {"rubric.revise_from.value": 20},
        "the totals must satisfy 0 < revise_from < ship_from <= 24",
        id="totals equal",
    ),
    pytest.param(
        {"rubric.guarded_criteria.value": [1, 13]},
        "the guarded criteria are distinct numbers from 1 to 12",
        id="criterion out of the grid",
    ),
    pytest.param(
        {"rubric.guarded_criteria.value": []},
        "the guarded criteria are distinct numbers from 1 to 12, at least one",
        id="no criterion",
    ),
    pytest.param(
        {"labels": [label_json(values=["driver"])]},
        "labels[0]: the label beat needs two or more distinct values",
        id="label of one value",
    ),
    pytest.param(
        {"labels": [label_json(), label_json(values=["a", "b"])]},
        "a label kind is listed twice: ['beat', 'beat']",
        id="label kind twice",
    ),
    pytest.param(
        {"excerpts": [excerpts_json(least=1)]},
        "excerpts[0]: the excerpts SCR-039 needs must be a whole number, 2 or more, got 1",
        id="one excerpt asked for",
    ),
    pytest.param(
        {"excerpts": [excerpts_json(), excerpts_json(least=3)]},
        "a rule is given its excerpts twice: ['SCR-039', 'SCR-039']",
        id="excerpt rule twice",
    ),
]


class TestParseFaults:
    @pytest.mark.parametrize(("edits", "message"), TOP_LEVEL_FAULTS + FIELD_FAULTS)
    def test_a_fault_of_the_file_is_named_with_its_place(
        self, review_json: ReviewJson, edits: dict[str, object], message: str
    ) -> None:
        assert message in refused(edited(review_json(), edits))

    @pytest.mark.parametrize(("edits", "message"), SHAPE_FAULTS)
    def test_a_review_that_contradicts_itself_is_refused(
        self, review_json: ReviewJson, edits: dict[str, object], message: str
    ) -> None:
        assert message in refused(edited(review_json(), edits))

    @pytest.mark.parametrize("key", ["assignment", "classes", "rubric", "labels", "excerpts"])
    def test_a_part_the_file_leaves_out_is_named(self, review_json: ReviewJson, key: str) -> None:
        data = review_json()
        del data[key]

        assert f"the file is missing ['{key}']" in refused(data)

    def test_a_key_the_file_does_not_know_is_named(self, review_json: ReviewJson) -> None:
        assert "the file has unknown keys ['extra']" in refused(edited(review_json(), {"extra": 1}))

    def test_the_top_level_must_be_an_object(self) -> None:
        assert "the file must be an object, got a list" in refused([])

    def test_a_class_that_leaves_its_questions_out_is_named(self, review_json: ReviewJson) -> None:
        data = review_json()
        del data["classes"][0]["questions"]

        assert "classes[0]: the class is missing ['questions']" in refused(data)

    def test_a_rubric_row_the_file_leaves_out_is_named(self, review_json: ReviewJson) -> None:
        data = review_json()
        del data["rubric"]["guarded_criteria"]

        assert "the rubric is missing ['guarded_criteria']" in refused(data)

    def test_every_fault_is_reported_not_only_the_first(self, review_json: ReviewJson) -> None:
        data = edited(
            review_json(), {"classes[0].seconds": "x", "classes[1].audition": 1, "rubric": None}
        )

        message = refused(data)

        assert "classes[0]: seconds must be a whole number" in message
        assert "classes[1]: audition must be true or false" in message
        assert "the rubric must be an object, got null" in message
        assert "(3 problem(s))" in message

    def test_the_refusal_is_a_data_file_error_of_the_tools(self, review_json: ReviewJson) -> None:
        with pytest.raises(DramaError):
            parse_review(edited(review_json(), {"classes": None}), SOURCE)


class TestLoadFile:
    @staticmethod
    def write(folder: Path, data: object) -> Path:
        path = folder / "review.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_the_file_at_the_path_is_read(self, tmp_path: Path, review_json: ReviewJson) -> None:
        review = load_review(self.write(tmp_path, review_json()))

        assert isinstance(review, ReviewData)
        assert review.rubric.ship_from == 20

    def test_the_load_is_logged_with_the_count_of_classes(
        self, tmp_path: Path, review_json: ReviewJson, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = self.write(tmp_path, review_json())

        with caplog.at_level(logging.INFO, logger="dramakit.review_loader"):
            load_review(path)

        assert f"loaded 3 review classes from {path}" in caplog.text

    def test_without_a_path_the_shipped_file_is_read(self) -> None:
        assert (DEFAULT_PATH.parent.name, DEFAULT_PATH.name) == ("data", "review.json")
        assert load_review().classes

    def test_a_missing_file_is_a_data_file_error_naming_it(self, tmp_path: Path) -> None:
        with pytest.raises(DataFileError, match=r"review\.json"):
            load_review(tmp_path / "review.json")

    def test_a_file_that_is_not_json_is_a_data_file_error(self, tmp_path: Path) -> None:
        path = tmp_path / "review.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(DataFileError, match="not valid JSON"):
            load_review(path)

    def test_a_repeated_key_is_refused_rather_than_silently_merged(self, tmp_path: Path) -> None:
        path = tmp_path / "review.json"
        path.write_text('{"classes": [], "classes": []}', encoding="utf-8")

        with pytest.raises(DataFileError, match="appears twice"):
            load_review(path)

    def test_a_file_with_faulty_rows_is_refused_with_its_path(
        self, tmp_path: Path, review_json: ReviewJson
    ) -> None:
        path = self.write(tmp_path, edited(review_json(), {"classes": None}))

        with pytest.raises(DataFileError, match=str(path)):
            load_review(path)
