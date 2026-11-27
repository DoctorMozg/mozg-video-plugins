"""Which earlier call a new one repeats, and what that means for it."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, OTHER_SHA, SHA, event, reserved, state_of
from falkit.ledger_events import Event
from falkit.ledger_state import LedgerState


class TestDuplicates:
    def failure(
        self, kind: str, phase: str, row: str = "failed", tool_use_id: str = "toolu_1"
    ) -> Event:
        return event(row, 110.0, tool_use_id=tool_use_id, phase=phase, error={"kind": kind})

    def test_a_call_that_was_never_made_before_has_no_duplicate(self) -> None:
        assert state_of(reserved()).duplicate_of(ENDPOINT, OTHER_SHA) is None
        assert state_of(reserved()).duplicate_of("fal-ai/other", SHA) is None
        assert LedgerState().duplicate_of(ENDPOINT, SHA) is None

    @pytest.mark.parametrize("rows", [[], ["pending"], ["orphaned"]])
    def test_a_call_still_out_makes_the_new_one_a_repeat_of_it(self, rows: list[str]) -> None:
        extra = [event(kind, 101.0) for kind in rows]

        found = state_of(reserved(), *extra).duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert (found.kind, found.entry.tool_use_id) == ("in_flight", "toolu_1")

    @pytest.mark.parametrize("rows", [["completed"], ["completed", "fetched"], ["verified"]])
    def test_a_call_that_made_something_makes_the_new_one_a_second_take(
        self, rows: list[str]
    ) -> None:
        extra = [event(kind, 101.0 + n) for n, kind in enumerate(rows)]

        found = state_of(reserved(), *extra).duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert found.kind == "finished"

    @pytest.mark.parametrize(
        ("tool", "row", "phase", "kind"),
        [
            ("submit_job", "refused", "result", "content_policy"),
            ("submit_job", "failed", "result", "server"),
            ("submit_job", "failed", "result", "validation"),
            ("submit_job", "failed", "call", "timeout"),
            ("submit_job", "failed", "call", "unclassified"),
            ("run_model", "refused", "call", "content_policy"),
            ("run_model", "failed", "call", "server"),
            ("run_model", "failed", "call", "timeout"),
        ],
    )
    def test_a_call_that_ended_in_an_error_that_may_have_cost_money_is_a_reason_to_ask(
        self, tool: str, row: str, phase: str, kind: str
    ) -> None:
        state = state_of(reserved(tool=tool), self.failure(kind, phase, row))

        found = state.duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert found.kind == "error"

    @pytest.mark.parametrize(
        ("tool", "row", "kind"),
        [
            ("submit_job", "failed", "validation"),
            ("submit_job", "failed", "server"),
            ("submit_job", "failed", "auth"),
            ("submit_job", "failed", "lock"),
            ("submit_job", "refused", "content_policy"),
            ("run_model", "failed", "validation"),
        ],
    )
    def test_a_call_that_was_turned_away_at_the_door_is_not_a_duplicate(
        self, tool: str, row: str, kind: str
    ) -> None:
        state = state_of(reserved(tool=tool), self.failure(kind, "call", row))

        assert state.duplicate_of(ENDPOINT, SHA) is None

    @pytest.mark.parametrize("ending", ["cancelled", "released"])
    def test_a_cancelled_or_released_call_is_not_a_duplicate(self, ending: str) -> None:
        assert state_of(reserved(), event(ending, 101.0)).duplicate_of(ENDPOINT, SHA) is None

    def test_a_call_still_out_outranks_a_finished_one_which_outranks_an_error(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            self.failure("server", "result"),
            reserved("toolu_2", 120.0),
            event("completed", 121.0, tool_use_id="toolu_2"),
            reserved("toolu_3", 130.0),
        )

        found = state.duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert (found.kind, found.entry.tool_use_id) == ("in_flight", "toolu_3")

    def test_the_latest_call_that_is_still_out_is_the_one_named(self) -> None:
        state = state_of(reserved("toolu_1", 100.0), reserved("toolu_2", 120.0))

        found = state.duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert found.entry.tool_use_id == "toolu_2"

    def test_a_finished_call_outranks_an_error(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            self.failure("server", "result"),
            reserved("toolu_2", 120.0),
            event("completed", 121.0, tool_use_id="toolu_2"),
        )

        found = state.duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert (found.kind, found.entry.tool_use_id) == ("finished", "toolu_2")

    def test_the_latest_call_of_a_kind_is_the_one_named(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            event("completed", 101.0, tool_use_id="toolu_1"),
            reserved("toolu_2", 120.0),
            event("completed", 121.0, tool_use_id="toolu_2"),
        )

        found = state.duplicate_of(ENDPOINT, SHA)

        assert found is not None
        assert found.entry.tool_use_id == "toolu_2"


def orphan(tool_use_id: str = "toolu_1", t: float = 100.0) -> list[Event]:
    """A call whose reply no hook saw, as the ledger marks it."""
    return [reserved(tool_use_id, t), event("orphaned", t + 1, tool_use_id=tool_use_id)]


def settled(usd: float, tool_use_id: str = "toolu_1", t: float = 110.0) -> Event:
    return event("settled", t, tool_use_id=tool_use_id, usd=usd)


def repeat_of(*rows: Event) -> tuple[str, str] | None:
    """The kind and the call that a new call with the same input would repeat."""
    found = state_of(*rows).duplicate_of(ENDPOINT, SHA)
    return None if found is None else (found.kind, found.entry.tool_use_id)


class TestOrphansThatAPersonDecided:
    def test_an_orphan_nobody_decided_is_still_out(self) -> None:
        assert repeat_of(*orphan()) == ("in_flight", "toolu_1")

    @pytest.mark.parametrize("usd", [0.01, 2.0, 99.5])
    def test_an_orphan_found_billed_is_a_billed_repeat_whatever_it_cost(self, usd: float) -> None:
        assert repeat_of(*orphan(), settled(usd)) == ("billed", "toolu_1")

    def test_an_orphan_settled_at_nothing_repeats_nothing(self) -> None:
        assert repeat_of(*orphan(), settled(0.0)) is None

    def test_a_released_orphan_repeats_nothing(self) -> None:
        assert repeat_of(*orphan(), event("released", 110.0)) is None

    @pytest.mark.parametrize(
        "rows",
        [
            [reserved(), settled(2.0)],
            [reserved(), event("pending", 101.0, request_id="req-1"), settled(2.0)],
        ],
        ids=["reserved", "submitted"],
    )
    def test_a_call_that_is_not_an_orphan_stays_out_whatever_its_charge(
        self, rows: list[Event]
    ) -> None:
        assert repeat_of(*rows) == ("in_flight", "toolu_1")

    def test_an_orphan_that_got_its_request_id_is_out_again(self) -> None:
        pending = event("pending", 120.0, request_id="req-9")

        assert repeat_of(*orphan(), settled(2.0), pending) == ("in_flight", "toolu_1")

    def test_an_orphan_whose_result_was_recorded_is_a_finished_take(self) -> None:
        done = event("completed", 120.0)

        assert repeat_of(*orphan(), settled(2.0), done) == ("finished", "toolu_1")

    def test_a_call_still_out_outranks_a_billed_orphan(self) -> None:
        rows = [*orphan("toolu_1"), settled(2.0), reserved("toolu_2", 130.0)]

        assert repeat_of(*rows) == ("in_flight", "toolu_2")

    def test_a_finished_call_outranks_a_billed_orphan(self) -> None:
        rows = [
            *orphan("toolu_1"),
            settled(2.0),
            reserved("toolu_2", 130.0),
            event("completed", 131.0, tool_use_id="toolu_2"),
        ]

        assert repeat_of(*rows) == ("finished", "toolu_2")

    def test_a_billed_orphan_outranks_an_error(self) -> None:
        failed = event(
            "failed", 111.0, tool_use_id="toolu_2", phase="result", error={"kind": "server"}
        )
        rows = [*orphan("toolu_1"), settled(2.0), reserved("toolu_2", 105.0), failed]

        assert repeat_of(*rows) == ("billed", "toolu_1")

    def test_the_latest_billed_orphan_is_the_one_named(self) -> None:
        rows = [
            *orphan("toolu_1"),
            settled(2.0, "toolu_1"),
            *orphan("toolu_2", 200.0),
            settled(2.0, "toolu_2", 210.0),
        ]

        assert repeat_of(*rows) == ("billed", "toolu_2")
