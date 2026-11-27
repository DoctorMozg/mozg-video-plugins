"""The gate between a judge's answer and the package."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.decisions import Decision, DecisionBook, DecisionKey
from dramakit.findings import Waiver, WaiverBy
from dramakit.review_answer import Answer
from dramakit.review_data import ExcerptRule, ReviewData
from dramakit.review_gate import GateBasis, GateResult, run_gate
from dramakit.review_report import LINE_LIMIT
from dramakit.review_rubric import RUBRIC_PROBLEM
from dramakit.review_rules import named_rules
from dramakit.rules import RuleRegistry
from fixtures_review import MakeExcerpts, MakeReview, MakeRubric
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_excerpts as make_excerpts  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from fixtures_review import shipped_review as shipped_review  # the fixture
from review_docs import (
    BEAT,
    BEAT_AT,
    BEAT_QUOTE,
    FIX,
    IDS,
    RULES,
    answer_of,
    as_written,
    checked,
    good,
    note,
)
from review_docs import review_registry as review_registry  # the fixture

Gate = Callable[..., GateResult]

WAIVER = Waiver("the long opening is the point of the piece", "2026-10-25")
OTHER_QUOTE = f'{BEAT} is "an empty misty harbour wakes before the town"; nobody acts in it'


@pytest.fixture
def gate(
    review_registry: RuleRegistry,
    make_artifact: MakeArtifact,
    make_review: MakeReview,
    make_rubric: MakeRubric,
    shipped_review: ReviewData,
) -> Gate:
    """Holds an answer against the three judged rules, the harbour example, the cut-offs of the
    research grid and the shipped label kinds; `decisions` are those on record, `excerpts` the
    rules whose findings need more than one excerpt.
    """

    def run(
        answer: Answer,
        decisions: list[Decision] | None = None,
        excerpts: tuple[ExcerptRule, ...] = (),
    ) -> GateResult:
        basis = GateBasis(
            rules=named_rules(review_registry, IDS),
            artifact=make_artifact(),
            decisions=DecisionBook(decisions or []),
            review=make_review(
                rubric=make_rubric(guarded=(1, 4, 7, 11)),
                labels=shipped_review.labels,
                excerpts=excerpts,
            ),
        )
        return run_gate(basis, answer)

    return run


def lines_of(result: GateResult) -> list[str]:
    return result.text().splitlines()


def decision_on(quote: str, waiver: Waiver | None = WAIVER, *, dismissed: bool = False) -> Decision:
    key = DecisionKey.of("SCR-029", BEAT, quote, as_written)
    assert key is not None
    return Decision(key, waiver, dismissed)


class TestWhatIsKept:
    def test_a_confirmed_finding_gets_its_fields_from_the_registry(self, gate: Gate) -> None:
        result = gate(answer_of([good()]))

        assert result.passed
        assert f"kept SCR-029 {BEAT}" in lines_of(result)
        assert result.accepted == (
            {
                "rule": "SCR-029",
                "tier": "craft_default",
                "severity": "warning",
                "message": "The first beat spends its opening on the place alone.",
                "quote": BEAT_QUOTE,
                "status": "unverified",
                "skill": "drama-story",
                "path": BEAT,
                "fix_kind": "creative",
                "suggested_fix": FIX,
                "refs": ["b1", "s01"],
            },
        )

    @pytest.mark.parametrize(
        ("rule", "asked", "kept"),
        [
            ("SCR-029", "error", "warning"),
            ("SCR-033", "warning", "info"),
            ("SCR-009", "error", "error"),
            ("SCR-029", "info", "info"),
        ],
    )
    def test_severity_never_passes_the_ceiling_of_the_tier(
        self, gate: Gate, rule: str, asked: str, kept: str
    ) -> None:
        result = gate(answer_of([good(rule=rule, severity=asked)]))

        assert result.accepted[0]["severity"] == kept

    def test_an_answer_with_nothing_to_report_is_clean(self, gate: Gate) -> None:
        result = gate(answer_of())

        assert result.passed
        assert lines_of(result) == [
            "verdict: none given; unjudged: none",
            "gate: 0 kept, 0 withdrawn, 0 unjudged",
        ]

    def test_the_findings_of_different_rules_at_one_place_are_all_kept(self, gate: Gate) -> None:
        result = gate(answer_of([good(), good(rule="SCR-033"), good(rule="SCR-009")]))

        assert [entry["rule"] for entry in result.accepted] == ["SCR-029", "SCR-033", "SCR-009"]

    def test_the_findings_of_one_rule_at_different_places_are_all_kept(self, gate: Gate) -> None:
        other = good(path="script.beats", quote=BEAT_QUOTE)

        assert len(gate(answer_of([good(), other])).accepted) == 2


class TestWhatIsWithdrawn:
    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            (
                {"rule": "weak_pacing"},
                f"weak_pacing {BEAT}: weak_pacing is not a rule of this pass",
            ),
            (
                {"rule": "TIM-009"},
                f"TIM-009 {BEAT}: TIM-009 is not a rule of this pass",
            ),
            ({"severity": "critical"}, "severity 'critical' is not info, warning or error"),
            ({"quote": good()["message"]}, "the quote repeats the message"),
            ({"quote": f"{BEAT} shows only the place"}, "holds no double-quoted excerpt"),
            ({"quote": f'{BEAT} is "a trawler leaves the quay at noon"'}, "not in the artifact"),
            ({"path": "shots[9].action"}, "names no place of the artifact"),
            ({"path": "shots[1].action"}, "no quoted text lies under shots[1].action"),
            ({"message": ""}, "needs rule, severity, message, quote, path as non-empty text"),
            ({"quote": ["a list"]}, "needs rule, severity, message, quote, path as non-empty text"),
        ],
    )
    def test_each_planted_defect_is_withdrawn_with_its_reason(
        self, gate: Gate, change: dict[str, Any], reason: str
    ) -> None:
        result = gate(answer_of([good(**change)]))

        assert not result.passed
        assert any(line.startswith("withdrawn ") and reason in line for line in lines_of(result))
        assert result.accepted == ()
        assert "gate: 0 kept, 1 withdrawn, 0 unjudged" in lines_of(result)

    def test_a_rule_given_two_excerpts_keeps_only_a_finding_that_quotes_two_lines(
        self, gate: Gate, make_excerpts: MakeExcerpts
    ) -> None:
        two = (make_excerpts(rule="SCR-029"),)
        lines = (
            f'{BEAT} is "an empty misty harbour becomes a working morning", '
            'and line 8 reads "coils a wet rope on the pier"'
        )

        one = gate(answer_of([good()]), excerpts=two)
        both = gate(answer_of([good(quote=lines)]), excerpts=two)

        assert lines_of(one)[0] == (
            f"withdrawn SCR-029 {BEAT}: SCR-029 needs 2 quoted excerpts, none part of another, "
            "one for each line it sets against the other; the quote holds 1"
        )
        assert lines_of(both)[0] == f"kept SCR-029 {BEAT}"

    def test_the_line_of_a_withdrawn_finding_names_its_rule_and_place(self, gate: Gate) -> None:
        result = gate(answer_of([good(severity="critical")]))

        assert lines_of(result)[0] == (
            f"withdrawn SCR-029 {BEAT}: severity 'critical' is not info, warning or error"
        )

    @pytest.mark.parametrize("item", ["a string", 3, None, ["SCR-029"]])
    def test_a_finding_that_is_not_an_object_is_withdrawn(self, gate: Gate, item: object) -> None:
        result = gate(answer_of([item]))

        assert "withdrawn: a finding that is not a JSON object" in lines_of(result)
        assert not result.passed

    def test_the_second_finding_of_a_rule_at_a_place_is_a_duplicate(self, gate: Gate) -> None:
        result = gate(answer_of([good(), good(message="Another wording of the same defect.")]))

        assert "gate: 1 kept, 1 withdrawn, 0 unjudged" in lines_of(result)
        assert (
            f"withdrawn SCR-029 {BEAT}: second finding of the same rule at the same place"
            in lines_of(result)
        )

    def test_one_bad_finding_does_not_hide_a_good_one(self, gate: Gate) -> None:
        result = gate(answer_of([good(rule="weak_pacing"), good()]))

        assert "gate: 1 kept, 1 withdrawn, 0 unjudged" in lines_of(result)
        assert len(result.accepted) == 1

    def test_the_lines_come_in_the_order_the_findings_were_given(self, gate: Gate) -> None:
        result = gate(answer_of([good(severity="x"), good(rule="SCR-033"), "text"]))

        assert [line.split(" ")[0] for line in lines_of(result)[:3]] == [
            "withdrawn",
            "kept",
            "withdrawn:",
        ]


class TestTheRulesOfThePass:
    def test_a_rule_without_a_checked_entry_is_unjudged(self, gate: Gate) -> None:
        result = gate(answer_of(entries=[checked("SCR-009"), checked("SCR-029")]))

        assert "verdict: none given; unjudged: SCR-033" in lines_of(result)
        assert not result.passed

    def test_a_bad_result_word_leaves_the_rule_unjudged(self, gate: Gate) -> None:
        entries = [checked("SCR-009", "maybe"), checked("SCR-029"), checked("SCR-033")]

        result = gate(answer_of(entries=entries))

        assert (
            "problem: checked entry of SCR-009 needs a result and a line of evidence"
            in lines_of(result)
        )
        assert result.unjudged == ("SCR-009",)

    @pytest.mark.parametrize("evidence", ["  ", None, 3, ""])
    def test_evidence_is_required_and_has_to_be_text(self, gate: Gate, evidence: object) -> None:
        silent = {"rule": "SCR-009", "result": "holds", "evidence": evidence}

        result = gate(answer_of(entries=[silent, checked("SCR-029"), checked("SCR-033")]))

        assert result.unjudged == ("SCR-009",)

    def test_an_entry_with_no_evidence_member_leaves_the_rule_unjudged(self, gate: Gate) -> None:
        bare = {"rule": "SCR-009", "result": "holds"}

        assert gate(answer_of(entries=[bare, checked("SCR-029"), checked("SCR-033")])).unjudged == (
            "SCR-009",
        )

    def test_foreign_and_repeated_entries_are_problems(self, gate: Gate) -> None:
        entries = [*(checked(rule) for rule in RULES), checked("TIM-009"), checked("SCR-009")]

        result = gate(answer_of(entries=entries))

        assert [line for line in lines_of(result) if line.startswith("problem:")] == [
            "problem: checked lists TIM-009, which is not a rule of this pass or comes twice",
            "problem: checked lists SCR-009, which is not a rule of this pass or comes twice",
        ]
        assert not result.passed

    @pytest.mark.parametrize("entry", ["SCR-009", None, 5, {"result": "holds"}, {"rule": 4}])
    def test_an_entry_that_names_no_rule_is_a_problem(self, gate: Gate, entry: object) -> None:
        result = gate(answer_of(entries=[*(checked(rule) for rule in RULES), entry]))

        assert result.passed is False
        assert result.unjudged == ()

    def test_a_finding_claimed_and_withdrawn_is_noted(self, gate: Gate) -> None:
        entries = [checked("SCR-009"), checked("SCR-029", "finding"), checked("SCR-033")]

        result = gate(answer_of([good(quote=good()["message"])], entries))

        assert "note: SCR-029 answered finding and no finding of it survived" in lines_of(result)

    def test_a_finding_claimed_and_kept_is_not_noted(self, gate: Gate) -> None:
        entries = [checked("SCR-009"), checked("SCR-029", "finding"), checked("SCR-033")]

        assert "note:" not in gate(answer_of([good()], entries)).text()

    def test_a_claim_with_no_rule_does_not_break_the_gate(self, gate: Gate) -> None:
        result = gate(answer_of(entries=[{"result": "finding"}, *(checked(r) for r in RULES)]))

        assert "note:" not in result.text()


class TestTheVerdict:
    @pytest.mark.parametrize("verdict", ["ship", "revise", "redo"])
    def test_one_of_the_three_words_is_echoed(self, gate: Gate, verdict: str) -> None:
        result = gate(answer_of(verdict=verdict))

        assert result.passed
        assert f"verdict: {verdict}; unjudged: none" in lines_of(result)

    @pytest.mark.parametrize("verdict", ["Maybe", "", 4, ["ship"], {"a": 1}])
    def test_anything_else_is_a_problem(self, gate: Gate, verdict: object) -> None:
        result = gate(answer_of(verdict=verdict))

        assert not result.passed
        assert any(
            line.startswith("problem: verdict") and "is not one of ship, revise, redo" in line
            for line in lines_of(result)
        )


class TestPlainDefects:
    def test_a_confirmed_defect_without_a_rule_is_printed_and_never_kept(self, gate: Gate) -> None:
        result = gate(answer_of(no_rule=[note()]))

        assert f"no rule {BEAT}: The place is named twice." in lines_of(result)
        assert result.passed
        assert result.accepted == ()

    @pytest.mark.parametrize(
        ("item", "reason"),
        [
            (note(quote=f'{BEAT} is "a gull lands"; invented'), "not in the artifact"),
            ({"message": "No place given.", "quote": BEAT_QUOTE}, "needs message, quote, path"),
            (note(quote="the place is named twice"), "holds no double-quoted excerpt"),
            (note(path="shots[9].action"), "names no place of the artifact"),
            ("the place is named twice", "not a JSON object"),
        ],
    )
    def test_a_note_that_cannot_be_confirmed_is_withdrawn(
        self, gate: Gate, item: object, reason: str
    ) -> None:
        result = gate(answer_of(no_rule=[item]))

        assert any(
            line.startswith("withdrawn no rule") and reason in line for line in lines_of(result)
        )
        assert "gate: 0 kept, 1 withdrawn, 0 unjudged" in lines_of(result)
        assert not result.passed

    def test_no_rule_that_is_not_a_list_is_a_problem(self, gate: Gate) -> None:
        result = gate(answer_of(no_rule=note()))

        assert "problem: no_rule must be a list" in lines_of(result)
        assert not result.passed

    def test_an_answer_without_no_rule_says_nothing_of_it(self, gate: Gate) -> None:
        assert "no rule" not in gate(answer_of([good()])).text()

    def test_withdrawn_notes_count_beside_withdrawn_findings(self, gate: Gate) -> None:
        result = gate(answer_of([good(severity="x")], no_rule=[note(message=""), note()]))

        assert "gate: 0 kept, 2 withdrawn, 0 unjudged" in lines_of(result)


class TestTheRubricLine:
    @staticmethod
    def rubric(scores: list[int]) -> list[dict[str, object]]:
        return [
            {"criterion": number, "score": score, "evidence": f"read field {number}"}
            for number, score in enumerate(scores, 1)
        ]

    def test_total_zero_criteria_and_band_are_reported(self, gate: Gate) -> None:
        scores = [2, 2, 1, 0, 2, 2, 2, 1, 2, 2, 0, 2]

        result = gate(answer_of(rubric=self.rubric(scores)))

        assert result.passed
        assert result.rubric == "rubric: 18 of 24; zero on 4, 11; band revise (total below 20)"

    def test_the_line_stands_after_the_findings_and_before_the_problems(self, gate: Gate) -> None:
        result = gate(answer_of([good()], rubric=self.rubric([2] * 12), no_rule="x"))

        assert [line.split(":")[0] for line in lines_of(result)] == [
            f"kept SCR-029 {BEAT}",
            "rubric",
            "problem",
            "verdict",
            "gate",
        ]

    @pytest.mark.parametrize("rubric", [None, "twelve", [], [{"criterion": 1}]])
    def test_a_rubric_that_is_not_one_scored_entry_per_criterion_is_a_problem(
        self, gate: Gate, rubric: object
    ) -> None:
        result = gate(answer_of(rubric=rubric))

        assert f"problem: {RUBRIC_PROBLEM}" in lines_of(result)
        assert result.rubric is None
        assert not result.passed

    def test_an_answer_without_a_rubric_reports_none(self, gate: Gate) -> None:
        assert gate(answer_of()).rubric is None


DRIVER = {"kind": "beat", "value": "driver", "path": BEAT, "quote": BEAT_QUOTE}


class TestTheLabels:
    def test_the_count_stands_after_the_rubric_and_before_the_problems(self, gate: Gate) -> None:
        result = gate(
            answer_of(rubric=TestTheRubricLine.rubric([2] * 12), labels=[DRIVER], no_rule="x")
        )

        assert [line.split(":")[0] for line in lines_of(result)] == [
            "rubric",
            "labels",
            "problem",
            "verdict",
            "gate",
        ]
        assert result.labels[-1].startswith("labels: beat driver 1, static 0, redundant 0; line")

    def test_a_label_left_out_is_named_and_neither_withdraws_nor_fails(self, gate: Gate) -> None:
        result = gate(
            answer_of(labels=[DRIVER, {**DRIVER, "quote": 'it says "a harbour on fire"'}])
        )

        assert result.labels[0] == (
            f"label left out beat {BEAT}: quoted text is not in the artifact: 'a harbour on fire'"
        )
        assert (result.passed, result.withdrawn) == (True, 0)

    def test_labels_that_are_no_list_are_named_and_do_not_fail(self, gate: Gate) -> None:
        result = gate(answer_of(labels="driver"))

        assert result.labels[0] == "label left out: labels must be a list"
        assert result.passed

    def test_an_answer_without_labels_prints_no_label_line(self, gate: Gate) -> None:
        result = gate(answer_of(verdict="ship"))

        assert (result.labels, [line for line in lines_of(result) if "label" in line]) == ((), [])


def error_decision(waiver: Waiver | None = WAIVER, *, dismissed: bool = False) -> Decision:
    """A decision on record for SCR-009 at the first beat, a rule that may find an error."""
    key = DecisionKey.of("SCR-009", BEAT, BEAT_QUOTE, as_written)
    assert key is not None
    return Decision(key, waiver, dismissed)


ERROR = good(rule="SCR-009", severity="error")
NOT_THE_USERS = (
    f"note: the waiver of 2026-10-25 for SCR-009 at {BEAT} is not the user's, and only the user "
    "waives an error, so the finding stands"
)


class TestOnlyTheUserWaivesAnError:
    def test_an_agent_waiver_does_not_carry_onto_an_error_and_the_finding_stands(
        self, gate: Gate
    ) -> None:
        result = gate(answer_of([ERROR]), [error_decision()])

        assert "waiver" not in result.accepted[0]
        assert lines_of(result)[:2] == [f"kept SCR-009 {BEAT}", NOT_THE_USERS]

    def test_a_waiver_of_the_user_carries_onto_an_error(self, gate: Gate) -> None:
        theirs = Waiver(WAIVER.reason, WAIVER.on, WaiverBy.USER)

        result = gate(answer_of([ERROR]), [error_decision(theirs)])

        assert result.accepted[0]["waiver"] == {
            "reason": WAIVER.reason,
            "on": WAIVER.on,
            "by": "user",
        }
        assert lines_of(result)[0] == f"kept SCR-009 {BEAT} (earlier decision carried)"

    def test_a_dismissal_beside_an_agent_waiver_still_carries_without_the_waiver(
        self, gate: Gate
    ) -> None:
        result = gate(answer_of([ERROR]), [error_decision(dismissed=True)])

        assert (result.accepted[0]["status"], "waiver" in result.accepted[0]) == (
            "contradicted",
            False,
        )
        assert lines_of(result)[:2] == [
            f"kept SCR-009 {BEAT} (earlier decision carried)",
            NOT_THE_USERS,
        ]

    def test_an_agent_waiver_still_carries_onto_a_warning(self, gate: Gate) -> None:
        result = gate(answer_of([good(rule="SCR-009")]), [error_decision()])

        assert result.accepted[0]["waiver"] == {"reason": WAIVER.reason, "on": WAIVER.on}


class TestDecisionsStayDecided:
    def test_a_waiver_given_for_the_same_quoted_text_carries_over(self, gate: Gate) -> None:
        result = gate(answer_of([good()]), [decision_on(BEAT_QUOTE)])

        assert f"kept SCR-029 {BEAT} (earlier decision carried)" in lines_of(result)
        assert result.accepted[0]["waiver"] == {"reason": WAIVER.reason, "on": WAIVER.on}
        assert result.accepted[0]["status"] == "unverified"

    def test_a_dismissal_carries_over_as_a_finding_shown_false(self, gate: Gate) -> None:
        result = gate(answer_of([good()]), [decision_on(BEAT_QUOTE, None, dismissed=True)])

        assert result.accepted[0]["status"] == "contradicted"
        assert "waiver" not in result.accepted[0]
        assert "(earlier decision carried)" in lines_of(result)[0]

    def test_the_words_around_the_quoted_text_may_change(self, gate: Gate) -> None:
        reworded = f'{BEAT} reads "An Empty  misty harbour becomes a working morning", flat'

        result = gate(answer_of([good(quote=reworded)]), [decision_on(BEAT_QUOTE)])

        assert "waiver" in result.accepted[0]

    def test_a_decision_given_for_other_text_at_the_place_is_reopened_and_says_so(
        self, gate: Gate
    ) -> None:
        result = gate(answer_of([good()]), [decision_on(OTHER_QUOTE)])

        assert "waiver" not in result.accepted[0]
        assert lines_of(result)[:2] == [
            f"kept SCR-029 {BEAT}",
            f"note: the waiver of 2026-10-25 for SCR-029 at {BEAT} was given for other quoted "
            "text, so the finding is open again",
        ]

    def test_a_decision_for_another_rule_or_place_is_left_alone(self, gate: Gate) -> None:
        elsewhere = decision_on(BEAT_QUOTE)
        other_rule = Decision(
            DecisionKey("SCR-033", BEAT, elsewhere.key.digest), WAIVER, dismissed=False
        )
        other_place = Decision(
            DecisionKey("SCR-029", "script.beats", elsewhere.key.digest), WAIVER, dismissed=False
        )

        result = gate(answer_of([good()]), [other_rule, other_place])

        assert "waiver" not in result.accepted[0]
        assert lines_of(result)[0] == f"kept SCR-029 {BEAT}"

    def test_a_finding_that_was_withdrawn_carries_nothing(self, gate: Gate) -> None:
        result = gate(answer_of([good(severity="x")]), [decision_on(BEAT_QUOTE)])

        assert result.accepted == ()


class TestAPlaceNamedByPositionOrById:
    """The judge reads `view.json` and counts; the tail names the item by its id."""

    def test_a_waiver_given_at_the_id_carries_over_to_a_finding_named_by_position(
        self, gate: Gate
    ) -> None:
        result = gate(answer_of([good(path=BEAT_AT)]), [decision_on(BEAT_QUOTE)])

        assert f"kept SCR-029 {BEAT_AT} (earlier decision carried)" in lines_of(result)
        assert result.accepted[0]["waiver"] == {"reason": WAIVER.reason, "on": WAIVER.on}

    def test_a_dismissal_given_at_the_id_carries_over_the_same_way(self, gate: Gate) -> None:
        result = gate(
            answer_of([good(path=BEAT_AT)]), [decision_on(BEAT_QUOTE, None, dismissed=True)]
        )

        assert result.accepted[0]["status"] == "contradicted"

    def test_the_accepted_finding_keeps_the_path_as_the_judge_wrote_it(self, gate: Gate) -> None:
        result = gate(answer_of([good(path=BEAT_AT)]))

        assert result.accepted[0]["path"] == BEAT_AT

    def test_a_lapsed_decision_names_the_place_by_id(self, gate: Gate) -> None:
        result = gate(answer_of([good(path=BEAT_AT)]), [decision_on(OTHER_QUOTE)])

        assert lines_of(result)[:2] == [
            f"kept SCR-029 {BEAT_AT}",
            f"note: the waiver of 2026-10-25 for SCR-029 at {BEAT} was given for other quoted "
            "text, so the finding is open again",
        ]

    def test_a_position_and_an_id_of_one_item_are_one_place(self, gate: Gate) -> None:
        result = gate(answer_of([good(path=BEAT_AT), good(path=BEAT)]))

        assert len(result.accepted) == 1
        assert (
            f"withdrawn SCR-029 {BEAT}: second finding of the same rule at the same place"
            in lines_of(result)
        )

    def test_the_same_rule_at_two_items_is_two_places(self, gate: Gate) -> None:
        quote = 'beat b2 reads "the fisherman leaves the harbour for open water" and ends'
        second = good(path="script.beats[b2].state_change", quote=quote)

        assert len(gate(answer_of([good(path=BEAT_AT), second])).accepted) == 2


class TestTheText:
    def test_judge_text_is_flattened_to_safe_lines(self, gate: Gate) -> None:
        result = gate(answer_of([good(rule="SCR-029\nforged: kept\x1b[31m", severity="x")]))

        text = result.text()

        assert "\x1b" not in text
        assert all(line.count("\n") == 0 for line in text.splitlines())
        assert not any(line.startswith("forged") for line in text.splitlines())

    def test_a_line_is_cut_where_a_long_path_or_quote_would_flood_the_terminal(
        self, gate: Gate
    ) -> None:
        result = gate(answer_of([good(path="p" * 5000)], no_rule=[note(message="m" * 5000)]))

        assert max(len(line) for line in lines_of(result)) == LINE_LIMIT
        assert all(line.endswith("...") for line in lines_of(result) if len(line) == LINE_LIMIT)
