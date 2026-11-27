"""The vocabulary of a call: its states, which of them are open, and which errors cost nothing."""

from __future__ import annotations

import pytest
from fal_contract_docs import as_list, as_object, contract_schema
from fal_ledger_docs import make_entry
from falkit.ledger_entry import AMBIGUOUS_ERRORS, ENTRY_STATES, IN_FLIGHT_STATES, RESULT_STATES
from falkit.ledger_events import ERROR_KINDS


class TestStates:
    def test_the_states_are_those_of_the_ledger_contract_in_its_order(self) -> None:
        schema = contract_schema("generation-ledger")
        definitions = as_object(schema["$defs"], "$defs")
        state = as_object(
            as_object(as_object(definitions["entry"], "entry")["properties"], "p")["state"], "s"
        )

        assert list(ENTRY_STATES) == as_list(state["enum"], "the state enum")

    @pytest.mark.parametrize("state", ENTRY_STATES)
    def test_a_call_is_in_flight_while_nobody_knows_how_it_ended(self, state: str) -> None:
        assert make_entry(state=state).in_flight == (state in {"reserved", "pending", "orphaned"})

    @pytest.mark.parametrize("state", ENTRY_STATES)
    def test_a_call_has_a_result_once_the_job_ran(self, state: str) -> None:
        assert make_entry(state=state).has_result == (state in {"completed", "fetched", "verified"})

    def test_no_state_is_both_in_flight_and_a_result(self) -> None:
        assert IN_FLIGHT_STATES.isdisjoint(RESULT_STATES)

    @pytest.mark.parametrize("state", ENTRY_STATES)
    def test_a_question_stays_unanswered_until_a_hook_sees_the_call_run(self, state: str) -> None:
        asked = make_entry(state=state, asked=True)

        assert asked.unanswered_ask == (state in {"reserved", "orphaned"})

    @pytest.mark.parametrize("state", ENTRY_STATES)
    def test_a_call_nobody_asked_about_has_no_question_to_answer(self, state: str) -> None:
        assert make_entry(state=state).unanswered_ask is False

    def test_a_submit_that_times_out_or_fails_for_an_unknown_reason_may_hide_a_queued_job(
        self,
    ) -> None:
        assert {"timeout", "unclassified"} == AMBIGUOUS_ERRORS
        assert set(ERROR_KINDS) >= AMBIGUOUS_ERRORS


class TestFailedFree:
    @pytest.mark.parametrize(
        "kind",
        [kind for kind in ERROR_KINDS if kind not in {"timeout", "unclassified"}],
    )
    @pytest.mark.parametrize("state", ["failed", "refused"])
    def test_a_submit_the_queue_turned_away_clearly_costs_nothing(
        self, kind: str, state: str
    ) -> None:
        assert make_entry(state=state, error_phase="call", error_kind=kind).failed_free

    @pytest.mark.parametrize("kind", ["timeout", "unclassified"])
    def test_a_submit_that_ended_in_doubt_keeps_its_price_held(self, kind: str) -> None:
        assert not make_entry(state="failed", error_phase="call", error_kind=kind).failed_free

    @pytest.mark.parametrize("kind", ERROR_KINDS)
    def test_an_error_while_fetching_the_result_is_never_free(self, kind: str) -> None:
        assert not make_entry(state="failed", error_phase="result", error_kind=kind).failed_free

    def test_a_synchronous_run_is_free_only_when_the_request_was_bad(self) -> None:
        results = {
            kind: make_entry(
                tool="run_model", state="failed", error_phase="call", error_kind=kind
            ).failed_free
            for kind in ERROR_KINDS
        }

        assert [kind for kind, free in results.items() if free] == ["validation"]

    @pytest.mark.parametrize("state", [s for s in ENTRY_STATES if s not in {"failed", "refused"}])
    def test_a_call_that_did_not_fail_is_not_a_free_failure(self, state: str) -> None:
        assert not make_entry(state=state, error_phase="call", error_kind="validation").failed_free

    def test_a_failed_call_without_a_recorded_phase_is_not_free(self) -> None:
        assert not make_entry(state="failed", error_kind="validation").failed_free
