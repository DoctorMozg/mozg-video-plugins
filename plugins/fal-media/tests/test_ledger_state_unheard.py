"""Replay keeps a question refused where nobody would see it, the yes to it, and its one use."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, SHA, event, reserved, state_of
from falkit.config import APPROVAL_TTL_SECONDS
from falkit.ledger_events import Event
from falkit.ledger_state import APPROVED_TOPIC, UNHEARD_RULE, LedgerState

REFUSED_AT = 1000.0
YES_AT = REFUSED_AT + 60


def refusal(call: str = "toolu_1", t: float = REFUSED_AT, rule: str = UNHEARD_RULE) -> Event:
    return event("denied", t, rule=rule, tool_use_id=call, endpoint=ENDPOINT, input_sha256=SHA)


def yes(call: str = "toolu_1", t: float = YES_AT) -> Event:
    return event("note", t, topic=APPROVED_TOPIC, call=call)


class TestTheRefusedQuestion:
    def test_is_kept_by_its_call_id_with_no_yes_yet(self) -> None:
        state = state_of(refusal())

        ask = state.unheard_ask("toolu_1")

        assert ask is not None
        assert (ask.endpoint, ask.input_sha256, ask.approved_at) == (ENDPOINT, SHA, None)
        assert state.approval_for(ENDPOINT, SHA, YES_AT) is None

    def test_a_refusal_by_another_rule_is_not_one(self) -> None:
        assert state_of(refusal(rule="cap_total")).unheard_ask("toolu_1") is None

    def test_is_dropped_once_no_yes_to_it_could_count_any_more(self) -> None:
        later = REFUSED_AT + 2 * APPROVAL_TTL_SECONDS + 1

        state = state_of(refusal(), refusal("toolu_2", t=later))

        assert state.unheard_ask("toolu_1") is None
        assert state.unheard_ask("toolu_2") is not None


class TestTheYes:
    def test_covers_the_input_until_its_time_runs_out(self) -> None:
        state = state_of(refusal(), yes())

        assert state.approval_for(ENDPOINT, SHA, YES_AT + APPROVAL_TTL_SECONDS) is not None
        assert state.approval_for(ENDPOINT, SHA, YES_AT + APPROVAL_TTL_SECONDS + 1) is None

    def test_is_used_by_the_reservation_that_names_it(self) -> None:
        state = state_of(refusal(), yes(), reserved("toolu_2", t=YES_AT + 1, approval="toolu_1"))

        assert state.approval_for(ENDPOINT, SHA, YES_AT + 2) is None
        assert state.anomalies == []

    @pytest.mark.parametrize("rows", [[yes()], [refusal(), yes(), yes("toolu_7")]], ids=str)
    def test_to_no_open_refusal_is_an_anomaly(self, rows: list[Event]) -> None:
        state = state_of(*rows)

        assert any("no open refused question" in text for text in state.anomalies)

    def test_named_by_a_reservation_after_it_was_used_is_an_anomaly(self) -> None:
        state = state_of(
            refusal(),
            yes(),
            reserved("toolu_2", t=YES_AT + 1, approval="toolu_1"),
            reserved("toolu_3", t=YES_AT + 2, approval="toolu_1"),
        )

        assert any("which is not open" in text for text in state.anomalies)

    def test_survives_a_checkpoint_of_the_state(self) -> None:
        kept = LedgerState.from_record(state_of(refusal(), yes()).as_record())

        approval = kept.approval_for(ENDPOINT, SHA, YES_AT)
        assert approval is not None
        assert approval.call == "toolu_1"
