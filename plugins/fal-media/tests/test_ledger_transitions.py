"""How each kind of row moves a call through its states, and what a row out of turn cannot undo."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, SHA, entry_of, event, reserved, state_of
from falkit.ledger_entry import OutputUrl
from falkit.ledger_events import Event
from falkit.ledger_state import LedgerState

URLS = [
    {"path": "video.url", "url": "https://cdn.example/a.mp4"},
    {"path": "thumb.url", "url": "https://cdn.example/a.png"},
]


def pending(t: float = 101.0, tool_use_id: str = "toolu_1", **fields: object) -> Event:
    return event("pending", t, tool_use_id=tool_use_id, **fields)


def completed(t: float = 102.0, tool_use_id: str = "toolu_1", **fields: object) -> Event:
    return event("completed", t, tool_use_id=tool_use_id, **fields)


def failed(
    t: float = 103.0,
    phase: str = "call",
    kind: str = "server",
    row: str = "failed",
    **fields: object,
) -> Event:
    error = {"kind": kind, **{k: fields.pop(k) for k in ("message_redacted",) if k in fields}}
    return event(row, t, phase=phase, error=error, **fields)


class TestReserved:
    def test_a_reservation_opens_a_call_in_the_reserved_state(self) -> None:
        state = state_of(
            reserved(
                "toolu_1", 100.0, cwd="/work/film", marker="step-3:1", late=True, session="s-1"
            )
        )

        entry = entry_of(state)
        assert (entry.state, entry.tool, entry.endpoint) == ("reserved", "submit_job", ENDPOINT)
        assert (entry.input_sha256, entry.usd_reserved, entry.started_at) == (SHA, 1.5, 100.0)
        assert (entry.cwd, entry.marker, entry.late) == ("/work/film", "step-3:1", True)
        assert entry.session == "s-1"

    def test_what_a_reservation_does_not_say_stays_unknown(self) -> None:
        entry = entry_of(state_of(reserved()))

        assert (entry.request_id, entry.ended_at, entry.cwd, entry.session) == (
            None,
            None,
            None,
            None,
        )
        assert (entry.late, entry.urls, entry.files, entry.settled_usd) == (False, (), (), None)
        assert (entry.asked, entry.unanswered_ask) == (False, False)

    def test_a_reservation_made_before_a_question_says_so(self) -> None:
        entry = entry_of(state_of(reserved(asked=True)))

        assert (entry.asked, entry.late, entry.unanswered_ask) == (True, False, True)

    def test_a_reply_ends_the_wait_for_an_answer_but_not_the_fact_of_the_question(self) -> None:
        entry = entry_of(state_of(reserved(asked=True), pending(request_id="req-1")))

        assert (entry.state, entry.asked, entry.unanswered_ask) == ("pending", True, False)

    def test_a_failure_ends_the_wait_for_an_answer_too(self) -> None:
        entry = entry_of(state_of(reserved(asked=True), failed()))

        assert (entry.state, entry.asked, entry.unanswered_ask) == ("failed", True, False)

    def test_a_question_nobody_answered_is_still_open_once_the_call_is_an_orphan(self) -> None:
        orphan = event("orphaned", 300.0, tool_use_id="toolu_1", reason="no reply")

        entry = entry_of(state_of(reserved(asked=True), orphan))

        assert (entry.state, entry.unanswered_ask) == ("orphaned", True)

    def test_two_calls_with_the_same_input_are_two_entries(self) -> None:
        state = state_of(reserved("toolu_1", 100.0), reserved("toolu_2", 101.0))

        assert list(state.entries) == ["toolu_1", "toolu_2"]

    def test_a_second_reservation_for_one_call_is_ignored_and_noted(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0, usd_reserved=1.0),
            reserved("toolu_1", 105.0, usd_reserved=9.0),
        )

        assert entry_of(state).usd_reserved == 1.0
        assert state.anomalies == ["call toolu_1 was reserved twice; the first reservation stands"]


class TestPending:
    def test_the_reply_of_a_submit_gives_the_call_its_request_and_its_links(self) -> None:
        state = state_of(
            reserved(),
            pending(
                request_id="req-1",
                status_url="https://queue.example/s",
                response_url="https://queue.example/r",
                cancel_url="https://queue.example/c",
            ),
        )

        entry = entry_of(state)
        assert entry.state == "pending"
        assert (entry.request_id, entry.status_url) == ("req-1", "https://queue.example/s")
        assert (entry.response_url, entry.cancel_url) == (
            "https://queue.example/r",
            "https://queue.example/c",
        )
        assert state.entry_for_request("req-1") == entry

    def test_a_reply_without_a_request_id_still_moves_the_call_on(self) -> None:
        assert entry_of(state_of(reserved(), pending())).state == "pending"

    def test_a_late_reply_brings_an_orphan_back_to_pending(self) -> None:
        state = state_of(reserved(), event("orphaned", 300.0), pending(310.0, request_id="req-1"))

        assert entry_of(state).state == "pending"

    def test_the_first_ids_stand_and_a_different_later_one_is_noted(self) -> None:
        state = state_of(
            reserved(), pending(request_id="req-1"), pending(110.0, request_id="req-2")
        )

        assert entry_of(state).request_id == "req-1"
        assert state.entry_for_request("req-2") is None
        assert state.anomalies == ["request_id of toolu_1 is req-1, a row says req-2"]

    def test_the_same_id_again_is_no_anomaly(self) -> None:
        state = state_of(
            reserved(), pending(request_id="req-1"), pending(110.0, request_id="req-1")
        )

        assert state.anomalies == []

    def test_a_later_row_fills_in_a_link_the_first_one_lacked(self) -> None:
        state = state_of(
            reserved(),
            pending(request_id="req-1"),
            pending(110.0, cancel_url="https://queue.example/c"),
        )

        assert entry_of(state).cancel_url == "https://queue.example/c"

    def test_a_request_id_that_two_calls_claim_is_noted(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            reserved("toolu_2", 101.0),
            pending(102.0, "toolu_1", request_id="req-1"),
            pending(103.0, "toolu_2", request_id="req-1"),
        )

        assert state.entry_for_request("req-1") == entry_of(state, "toolu_1")
        assert state.anomalies == ["request req-1 belongs to toolu_1 and toolu_2"]

    def test_a_reply_for_an_unknown_call_is_noted_and_creates_nothing(self) -> None:
        state = state_of(pending(tool_use_id="toolu_9", request_id="req-1"))

        assert dict(state.entries) == {}
        assert state.entry_for_request("req-1") is None
        assert state.anomalies == ["a pending row names the unknown call toolu_9"]

    @pytest.mark.parametrize("later", ["completed", "fetched", "verified"])
    def test_a_late_reply_never_takes_a_call_back_from_its_result(self, later: str) -> None:
        rows = {
            "completed": [completed()],
            "fetched": [completed(), event("fetched", 103.0)],
            "verified": [completed(), event("fetched", 103.0), event("verified", 104.0)],
        }

        state = state_of(reserved(), *rows[later], pending(110.0, request_id="req-1"))

        assert entry_of(state).state == later
        assert entry_of(state).request_id == "req-1"

    @pytest.mark.parametrize("ended", ["failed", "refused", "cancelled", "released"])
    def test_a_call_that_ended_stays_ended_when_a_pending_row_arrives(self, ended: str) -> None:
        end = {
            "failed": failed(),
            "refused": failed(row="refused", kind="content_policy"),
            "cancelled": event("cancelled", 103.0),
            "released": event("released", 103.0),
        }[ended]

        state = state_of(reserved(), end, pending(110.0, request_id="req-1"))

        assert entry_of(state).state == ended


class TestStatus:
    def test_the_last_status_seen_is_kept_as_written(self) -> None:
        state = state_of(reserved(), pending(), event("status", 110.0, status="IN_PROGRESS"))

        assert entry_of(state).last_status == "IN_PROGRESS"
        assert entry_of(state).state == "pending"

    def test_a_status_row_that_names_the_request_id_gives_a_call_its_id(self) -> None:
        state = state_of(reserved(), event("status", 110.0, status="in_queue", request_id="req-1"))

        assert state.entry_for_request("req-1") == entry_of(state)

    def test_a_status_for_an_unknown_call_is_noted(self) -> None:
        state = state_of(event("status", 110.0, tool_use_id="toolu_9"))

        assert state.anomalies == ["a status row names the unknown call toolu_9"]


class TestCompleted:
    def test_a_completion_ends_the_wait_and_keeps_the_output_links(self) -> None:
        state = state_of(
            reserved(), pending(request_id="req-1"), completed(urls=URLS, request_id="req-1")
        )

        entry = entry_of(state)
        assert (entry.state, entry.ended_at) == ("completed", 102.0)
        assert entry.urls == (
            OutputUrl("video.url", "https://cdn.example/a.mp4"),
            OutputUrl("thumb.url", "https://cdn.example/a.png"),
        )

    def test_a_synchronous_run_completes_straight_from_the_reservation(self) -> None:
        assert entry_of(state_of(reserved(), completed())).state == "completed"

    def test_a_completion_that_names_the_request_gives_the_call_its_id(self) -> None:
        state = state_of(reserved(), completed(request_id="req-1"))

        assert state.entry_for_request("req-1") == entry_of(state)

    def test_the_links_of_the_first_completion_with_links_are_the_ones_kept(self) -> None:
        other = [{"path": "video.url", "url": "https://cdn.example/other.mp4"}]

        state = state_of(reserved(), completed(urls=URLS), completed(110.0, urls=other))

        assert entry_of(state).urls[0].url == "https://cdn.example/a.mp4"

    def test_a_completion_without_links_leaves_room_for_a_later_one_with_links(self) -> None:
        state = state_of(reserved(), completed(), completed(110.0, urls=URLS))

        assert len(entry_of(state).urls) == 2

    def test_the_end_time_is_that_of_the_first_completion(self) -> None:
        state = state_of(reserved(), completed(102.0), completed(110.0))

        assert entry_of(state).ended_at == 102.0

    @pytest.mark.parametrize(
        ("beyond", "rows"),
        [
            ("fetched", [event("fetched", 103.0)]),
            ("verified", [event("fetched", 103.0), event("verified", 104.0)]),
        ],
    )
    def test_a_repeated_completion_does_not_take_a_call_back_from_its_files(
        self, beyond: str, rows: list[Event]
    ) -> None:
        state = state_of(reserved(), completed(), *rows, completed(110.0))

        assert entry_of(state).state == beyond

    @pytest.mark.parametrize("before", ["orphaned", "failed", "refused", "cancelled", "released"])
    def test_a_completion_is_a_fact_that_overrides_an_earlier_ending(self, before: str) -> None:
        earlier = {
            "orphaned": event("orphaned", 101.0),
            "failed": failed(101.0),
            "refused": failed(101.0, row="refused", kind="content_policy"),
            "cancelled": event("cancelled", 101.0),
            "released": event("released", 101.0),
        }[before]

        assert entry_of(state_of(reserved(), earlier, completed(110.0))).state == "completed"

    def test_a_release_keeps_its_zero_charge_when_the_call_turns_out_to_have_run(self) -> None:
        state = state_of(reserved(), event("released", 101.0), completed(110.0))

        assert (entry_of(state).state, entry_of(state).settled_usd) == ("completed", 0.0)

    def test_a_completion_for_an_unknown_call_is_noted(self) -> None:
        state = state_of(completed(tool_use_id="toolu_9"))

        assert state.anomalies == ["a completed row names the unknown call toolu_9"]


class TestFetchedAndVerified:
    def test_the_fetch_keeps_the_files_and_moves_the_call_on(self) -> None:
        files = [{"path": "/work/a.mp4", "bytes": 10, "sha256": SHA}]

        state = state_of(reserved(), completed(), event("fetched", 110.0, files=files))

        assert entry_of(state).state == "fetched"
        assert entry_of(state).files == tuple(files)

    def test_a_fetch_proves_the_job_ran_even_if_no_completion_was_seen(self) -> None:
        state = state_of(reserved(), pending(), event("fetched", 110.0))

        assert (entry_of(state).state, entry_of(state).ended_at) == ("fetched", 110.0)

    def test_the_end_time_of_a_completion_is_not_moved_by_the_fetch(self) -> None:
        state = state_of(reserved(), completed(102.0), event("fetched", 110.0))

        assert entry_of(state).ended_at == 102.0

    def test_verification_sets_the_measured_charge(self) -> None:
        state = state_of(
            reserved(),
            completed(),
            event("fetched", 103.0),
            event("verified", 110.0, usd_charged=1.2),
        )

        assert (entry_of(state).state, entry_of(state).verified_usd) == ("verified", 1.2)

    def test_the_end_time_of_a_completion_is_not_moved_by_the_verification(self) -> None:
        state = state_of(reserved(), completed(102.0), event("verified", 110.0))

        assert entry_of(state).ended_at == 102.0

    def test_verification_without_a_charge_leaves_it_unknown(self) -> None:
        assert entry_of(state_of(reserved(), event("verified", 110.0))).verified_usd is None

    def test_verification_may_replace_the_files_with_probed_ones(self) -> None:
        probed = [{"path": "/work/a.mp4", "probe": {"duration_s": 5.0}}]

        state = state_of(
            reserved(),
            event("fetched", 103.0, files=[{"path": "/work/a.mp4"}]),
            event("verified", 110.0, files=probed),
        )

        assert entry_of(state).files == tuple(probed)

    def test_verification_without_files_keeps_the_fetched_ones(self) -> None:
        files = [{"path": "/work/a.mp4"}]

        state = state_of(reserved(), event("fetched", 103.0, files=files), event("verified", 110.0))

        assert entry_of(state).files == tuple(files)

    def test_a_late_fetch_does_not_undo_a_verification(self) -> None:
        state = state_of(reserved(), event("verified", 105.0), event("fetched", 110.0))

        assert entry_of(state).state == "verified"


class TestFailures:
    @pytest.mark.parametrize("row", ["failed", "refused"])
    def test_a_failure_ends_the_call_and_keeps_what_went_wrong(self, row: str) -> None:
        state = state_of(
            reserved(), failed(103.0, "call", "validation", row, message_redacted="missing prompt")
        )

        entry = entry_of(state)
        assert (entry.state, entry.error_phase, entry.error_kind) == (row, "call", "validation")
        assert (entry.error_message, entry.ended_at) == ("missing prompt", 103.0)

    def test_a_failure_without_a_message_leaves_the_message_unknown(self) -> None:
        assert entry_of(state_of(reserved(), failed())).error_message is None

    @pytest.mark.parametrize(
        "earlier", [pending(), event("orphaned", 101.0)], ids=["pending", "orphaned"]
    )
    def test_a_call_that_is_pending_or_orphaned_can_fail(self, earlier: Event) -> None:
        assert entry_of(state_of(reserved(), earlier, failed(110.0, "result"))).state == "failed"

    def test_a_new_failure_replaces_the_reason_of_an_earlier_one(self) -> None:
        state = state_of(
            reserved(),
            failed(103.0, "call", "timeout"),
            failed(110.0, "result", "content_policy", "refused"),
        )

        entry = entry_of(state)
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "refused",
            "content_policy",
            "result",
        )

    def test_a_failure_can_follow_a_refusal_and_take_its_place(self) -> None:
        state = state_of(
            reserved(),
            failed(103.0, "result", "content_policy", "refused"),
            failed(110.0, "call", "timeout"),
        )

        assert (entry_of(state).state, entry_of(state).error_kind) == ("failed", "timeout")

    def test_the_end_time_is_that_of_the_first_failure(self) -> None:
        state = state_of(reserved(), failed(103.0), failed(110.0, "result", "timeout"))

        assert entry_of(state).ended_at == 103.0

    @pytest.mark.parametrize("beyond", ["completed", "fetched", "verified"])
    def test_an_error_after_a_result_says_nothing_about_the_job(self, beyond: str) -> None:
        rows = {
            "completed": [completed()],
            "fetched": [completed(), event("fetched", 103.0)],
            "verified": [completed(), event("fetched", 103.0), event("verified", 104.0)],
        }[beyond]

        state = state_of(reserved(), *rows, failed(110.0, "result", "server"))

        assert entry_of(state).state == beyond
        assert entry_of(state).error_kind is None

    @pytest.mark.parametrize("ended", ["cancelled", "released"])
    def test_a_cancelled_or_released_call_is_not_turned_into_a_failure(self, ended: str) -> None:
        state = state_of(reserved(), event(ended, 103.0), failed(110.0, "result", "server"))

        assert entry_of(state).state == ended

    def test_a_failure_for_an_unknown_call_is_noted(self) -> None:
        state = state_of(failed(tool_use_id="toolu_9"))

        assert state.anomalies == ["a failed row names the unknown call toolu_9"]


class TestCancelledOrphanedReleasedSettled:
    @pytest.mark.parametrize("before", ["reserved", "pending", "orphaned"])
    def test_a_call_that_has_not_produced_a_result_can_be_cancelled(self, before: str) -> None:
        earlier = {
            "reserved": [],
            "pending": [pending()],
            "orphaned": [event("orphaned", 101.0)],
        }[before]

        state = state_of(reserved(), *earlier, event("cancelled", 110.0, request_id="req-1"))

        assert (entry_of(state).state, entry_of(state).ended_at) == ("cancelled", 110.0)
        assert state.entry_for_request("req-1") == entry_of(state)

    @pytest.mark.parametrize("beyond", ["completed", "fetched", "verified", "failed"])
    def test_a_late_cancel_changes_nothing_when_the_call_already_ended(self, beyond: str) -> None:
        rows = {
            "completed": [completed()],
            "fetched": [event("fetched", 103.0)],
            "verified": [event("verified", 103.0)],
            "failed": [failed(103.0)],
        }[beyond]

        assert entry_of(state_of(reserved(), *rows, event("cancelled", 110.0))).state == beyond

    def test_a_reservation_without_a_reply_becomes_an_orphan_with_its_reason(self) -> None:
        state = state_of(reserved(), event("orphaned", 300.0, reason="no reply within 180 s"))

        assert (entry_of(state).state, entry_of(state).reason) == (
            "orphaned",
            "no reply within 180 s",
        )

    @pytest.mark.parametrize("later", ["pending", "completed", "failed"])
    def test_only_a_reservation_can_become_an_orphan(self, later: str) -> None:
        rows = {"pending": pending(), "completed": completed(), "failed": failed()}

        state = state_of(reserved(), rows[later], event("orphaned", 300.0))

        assert entry_of(state).state == later

    @pytest.mark.parametrize("before", ["reserved", "pending", "completed", "failed", "orphaned"])
    def test_a_release_ends_any_call_with_a_zero_charge_and_a_reason(self, before: str) -> None:
        earlier = {
            "reserved": [],
            "pending": [pending()],
            "completed": [completed()],
            "failed": [failed()],
            "orphaned": [event("orphaned", 101.0)],
        }[before]

        state = state_of(
            reserved(), *earlier, event("released", 200.0, reason="not on the dashboard")
        )

        entry = entry_of(state)
        assert (entry.state, entry.settled_usd, entry.reason) == (
            "released",
            0.0,
            "not on the dashboard",
        )

    def test_the_end_time_of_a_call_is_not_moved_by_a_release(self) -> None:
        state = state_of(reserved(), failed(103.0), event("released", 200.0))

        assert entry_of(state).ended_at == 103.0

    def test_settling_sets_the_charge_in_any_state_and_the_latest_amount_wins(self) -> None:
        state = state_of(
            reserved(),
            event("settled", 110.0, usd=0.9, reason="invoice"),
            event("settled", 120.0, usd=1.1),
        )

        entry = entry_of(state)
        assert (entry.state, entry.settled_usd, entry.settle_reason) == ("reserved", 1.1, None)

    def test_settling_keeps_the_state_of_the_call(self) -> None:
        state = state_of(
            reserved(), completed(), event("settled", 110.0, usd=0.9, reason="invoice")
        )

        assert (entry_of(state).state, entry_of(state).settle_reason) == ("completed", "invoice")

    @pytest.mark.parametrize("kind", ["cancelled", "orphaned", "released", "settled"])
    def test_a_row_for_an_unknown_call_is_noted_not_obeyed(self, kind: str) -> None:
        state = state_of(event(kind, 110.0, tool_use_id="toolu_9"))

        assert dict(state.entries) == {}
        assert state.anomalies == [f"a {kind} row names the unknown call toolu_9"]


class TestBudgetRows:
    def test_a_budget_row_sets_the_caps(self) -> None:
        state = state_of(
            event(
                "budget", 50.0, total_usd=40, daily_usd=10, confirm_above_usd=2, since="2026-10-01"
            )
        )

        budget = state.budget
        assert budget is not None
        assert (budget.total_usd, budget.daily_usd, budget.confirm_above_usd) == (40.0, 10.0, 2.0)
        assert (budget.since, budget.set_at) == ("2026-10-01", 50.0)

    def test_what_a_budget_row_does_not_say_takes_its_default(self) -> None:
        budget = state_of(event("budget", 50.0, total_usd=40)).budget

        assert budget is not None
        assert (budget.daily_usd, budget.confirm_above_usd, budget.since) == (None, 5.0, None)

    def test_a_confirmation_threshold_of_zero_is_kept_not_replaced_by_the_default(self) -> None:
        budget = state_of(event("budget", 50.0, total_usd=40, confirm_above_usd=0)).budget

        assert budget is not None
        assert budget.confirm_above_usd == 0.0

    def test_the_latest_row_replaces_the_earlier_one_as_a_whole(self) -> None:
        state = state_of(
            event("budget", 50.0, total_usd=40, daily_usd=10, since="2026-10-01"),
            event("budget", 60.0, total_usd=100),
        )

        budget = state.budget
        assert budget is not None
        assert (budget.total_usd, budget.daily_usd, budget.since) == (100.0, None, None)

    def test_a_ledger_without_a_budget_row_has_no_budget(self) -> None:
        assert LedgerState().budget is None


class TestRowsThatChangeNoCall:
    @pytest.mark.parametrize("kind", ["denied", "note", "breaker"])
    def test_audit_rows_leave_the_calls_alone_but_are_counted(self, kind: str) -> None:
        state = state_of(reserved(), event(kind, 150.0))

        assert entry_of(state).state == "reserved"
        assert (state.event_count, state.last_event_at) == (2, 150.0)
