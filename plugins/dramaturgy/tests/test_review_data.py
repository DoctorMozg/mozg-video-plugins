"""The review data: which class a piece falls in, which passes run, and what a class may be."""

from __future__ import annotations

import math
from collections.abc import Callable

import pytest
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.gates import Question
from dramakit.review_data import (
    MAX_TOTAL,
    RUBRIC_ROWS,
    LabelKind,
    LabelUnit,
    ReviewData,
)
from fixtures_review import MakeClass, MakeExcerpts, MakeReview, MakeRubric
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_excerpts as make_excerpts  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from fixtures_review import review_json as review_json  # the fixture
from fixtures_review import shipped_review as shipped_review  # the fixture
from fixtures_review import small_review as small_review  # the fixture


class TestRuntimeClassOfAPiece:
    @pytest.mark.parametrize(
        ("runtime_s", "seconds"),
        [(1, 30), (29.9, 30), (30, 30), (30.01, 60), (60, 60), (61, 120), (120, 120)],
    )
    def test_a_piece_takes_the_first_class_at_least_as_long_as_it_is(
        self, small_review: ReviewData, runtime_s: float, seconds: int
    ) -> None:
        assert small_review.runtime_class(runtime_s).seconds == seconds

    @pytest.mark.parametrize("runtime_s", [121, 300, 10_000])
    def test_a_piece_longer_than_every_class_takes_the_last(
        self, small_review: ReviewData, runtime_s: float
    ) -> None:
        assert small_review.runtime_class(runtime_s).seconds == 120

    @pytest.mark.parametrize("runtime_s", [0, -5, math.nan, math.inf, True, "30", None])
    def test_a_runtime_that_is_no_positive_number_is_refused(
        self, small_review: ReviewData, runtime_s: object
    ) -> None:
        with pytest.raises(ValueError, match="the runtime of a piece must be a positive number"):
            small_review.runtime_class(runtime_s)  # type: ignore[arg-type]


class TestPassesOfAClass:
    @pytest.mark.parametrize(
        ("seconds", "passes"),
        [
            (30, ("general",)),
            (60, ("general", "pacing")),
            (120, ("general", "pacing", "theme-tone", "continuity")),
        ],
    )
    def test_a_class_runs_its_own_passes_and_those_of_every_shorter_class(
        self, small_review: ReviewData, seconds: int, passes: tuple[str, ...]
    ) -> None:
        assert small_review.passes_at(small_review.runtime_class(seconds)) == passes

    def test_the_passes_of_the_review_come_in_the_order_the_classes_add_them(
        self, small_review: ReviewData
    ) -> None:
        assert small_review.evaluators == ("general", "pacing", "theme-tone", "continuity")

    def test_a_class_the_review_does_not_have_is_refused(
        self, small_review: ReviewData, make_class: MakeClass
    ) -> None:
        with pytest.raises(ValueError, match="45 s is not a class of this review"):
            small_review.passes_at(make_class(seconds=45))

    def test_only_the_longest_class_has_an_audition(self, small_review: ReviewData) -> None:
        assert [item.audition for item in small_review.classes] == [False, False, True]


class TestRuntimeClass:
    @pytest.mark.parametrize("seconds", [0, -30, 30.5, True, "30", None])
    def test_the_length_is_a_positive_whole_number_of_seconds(
        self, make_class: MakeClass, seconds: object
    ) -> None:
        with pytest.raises(ValueError, match="the length of a runtime class"):
            make_class(seconds=seconds)

    def test_a_class_adds_at_least_one_pass(self, make_class: MakeClass) -> None:
        with pytest.raises(ValueError, match="the 30 s class adds no pass to the review"):
            make_class(joins=())

    def test_a_class_cannot_list_a_pass_twice(self, make_class: MakeClass) -> None:
        with pytest.raises(ValueError, match="the 30 s class lists a pass twice"):
            make_class(joins=("pacing", "pacing"))

    @pytest.mark.parametrize("name", ["", "Pacing", "theme tone", "theme_tone", "1pacing", 7])
    def test_a_pass_is_a_lower_case_word_joined_by_dashes(
        self, make_class: MakeClass, name: object
    ) -> None:
        with pytest.raises(ValueError, match="a pass joining the 30 s class is a lower case word"):
            make_class(joins=(name,))

    def test_a_class_puts_at_least_one_question(self, make_class: MakeClass) -> None:
        with pytest.raises(ValueError, match="the 30 s class puts no question to the user"):
            make_class(questions=())

    def test_the_questions_are_kept_in_the_order_they_were_given(
        self, make_class: MakeClass
    ) -> None:
        questions = [Question(("G1",)), Question(("G2", "G3"), per_act=True)]

        assert make_class(questions=questions).questions == (
            Question(("G1",)),
            Question(("G2", "G3"), per_act=True),
        )

    @pytest.mark.parametrize("audition", [1, "yes", None])
    def test_the_audition_is_true_or_false(self, make_class: MakeClass, audition: object) -> None:
        with pytest.raises(ValueError, match="audition of the 30 s class must be true or false"):
            make_class(audition=audition)


