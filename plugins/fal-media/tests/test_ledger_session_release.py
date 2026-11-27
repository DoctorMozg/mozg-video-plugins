"""A hold freed when its session ended counts as nothing until fal or a person says more."""

from __future__ import annotations

import pytest
from fal_ledger_docs import entry_of, event, reserved, state_of
from falkit.ledger_events import Event
from falkit.ledger_money import charge_of, known_charge

FREED_AT = 200.0
FACT_AT = 210.0


def asked(tool_use_id: str = "toolu_1", **fields: object) -> Event:
    return reserved(tool_use_id, 100.0, asked=True, session="sess-1", **fields)


def freed_at_session_end(tool_use_id: str = "toolu_1") -> Event:
    return event(
        "released",
        FREED_AT,
        tool_use_id=tool_use_id,
        reason="released at session end (other): the question got no answer",
        at_session_end=True,
    )


def freed_by_hand(tool_use_id: str = "toolu_1") -> Event:
    return event("released", FREED_AT, tool_use_id=tool_use_id, reason="not on the dashboard")


class TestTheFreedHold:
    def test_it_counts_as_nothing_and_is_marked_as_not_looked_up(self) -> None:
        entry = entry_of(state_of(asked(), freed_at_session_end()))

        assert (entry.state, entry.settled_usd, entry.released_unchecked) == ("released", 0.0, True)
        assert (known_charge(entry), charge_of(entry)) == (0.0, 0.0)

    def test_it_keeps_the_reservation_the_reason_and_the_moment_it_was_freed(self) -> None:
        entry = entry_of(state_of(asked(usd_reserved=2.1), freed_at_session_end()))

        assert entry.usd_reserved == 2.1
        assert entry.reason == "released at session end (other): the question got no answer"
        assert entry.ended_at == FREED_AT

    def test_a_release_by_hand_is_a_decision_not_a_guess(self) -> None:
        entry = entry_of(state_of(asked(), freed_by_hand()))

        assert (entry.state, entry.released_unchecked) == ("released", False)

    def test_a_hand_release_over_it_makes_it_a_decision(self) -> None:
        entry = entry_of(state_of(asked(), freed_at_session_end(), freed_by_hand()))

        assert (entry.reason, entry.released_unchecked) == ("not on the dashboard", False)

    def test_a_call_that_never_was_freed_is_not_marked(self) -> None:
        assert entry_of(state_of(asked())).released_unchecked is False


class TestAFigureFromAPerson:
    def test_it_ends_the_guess_and_the_call_stays_released(self) -> None:
        state = state_of(asked(), freed_at_session_end(), event("settled", 300.0, usd=1.2))

        entry = entry_of(state)
        assert (entry.state, entry.settled_usd, entry.released_unchecked) == (
            "released",
            1.2,
            False,
        )
        assert charge_of(entry) == 1.2

    def test_a_zero_from_a_person_takes_it_off_the_list_as_well(self) -> None:
        entry = entry_of(state_of(asked(), freed_at_session_end(), event("settled", 300.0, usd=0)))

        assert (entry.settled_usd, entry.released_unchecked) == (0.0, False)

    def test_it_wins_over_a_result_that_arrives_later(self) -> None:
        state = state_of(
            asked(),
            freed_at_session_end(),
            event("settled", 300.0, usd=1.2),
            event("completed", 310.0),
        )

        entry = entry_of(state)
        assert (entry.state, entry.settled_usd) == ("completed", 1.2)


FACTS = [
    pytest.param(event("pending", FACT_AT, request_id="req-1"), "pending", None, id="a request"),
    pytest.param(event("status", FACT_AT, status="IN_PROGRESS"), "orphaned", None, id="a status"),
    pytest.param(event("completed", FACT_AT), "completed", FACT_AT, id="a result"),
    pytest.param(event("fetched", FACT_AT, files=[]), "fetched", FACT_AT, id="a download"),
    pytest.param(event("verified", FACT_AT, usd_charged=1.4), "verified", FACT_AT, id="a charge"),
]


class TestAFactFromFal:
    @pytest.mark.parametrize(("fact", "state", "ended"), FACTS)
    def test_it_takes_the_guess_back_and_the_call_is_counted_again(
        self, fact: Event, state: str, ended: float | None
    ) -> None:
        entry = entry_of(state_of(asked(usd_reserved=2.1), freed_at_session_end(), fact))

        assert (entry.state, entry.released_unchecked, entry.settled_usd) == (state, False, None)
        assert entry.ended_at == ended

    @pytest.mark.parametrize(("fact", "state", "ended"), FACTS[:4])
    def test_what_is_counted_is_the_reservation_until_a_charge_is_measured(
        self, fact: Event, state: str, ended: float | None
    ) -> None:
        entry = entry_of(state_of(asked(usd_reserved=2.1), freed_at_session_end(), fact))

        assert (known_charge(entry), charge_of(entry)) == (None, 2.1)

    def test_a_measured_charge_is_counted_as_measured(self) -> None:
        verified = event("verified", FACT_AT, usd_charged=1.4)

        entry = entry_of(state_of(asked(usd_reserved=2.1), freed_at_session_end(), verified))

        assert (known_charge(entry), charge_of(entry)) == (1.4, 1.4)

    def test_the_reason_of_the_guess_goes_with_it(self) -> None:
        entry = entry_of(state_of(asked(), freed_at_session_end(), event("completed", FACT_AT)))

        assert entry.reason is None

    def test_the_request_the_fact_names_is_found_again(self) -> None:
        state = state_of(
            asked(), freed_at_session_end(), event("pending", FACT_AT, request_id="req-1")
        )

        assert state.entry_for_request("req-1") == entry_of(state)

    def test_a_release_by_hand_keeps_its_zero_whatever_arrives_later(self) -> None:
        state = state_of(asked(), freed_by_hand(), event("verified", FACT_AT, usd_charged=1.4))

        entry = entry_of(state)
        assert (entry.state, entry.settled_usd, known_charge(entry)) == ("verified", 0.0, 0.0)

    def test_a_fact_about_another_call_leaves_the_guess_alone(self) -> None:
        state = state_of(
            asked(),
            asked("toolu_2"),
            freed_at_session_end(),
            event("completed", FACT_AT, tool_use_id="toolu_2"),
        )

        assert entry_of(state).released_unchecked is True
        assert entry_of(state, "toolu_2").state == "completed"

    def test_a_fact_for_a_call_nobody_knows_is_still_noted_and_obeyed_by_no_one(self) -> None:
        state = state_of(
            asked(), freed_at_session_end(), event("completed", FACT_AT, tool_use_id="toolu_9")
        )

        assert state.anomalies == ["a completed row names the unknown call toolu_9"]
        assert entry_of(state).released_unchecked is True


class TestARowThatIsNoFact:
    @pytest.mark.parametrize(
        "row",
        [
            event("cancelled", FACT_AT),
            event("orphaned", FACT_AT),
            event("failed", FACT_AT, phase="call", error={"kind": "server"}),
            event("denied", FACT_AT),
            event("note", FACT_AT),
        ],
        ids=["cancelled", "orphaned", "failed", "denied", "note"],
    )
    def test_it_leaves_the_guess_as_it_is(self, row: Event) -> None:
        entry = entry_of(state_of(asked(), freed_at_session_end(), row))

        assert (entry.state, entry.settled_usd, entry.released_unchecked) == ("released", 0.0, True)
