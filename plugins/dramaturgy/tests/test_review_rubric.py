"""The rubric of a review: a total, the criteria scored zero, and the band they lead to."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.review_data import Rubric
from dramakit.review_rubric import (
    RUBRIC_PROBLEM,
    Band,
    RubricError,
    Verdict,
    band_of,
    score_rubric,
)
from fixtures_review import MakeRubric
from fixtures_review import make_rubric as make_rubric  # the fixture

Rows = list[dict[str, object]]

ALL_TWO = [2] * 12


def rows_of(scores: list[int]) -> Rows:
    return [
        {"criterion": number, "score": score, "evidence": f"read field {number}"}
        for number, score in enumerate(scores, 1)
    ]


@pytest.fixture
def rubric(make_rubric: MakeRubric) -> Rubric:
    """The cut-offs of the research grid: ship from 20, revise from 15, four guarded criteria."""
    return make_rubric(ship_from=20, revise_from=15, guarded=(1, 4, 7, 11))


class TestTheBand:
    @pytest.mark.parametrize(
        ("scores", "band"),
        [
            (ALL_TWO, "ship"),
            ([2] * 8 + [1] * 4, "ship"),
            ([2] * 11 + [0], "ship"),
            ([2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 0], "revise (total below 20)"),
            ([2, 2, 2, 0, 2, 2, 2, 2, 2, 2, 2, 0], "revise (zero on guarded criterion 4)"),
            ([0, 2, 2, 0, 2, 2, 2, 2, 2, 2, 2, 2], "revise (zero on guarded criterion 1, 4)"),
            ([2, 2, 2, 2, 2, 2, 0, 2, 2, 2, 2, 0], "revise (zero on guarded criterion 7)"),
            ([2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 0, 0], "revise (zero on guarded criterion 11)"),
            ([2, 2, 2, 2, 2, 2, 1, 1, 1, 0, 0, 0], "revise (total below 20)"),
            ([2, 2, 2, 2, 2, 1, 1, 1, 1, 0, 0, 0], "redo (total below 15)"),
            ([0] * 12, "redo (total below 15)"),
        ],
    )
    def test_it_follows_the_total_and_the_zeros_on_guarded_criteria(
        self, rubric: Rubric, scores: list[int], band: str
    ) -> None:
        assert str(score_rubric(rows_of(scores), rubric).band) == band

    def test_a_total_that_equals_a_cut_off_is_on_the_better_side(self, rubric: Rubric) -> None:
        at_ship = {number: score for number, score in enumerate([2] * 8 + [1] * 4, 1)}
        at_revise = {number: score for number, score in enumerate([2, 2, 2] + [1] * 9, 1)}

        assert band_of(at_ship, rubric).verdict is Verdict.SHIP
        assert band_of(at_revise, rubric).verdict is Verdict.REVISE

    def test_the_cut_offs_come_from_the_data_and_not_from_the_code(
        self, make_rubric: MakeRubric
    ) -> None:
        strict = make_rubric(ship_from=24, revise_from=23, guarded=(2,))
        scores = {number: 2 for number in range(1, 13)} | {5: 1}

        assert band_of(scores, strict) == Band(Verdict.REVISE, "total below 24")
        assert band_of({**scores, 5: 0}, strict) == Band(Verdict.REDO, "total below 23")

    def test_a_guarded_criterion_that_scored_well_keeps_nothing_from_shipping(
        self, make_rubric: MakeRubric
    ) -> None:
        only_two = make_rubric(guarded=(2,))
        scores = {number: 2 for number in range(1, 13)} | {1: 0}

        assert band_of(scores, only_two) == Band(Verdict.SHIP)


class TestScoreRubric:
    def test_the_line_gives_the_total_the_zero_criteria_and_the_band(self, rubric: Rubric) -> None:
        scores = [2, 2, 1, 0, 2, 2, 2, 1, 2, 2, 0, 2]

        line = score_rubric(rows_of(scores), rubric).line()

        assert line == "rubric: 18 of 24; zero on 4, 11; band revise (total below 20)"

    def test_a_rubric_with_no_zero_says_so(self, rubric: Rubric) -> None:
        assert score_rubric(rows_of(ALL_TWO), rubric).line() == (
            "rubric: 24 of 24; zero on none; band ship"
        )

    def test_the_entries_may_come_in_any_order(self, rubric: Rubric) -> None:
        rows = rows_of([0] + [2] * 11)

        assert score_rubric(rows[::-1], rubric).zeros == (1,)

    def test_the_scored_rubric_keeps_the_score_of_each_criterion(self, rubric: Rubric) -> None:
        scored = score_rubric(rows_of([2, 1, 0] * 4), rubric)

        assert (scored.scores[1], scored.scores[2], scored.scores[3]) == (2, 1, 0)
        assert scored.total == 12

    @pytest.mark.parametrize(
        "damage",
        [
            pytest.param(lambda rows: rows[:-1], id="a criterion missing"),
            pytest.param(lambda rows: [*rows, rows[0]], id="a thirteenth entry"),
            pytest.param(
                lambda rows: [{**rows[0], "score": 3}, *rows[1:]], id="score off the grid"
            ),
            pytest.param(lambda rows: [{**rows[0], "score": -1}, *rows[1:]], id="score below it"),
            pytest.param(
                lambda rows: [{**rows[0], "score": 1.0}, *rows[1:]], id="score of a float"
            ),
            pytest.param(lambda rows: [{**rows[0], "score": True}, *rows[1:]], id="a true score"),
            pytest.param(lambda rows: [{**rows[0], "score": "2"}, *rows[1:]], id="a text score"),
            pytest.param(lambda rows: [{**rows[0], "evidence": " "}, *rows[1:]], id="no evidence"),
            pytest.param(
                lambda rows: [rows[0] | {"evidence": None}, *rows[1:]], id="null evidence"
            ),
            pytest.param(lambda rows: [{**rows[0], "criterion": 2}, *rows[1:]], id="repeated"),
            pytest.param(lambda rows: [{**rows[0], "criterion": 13}, *rows[1:]], id="criterion 13"),
            pytest.param(lambda rows: [{**rows[0], "criterion": 0}, *rows[1:]], id="criterion 0"),
            pytest.param(lambda rows: [{**rows[0], "criterion": True}, *rows[1:]], id="true"),
            pytest.param(lambda rows: [{"criterion": 1}, *rows[1:]], id="an entry without a score"),
            pytest.param(lambda rows: [*rows[1:], "criterion 1"], id="an entry that is no object"),
            pytest.param(lambda rows: "twelve", id="a rubric that is text"),
            pytest.param(lambda rows: None, id="no rubric"),
            pytest.param(lambda rows: {"1": 2}, id="a rubric that is an object"),
            pytest.param(lambda rows: [], id="an empty rubric"),
        ],
    )
    def test_a_rubric_that_is_not_one_scored_entry_per_criterion_is_refused(
        self, rubric: Rubric, damage: Callable[[Rows], object]
    ) -> None:
        with pytest.raises(RubricError, match="rubric needs one entry per criterion 1 to 12"):
            score_rubric(damage(rows_of([1] * 12)), rubric)

    def test_the_refusal_names_the_grid_of_scores(self, rubric: Rubric) -> None:
        assert RUBRIC_PROBLEM == (
            "rubric needs one entry per criterion 1 to 12: score 0, 1 or 2, evidence"
        )


class TestTheVerdicts:
    def test_the_words_are_those_a_judge_answers_with(self) -> None:
        assert [verdict.value for verdict in Verdict] == ["ship", "revise", "redo"]