class TestReviewShape:
    def test_the_classes_run_from_the_shortest_once_each(
        self, make_review: MakeReview, make_class: MakeClass
    ) -> None:
        classes = (make_class(seconds=60), make_class(seconds=30, joins=("a",)))

        with pytest.raises(ValueError, match=r"classes run from the shortest.*\[60, 30\]"):
            make_review(classes=classes)

    def test_a_length_cannot_be_a_class_twice(
        self, make_review: MakeReview, make_class: MakeClass
    ) -> None:
        classes = (make_class(), make_class(joins=("pacing",)))

        with pytest.raises(ValueError, match=r"classes run from the shortest.*\[30, 30\]"):
            make_review(classes=classes)

    def test_a_review_needs_a_class(self, make_review: MakeReview) -> None:
        with pytest.raises(ValueError, match="the review needs at least one runtime class"):
            make_review(classes=())

    def test_a_pass_joins_at_one_class_only(
        self, make_review: MakeReview, make_class: MakeClass
    ) -> None:
        classes = (make_class(), make_class(seconds=60, joins=("general", "pacing")))

        with pytest.raises(ValueError, match=r"the passes \['general'\] join the review at more"):
            make_review(classes=classes)

    def test_the_fallback_pass_joins_at_the_shortest_class(
        self, make_review: MakeReview, make_class: MakeClass
    ) -> None:
        classes = (make_class(joins=("pacing",)), make_class(seconds=60, joins=("general",)))

        with pytest.raises(ValueError, match="fallback pass 'general' must join at the shortest"):
            make_review(classes=classes)

    @pytest.mark.parametrize("fallback", ["", "General", "gen eral", 3])
    def test_the_fallback_is_a_lower_case_word_joined_by_dashes(
        self, make_review: MakeReview, fallback: object
    ) -> None:
        with pytest.raises(ValueError, match="the fallback pass is a lower case word"):
            make_review(fallback=fallback)

    def test_the_rows_name_every_fact_of_the_file_in_file_order(
        self, small_review: ReviewData
    ) -> None:
        assert [row_id for row_id, _ in small_review.rows()] == [
            "assignment",
            "class.30",
            "class.60",
            "class.120",
            "rubric.ship_from",
            "rubric.revise_from",
            "rubric.guarded_criteria",
        ]

    def test_every_row_carries_its_evidence(self, small_review: ReviewData) -> None:
        assert all(
            entries and all(isinstance(entry, Evidence) for entry in entries)
            for _, entries in small_review.rows()
        )


class TestRubric:
    def test_the_totals_and_the_guarded_criteria_are_kept(self, small_review: ReviewData) -> None:
        rubric = small_review.rubric

        assert (rubric.ship_from, rubric.revise_from, rubric.guarded) == (20, 15, (1, 4))

    @pytest.mark.parametrize(
        ("ship_from", "revise_from"),
        [(15, 15), (14, 15), (MAX_TOTAL + 1, 15), (20, 0), (20, -1), (20, 15.5), (True, 0)],
    )
    def test_a_piece_is_revised_below_the_total_it_ships_from_and_the_grid_ends_at_its_maximum(
        self, make_rubric: MakeRubric, ship_from: object, revise_from: object
    ) -> None:
        with pytest.raises(ValueError, match="the total"):
            make_rubric(ship_from=ship_from, revise_from=revise_from)

    def test_the_best_possible_score_is_a_total_that_can_be_asked_for(
        self, make_rubric: MakeRubric
    ) -> None:
        assert make_rubric(ship_from=MAX_TOTAL).ship_from == MAX_TOTAL

    @pytest.mark.parametrize("guarded", [(), (0,), (13,), (1, 1), (1.5,), ("1",)])
    def test_the_guarded_criteria_are_distinct_numbers_of_the_grid(
        self, make_rubric: MakeRubric, guarded: tuple[object, ...]
    ) -> None:
        with pytest.raises(ValueError, match="guarded criter"):
            make_rubric(guarded=guarded)

    def test_the_rubric_needs_a_row_for_each_of_its_numbers(
        self, make_rubric: MakeRubric, make_evidence: Callable[..., Evidence]
    ) -> None:
        facts = {name: Fact("A row.", (make_evidence(),)) for name in RUBRIC_ROWS[:2]}

        with pytest.raises(ValueError, match="the rubric needs the rows"):
            make_rubric(facts=facts)


MakeLabel = Callable[..., LabelKind]


