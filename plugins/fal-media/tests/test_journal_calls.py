"""The rows of the journal joined by call: what stands as the verdict, which tags, which filters."""

from __future__ import annotations

import pytest
from fal_journal_docs import FILM, PROMPT, JournalRig
from fal_ledger_docs import ENDPOINT, OTHER_SHA, SHA
from falkit.journal_calls import CallFilter, JournalCall, join, step_problem
from falkit.journal_rows import Head
from falkit.journal_store import Journal

VERDICT = {"by": "agent", "verdict": "pass", "file_sha256": SHA}
OUTCOME = {"result": "verified"}


def calls_of(journal: Journal) -> dict[str, JournalCall]:
    return {call.call: call for call in join(journal.read().rows)}


def only_call(journal: Journal) -> JournalCall:
    [call] = join(journal.read().rows)
    return call


class TestJoin:
    def test_the_rows_of_a_call_come_together_in_the_order_they_were_written(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.sent("b")
        journal_rig.outcome("a")
        journal_rig.verdict("b")

        found = calls_of(journal)

        assert list(found) == ["a", "b"]
        assert [row.kind for row in found["a"].rows] == ["sent", "outcome"]
        assert [row.kind for row in found["b"].rows] == ["sent", "verdict"]

    def test_calls_keep_the_order_in_which_they_first_appear(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("late")
        journal_rig.sent("early")
        journal_rig.outcome("late")

        assert [call.call for call in join(journal.read().rows)] == ["late", "early"]

    def test_no_rows_make_no_calls(self) -> None:
        assert join([]) == ()

    def test_a_verdict_with_no_sent_row_is_still_a_call(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("lone", "redo")

        call = only_call(journal)

        assert (call.call, call.sent, call.prompt, call.result) == ("lone", None, None, None)
        assert call.standing() == "redo"


class TestWhatACallKnows:
    def test_the_prompt_is_the_one_that_was_sent(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        assert only_call(journal).prompt == PROMPT

    def test_an_input_with_no_prompt_has_none(self, journal: Journal) -> None:
        sent = {"tool": "submit_job", "input": {"seed": 4}, "input_sha256": SHA}
        journal.add("sent", Head("toolu_1", ENDPOINT), sent)

        assert only_call(journal).prompt is None

    def test_a_prompt_that_is_not_text_is_no_prompt(self, journal: Journal) -> None:
        sent = {"tool": "submit_job", "input": {"prompt": ["a", "b"]}, "input_sha256": SHA}
        journal.add("sent", Head("toolu_1", ENDPOINT), sent)

        assert only_call(journal).prompt is None

    def test_the_place_of_the_call_is_the_first_head_that_names_one(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome(film=FILM, plan_id="demo", step_id="clip")

        call = only_call(journal)

        assert (call.film, call.plan_id, call.step_id) == (FILM, "demo", "clip")

    def test_the_request_id_is_the_first_a_row_names(self, journal: Journal) -> None:
        failed = {"result": "failed", "error": {"kind": "x"}}
        journal.add("outcome", Head("toolu_1", ENDPOINT), failed)
        journal.add("outcome", Head("toolu_1", ENDPOINT, request_id="req-1"), OUTCOME)
        journal.add("outcome", Head("toolu_1", ENDPOINT, request_id="req-2"), OUTCOME)

        assert only_call(journal).request_id == "req-1"

    def test_the_endpoint_is_the_one_the_first_row_names(self, journal: Journal) -> None:
        journal.add("verdict", Head("toolu_1", "fal-ai/first"), VERDICT)
        journal.add("verdict", Head("toolu_1", "fal-ai/second"), VERDICT)

        assert only_call(journal).endpoint == "fal-ai/first"

    def test_a_call_that_no_outcome_names_has_no_place_and_no_result(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        call = only_call(journal)

        assert (call.film, call.plan_id, call.step_id, call.result) == (None, None, None, None)
        assert call.context == {}
        assert not call.failed

    def test_the_result_is_the_latest_outcome_and_the_context_the_latest_that_has_one(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome(result="unplayable", context={"size": "close"})
        journal_rig.outcome(result="verified")

        call = only_call(journal)

        assert call.result == "verified"
        assert call.context == {"size": "close"}
        assert not call.failed

    def test_the_context_is_the_latest_when_several_outcomes_carry_one(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.outcome(result="unplayable", context={"size": "close"})
        journal_rig.outcome(result="verified", context={"size": "wide"})

        assert only_call(journal).context == {"size": "wide"}

    @pytest.mark.parametrize("result", ["failed", "filtered", "unplayable"])
    def test_a_call_that_did_not_end_in_a_file_that_passed_failed(
        self, journal: Journal, journal_rig: JournalRig, result: str
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome(result=result, error={"kind": "x"} if result != "unplayable" else None)

        assert only_call(journal).failed


class TestTheVerdictThatStands:
    def test_a_call_nobody_judged_has_none(self, journal: Journal, journal_rig: JournalRig) -> None:
        journal_rig.sent()

        assert only_call(journal).standing() is None

    def test_a_pass_stands(self, journal: Journal, journal_rig: JournalRig) -> None:
        journal_rig.verdict(verdict="pass")

        assert only_call(journal).standing() == "pass"

    def test_the_later_verdict_on_a_file_replaces_the_earlier_of_the_same_judge(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="agent")
        journal_rig.verdict(verdict="pass", by="agent")

        assert only_call(journal).standing() == "pass"

    def test_the_user_outranks_the_agent_whichever_spoke_last(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="user")
        journal_rig.verdict(verdict="pass", by="agent")

        assert only_call(journal).standing() == "redo"

    def test_the_agent_outranks_the_judge_whichever_spoke_last(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="agent")
        journal_rig.verdict(verdict="pass", by="judge")

        assert only_call(journal).standing() == "redo"

    def test_the_user_outranks_the_judge_whichever_spoke_last(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="pass", by="user")
        journal_rig.verdict(verdict="redo", by="judge")

        assert only_call(journal).standing() == "pass"

    def test_the_judge_speaks_when_nobody_else_has(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="judge")

        call = only_call(journal)

        assert (call.standing(), call.standing("judge"), call.standing("agent")) == (
            "redo",
            "redo",
            None,
        )

    def test_a_later_verdict_of_the_user_replaces_an_earlier_of_the_user(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="user")
        journal_rig.verdict(verdict="pass", by="user")

        assert only_call(journal).standing() == "pass"

    def test_a_user_pass_replaces_an_earlier_agent_redo(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="agent")
        journal_rig.verdict(verdict="pass", by="user")

        assert only_call(journal).standing() == "pass"

    def test_one_file_to_redo_makes_the_call_a_redo(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="pass", sha=SHA)
        journal_rig.verdict(verdict="redo", sha=OTHER_SHA)

        assert only_call(journal).standing() == "redo"

    def test_a_judge_can_be_asked_alone(self, journal: Journal, journal_rig: JournalRig) -> None:
        journal_rig.verdict(verdict="pass", by="agent")
        journal_rig.verdict(verdict="redo", by="user")

        call = only_call(journal)

        assert (call.standing("agent"), call.standing("user")) == ("pass", "redo")
        assert call.standing() == "redo"

    def test_a_judge_who_did_not_look_leaves_it_unjudged(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(by="agent")

        call = only_call(journal)

        assert call.standing("user") is None
        assert call.judged_by("agent")
        assert not call.judged_by("user")


class TestTheTagsOfACall:
    def test_each_tag_counts_once_in_the_order_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", tags=["framing", "lips"])
        journal_rig.verdict(verdict="redo", tags=["lips", "cut"], sha=OTHER_SHA)

        assert only_call(journal).tags() == ("framing", "lips", "cut")

    def test_a_call_the_filter_refused_carries_the_filter_tag_without_a_verdict(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome(result="filtered", error={"kind": "content_policy_violation"})

        assert only_call(journal).tags() == ("filter",)

    def test_the_filter_tag_is_not_doubled_when_a_judge_named_it_too(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.outcome(result="filtered", error={"kind": "content_policy_violation"})
        journal_rig.verdict(verdict="redo", tags=["filter"])

        assert only_call(journal).tags() == ("filter",)

    def test_a_judge_can_be_asked_for_its_tags_alone(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(verdict="redo", by="agent", tags=["cut"])
        journal_rig.verdict(verdict="redo", by="user", tags=["lips"])

        call = only_call(journal)

        assert (call.tags("agent"), call.tags("user")) == (("cut",), ("lips",))

    def test_a_call_with_no_verdict_has_no_tags(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        assert only_call(journal).tags() == ()


@pytest.fixture
def filled(journal_rig: JournalRig) -> None:
    """Three calls: a judged redo on one film, a passed one on another, and one nobody judged."""
    journal_rig.sent("redone", endpoint="fal-ai/a")
    journal_rig.outcome("redone", endpoint="fal-ai/a", film="/films/harbour")
    journal_rig.verdict("redone", "redo", by="user", tags=["lips"], endpoint="fal-ai/a")
    journal_rig.sent("passed", endpoint="fal-ai/b")
    journal_rig.outcome("passed", endpoint="fal-ai/b", film="/films/orchard")
    journal_rig.verdict("passed", "pass", by="agent", endpoint="fal-ai/b")
    journal_rig.sent("silent", endpoint="fal-ai/a")


def kept(journal: Journal, **conditions: object) -> list[str]:
    wanted = CallFilter(**conditions)  # type: ignore[arg-type]
    return [call.call for call in wanted.apply(join(journal.read().rows))]


@pytest.mark.usefixtures("filled")
class TestTheFilter:
    def test_no_condition_keeps_every_call(self, journal: Journal) -> None:
        assert kept(journal) == ["redone", "passed", "silent"]

    def test_an_endpoint_must_match_whole(self, journal: Journal) -> None:
        assert kept(journal, endpoint="fal-ai/a") == ["redone", "silent"]
        assert kept(journal, endpoint="fal-ai") == []

    def test_a_film_matches_by_its_name_or_by_its_whole_path(self, journal: Journal) -> None:
        assert kept(journal, film="harbour") == ["redone"]
        assert kept(journal, film="/films/harbour") == ["redone"]
        assert kept(journal, film="/other/harbour") == []

    def test_a_part_of_a_film_name_is_not_a_film(self, journal: Journal) -> None:
        assert kept(journal, film="harb") == []
        assert kept(journal, film="films") == []

    def test_a_film_cannot_match_a_call_with_no_film(self, journal: Journal) -> None:
        assert "silent" not in kept(journal, film="harbour")

    def test_a_series_keeps_the_films_inside_its_folder(self, journal: Journal) -> None:
        assert kept(journal, series="/films") == ["redone", "passed"]
        assert kept(journal, series="/films/harbour") == ["redone"]

    def test_a_series_is_a_whole_folder_never_a_part_of_a_name(self, journal: Journal) -> None:
        assert kept(journal, series="/films/harb") == []
        assert kept(journal, series="/fil") == []

    @pytest.mark.parametrize(
        ("verdict", "expected"),
        [("pass", ["passed"]), ("redo", ["redone"]), ("unjudged", ["silent"])],
    )
    def test_a_verdict_means_the_one_that_stands(
        self, journal: Journal, verdict: str, expected: list[str]
    ) -> None:
        assert kept(journal, verdict=verdict) == expected

    def test_a_tag_keeps_the_calls_that_were_named_with_it(self, journal: Journal) -> None:
        assert kept(journal, tags=("lips",)) == ["redone"]

    def test_every_tag_asked_must_be_there(self, journal: Journal) -> None:
        assert kept(journal, tags=("lips", "cut")) == []

    def test_by_keeps_the_calls_that_judge_looked_at(self, journal: Journal) -> None:
        assert kept(journal, by="user") == ["redone"]
        assert kept(journal, by="agent") == ["passed"]

    def test_by_narrows_the_verdict_to_what_that_judge_said(self, journal: Journal) -> None:
        assert kept(journal, by="agent", verdict="pass") == ["passed"]
        assert kept(journal, by="user", verdict="pass") == []

    def test_by_narrows_the_tags_to_what_that_judge_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("both", "redo", by="agent", tags=["cut"])
        journal_rig.verdict("both", "redo", by="user", tags=["lips"], sha=OTHER_SHA)

        assert kept(journal, by="agent", tags=("cut",)) == ["both"]
        assert "both" not in kept(journal, by="agent", tags=("lips",))
        assert "both" in kept(journal, tags=("lips",))

    def test_by_narrows_the_verdict_even_where_the_other_judge_overruled(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("both", "pass", by="agent")
        journal_rig.verdict("both", "redo", by="user")

        assert "both" in kept(journal, by="agent", verdict="pass")
        assert "both" not in kept(journal, verdict="pass")

    def test_conditions_all_have_to_hold(self, journal: Journal) -> None:
        assert kept(journal, endpoint="fal-ai/a", verdict="redo", film="harbour") == ["redone"]
        assert kept(journal, endpoint="fal-ai/b", verdict="redo") == []

    @pytest.mark.parametrize(
        ("conditions", "message"),
        [
            ({"verdict": "maybe"}, "verdict must be one of pass, redo, unjudged"),
            ({"by": "nobody"}, "by must be one of agent, user, judge"),
            ({"step": "s 03"}, "step is no request id: it must start with a letter or digit"),
            ({"step": ""}, "step is no request id: it must start with a letter or digit"),
            ({"step": 3}, "step is no request id: it must be a text, got 3"),
        ],
    )
    def test_a_condition_that_cannot_hold_is_refused(
        self, conditions: dict[str, str], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            CallFilter(**conditions)  # type: ignore[arg-type]


@pytest.fixture
def requests_of_two_films(journal_rig: JournalRig) -> None:
    """The request `shot` in two films, another request of the first, and a call of no plan."""
    journal_rig.outcome("harbour-shot", film="/films/harbour", plan_id="demo", step_id="shot")
    journal_rig.outcome("orchard-shot", film="/films/orchard", plan_id="demo", step_id="shot")
    journal_rig.outcome("harbour-plate", film="/films/harbour", plan_id="demo", step_id="plate")
    journal_rig.sent("unplanned")


@pytest.mark.usefixtures("requests_of_two_films")
class TestTheStepFilter:
    def test_a_step_keeps_every_call_made_for_a_request_of_that_id(self, journal: Journal) -> None:
        assert kept(journal, step="shot") == ["harbour-shot", "orchard-shot"]

    def test_a_step_and_a_film_name_one_request(self, journal: Journal) -> None:
        assert kept(journal, step="shot", film="harbour") == ["harbour-shot"]

    @pytest.mark.parametrize("step", ["sho", "Shot", "shot-fix1"])
    def test_a_step_must_match_whole(self, journal: Journal, step: str) -> None:
        assert kept(journal, step=step) == []

    def test_the_rows_of_a_call_before_its_outcome_count_as_its_own(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("late")
        journal_rig.outcome("late", film="/films/harbour", step_id="plate")
        journal_rig.verdict("late", by="user")

        wanted = CallFilter(step="plate", film="harbour")
        found = {call.call: call for call in wanted.apply(join(journal.read().rows))}

        assert [row.kind for row in found["late"].rows] == ["sent", "outcome", "verdict"]


class TestAStepId:
    @pytest.mark.parametrize("step", ["shot", "s03", "harbour-plate_fix.1", "a" * 128])
    def test_an_id_of_the_plan_contract_names_a_request(self, step: str) -> None:
        assert step_problem(step) is None

    @pytest.mark.parametrize(
        ("step", "problem"),
        [
            ("-shot", "must start with a letter or digit"),
            ("s 03", "must start with a letter or digit"),
            ("a" * 129, "must be at most 128 characters"),
            (None, "must be a text, got None"),
        ],
    )
    def test_anything_else_does_not(self, step: object, problem: str) -> None:
        assert problem in str(step_problem(step))