@pytest.fixture
def make_label(make_evidence: Callable[..., Evidence]) -> MakeLabel:
    def make(**changes: object) -> LabelKind:
        fields: dict[str, object] = {
            "name": "beat",
            "unit": LabelUnit.BEAT,
            "values": ("driver", "static"),
            "fact": Fact("Beats.", (make_evidence(),)),
        }
        return LabelKind(**{**fields, **changes})  # type: ignore[arg-type]

    return make


class TestLabelKinds:
    def test_the_shipped_kinds_are_the_four_the_general_pass_gives(
        self, shipped_review: ReviewData
    ) -> None:
        assert [(kind.name, kind.unit, kind.values) for kind in shipped_review.labels] == [
            ("beat", LabelUnit.BEAT, ("driver", "static", "redundant")),
            ("line", LabelUnit.LINE, ("in", "out")),
            ("fact", LabelUnit.FACT, ("kept", "broken")),
            (
                "conflict",
                LabelUnit.PIECE,
                ("escalation", "twist", "pause", "resolution", "dropped"),
            ),
        ]

    def test_the_values_are_kept_in_the_order_given(self, make_label: MakeLabel) -> None:
        assert make_label(values=["static", "driver"]).values == ("static", "driver")

    @pytest.mark.parametrize(
        "values",
        [
            pytest.param(("driver",), id="one value"),
            pytest.param((), id="no value"),
            pytest.param(("driver", "driver"), id="a value twice"),
        ],
    )
    def test_a_kind_needs_two_or_more_distinct_values(
        self, make_label: MakeLabel, values: tuple[str, ...]
    ) -> None:
        with pytest.raises(ValueError, match="the label beat needs two or more distinct values"):
            make_label(values=values)

    @pytest.mark.parametrize("word", ["", "Driver", "in character", "out_of", 7])
    def test_a_value_is_a_lower_case_word_joined_by_dashes(
        self, make_label: MakeLabel, word: object
    ) -> None:
        with pytest.raises(ValueError, match="a value of the label beat is a lower case word"):
            make_label(values=("driver", word))

    def test_the_unit_is_one_the_gate_knows(self, make_label: MakeLabel) -> None:
        with pytest.raises(ValueError, match="the unit of the label beat must be a LabelUnit"):
            make_label(unit="scene")

    def test_a_kind_is_listed_once(self, make_review: MakeReview, make_label: MakeLabel) -> None:
        with pytest.raises(ValueError, match=r"a label kind is listed twice: \['beat', 'beat'\]"):
            make_review(labels=(make_label(), make_label(values=("a", "b"))))

    def test_each_kind_is_a_row_after_the_rubric(
        self, make_review: MakeReview, make_label: MakeLabel
    ) -> None:
        review = make_review(labels=(make_label(), make_label(name="fact", values=("a", "b"))))

        assert [row for row, _ in review.rows()][-3:] == [
            "rubric.guarded_criteria",
            "label.beat",
            "label.fact",
        ]


class TestExcerptRules:
    def test_each_listed_rule_needs_its_own_number_and_any_other_needs_none_listed(
        self, make_review: MakeReview, make_excerpts: MakeExcerpts
    ) -> None:
        review = make_review(excerpts=(make_excerpts(), make_excerpts(rule="SHT-027", least=3)))

        assert dict(review.least_excerpts) == {"SCR-039": 2, "SHT-027": 3}
        assert dict(make_review().least_excerpts) == {}

    @pytest.mark.parametrize("least", [1, 0, 2.5, "2", True])
    def test_a_row_asks_for_two_or_more(self, make_excerpts: MakeExcerpts, least: object) -> None:
        with pytest.raises(ValueError, match="excerpts SCR-039 needs must be a whole number, 2"):
            make_excerpts(least=least)

    @pytest.mark.parametrize("rule", ["scr-039", "SCR-39", "SCR-0390", " SCR-039", "SCRIPT", 39])
    def test_a_row_names_a_rule_id(self, make_excerpts: MakeExcerpts, rule: object) -> None:
        with pytest.raises(ValueError, match="an excerpt rule names a rule id such as SCR-039"):
            make_excerpts(rule=rule)

    def test_a_rule_is_given_its_excerpts_once(
        self, make_review: MakeReview, make_excerpts: MakeExcerpts
    ) -> None:
        with pytest.raises(ValueError, match=r"given its excerpts twice: \['SCR-039', 'SCR-039'\]"):
            make_review(excerpts=(make_excerpts(), make_excerpts(least=3)))

    def test_each_rule_is_a_row_after_the_label_kinds(
        self, make_review: MakeReview, make_excerpts: MakeExcerpts, shipped_review: ReviewData
    ) -> None:
        review = make_review(labels=shipped_review.labels[:1], excerpts=(make_excerpts(),))

        assert [row for row, _ in review.rows()][-2:] == ["label.beat", "excerpts.SCR-039"]
