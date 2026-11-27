"""The Post hook for the tools that follow a job: status checks, results, cancels and adoption."""

from __future__ import annotations

import logging

import pytest
from fal_hook_docs import SPEECH, video_call
from fal_ledger_docs import PutRows, budget_row, event
from fal_post_docs import (
    CANCEL_URL,
    CLIP_URL,
    OTHER_REQUEST_ID,
    REQUEST_ID,
    STATUS_URL,
    after,
    answered,
    clip_result,
    entry_at,
    failed,
    held,
    kinds,
    poll,
    queue_links,
    queued,
    rows_like,
    status_reply,
    submit_reply,
)
from falkit.hook_post import PostRecorder
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_entry import OutputUrl
from falkit.ledger_events import Event
from falkit.ledger_money import charge_of

URL_INPUTS = ["status_url", "response_url", "cancel_url"]


class TestStatusChecks:
    def test_a_status_is_recorded_when_it_changes_and_not_when_it_repeats(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job", "toolu_2"), status_reply("IN_QUEUE")))
        recorder.record_result(answered(poll("check_job", "toolu_3"), status_reply("IN_PROGRESS")))
        recorder.record_result(answered(poll("check_job", "toolu_4"), status_reply("in_progress")))

        rows = rows_like(ledger.path, "status")
        assert [(row.fields["status"], row.fields["via"]) for row in rows] == [
            ("in_queue", "toolu_2"),
            ("in_progress", "toolu_3"),
        ]
        assert entry_at(ledger.path).state == "pending"

    def test_a_status_that_goes_back_is_recorded_again(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job", "toolu_2"), status_reply("IN_PROGRESS")))
        recorder.record_result(answered(poll("check_job", "toolu_3"), status_reply("IN_QUEUE")))
        recorder.record_result(answered(poll("check_job", "toolu_4"), status_reply("IN_PROGRESS")))

        assert len(rows_like(ledger.path, "status")) == 3

    def test_completed_in_capitals_completes_the_call_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job", "toolu_2"), status_reply("COMPLETED")))
        recorder.record_result(answered(poll("check_job", "toolu_3"), status_reply("COMPLETED")))

        [row] = rows_like(ledger.path, "completed")
        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending", "completed"]
        assert (entry.state, entry.urls) == ("completed", ())
        assert row.fields["via"] == "toolu_2"
        assert "urls" not in row.fields

    def test_the_result_after_the_status_adds_the_files_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        recorder.record_result(answered(poll("check_job", "toolu_2"), status_reply("COMPLETED")))

        recorder.record_result(answered(poll("get_job_result", "toolu_3"), clip_result()))
        recorder.record_result(answered(poll("get_job_result", "toolu_4"), clip_result()))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending", "completed", "completed"]
        assert entry.urls == (OutputUrl("video.url", CLIP_URL),)
        assert rows_like(ledger.path, "completed")[1].fields["via"] == "toolu_3"

    def test_the_result_alone_completes_the_call_with_its_files(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("get_job_result"), clip_result()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.urls) == ("completed", (OutputUrl("video.url", CLIP_URL),))

    def test_a_result_answer_that_still_says_in_progress_is_only_a_status(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("get_job_result"), status_reply("IN_PROGRESS")))

        assert kinds(ledger.path) == ["reserved", "pending", "status"]

    def test_links_the_call_lacks_are_filed_from_a_poll_answer(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held(), event("pending", 101.0, tool_use_id="toolu_1", request_id=REQUEST_ID))

        reply = status_reply("IN_PROGRESS", **queue_links())
        recorder.record_result(answered(poll("check_job", "toolu_2"), reply))

        [_, late_links] = rows_like(ledger.path, "pending")
        entry = entry_at(ledger.path)
        assert entry.status_url == queue_links()["status_url"]
        assert late_links.fields["via"] == "toolu_2"
        assert "request_id" not in late_links.fields

    def test_a_poll_answer_that_repeats_known_links_is_neither_filed_nor_noted(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job"), submit_reply()))

        assert kinds(ledger.path) == ["reserved", "pending"]


class TestNothingToFile:
    def test_a_status_check_that_says_nothing_new_leaves_no_trace_in_the_ledger(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job"), {"queue_position": 3}))

        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_an_unreadable_result_is_noted_and_the_call_stays_open(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        text = [{"type": "text", "text": "the result is still being written"}]

        recorder.record_result(after(poll("get_job_result"), text))

        [note] = rows_like(ledger.path, "note")
        assert (note.fields["topic"], note.fields["tool"]) == ("unparsed", "get_job_result")
        assert note.fields["entry"] == "toolu_1"
        assert entry_at(ledger.path).state == "pending"

    def test_a_poll_of_a_job_the_ledger_does_not_know_leaves_it_alone(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_result(answered(poll("check_job"), status_reply("COMPLETED")))

        assert not ledger.path.exists()

    def test_a_poll_that_names_no_job_is_ignored(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("check_job", request_id=None), status_reply("X")))

        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_a_poll_that_names_no_job_does_not_adopt_either(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        before = ledger.path.read_bytes()

        recorder.record_result(
            answered(poll("check_job", request_id=None), status_reply("IN_PROGRESS"))
        )

        assert ledger.path.read_bytes() == before

    @pytest.mark.parametrize("request_id", ["", "  ", "bad id", "-x", 5, ["a"], {"a": 1}])
    def test_a_request_id_that_is_not_one_is_not_looked_up(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, request_id: object
    ) -> None:
        put_rows(*queued())

        recorder.record_result(
            answered(poll("check_job", request_id=request_id), status_reply("IN_PROGRESS"))
        )

        assert kinds(ledger.path) == ["reserved", "pending"]


class TestHowACallIsFound:
    @pytest.mark.parametrize("name", URL_INPUTS)
    def test_a_poll_that_names_only_a_url_is_joined_by_the_id_inside_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, name: str
    ) -> None:
        put_rows(*queued())
        call = poll("check_job", request_id=None, **{name: queue_links()[name]})

        recorder.record_result(answered(call, status_reply("IN_PROGRESS")))

        assert entry_at(ledger.path).last_status == "in_progress"

    def test_the_request_id_wins_over_a_url_that_names_another_job(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        other = queue_links(OTHER_REQUEST_ID)["status_url"]
        call = poll("check_job", status_url=other)

        recorder.record_result(answered(call, status_reply("IN_PROGRESS")))

        assert entry_at(ledger.path).last_status == "in_progress"

    def test_two_jobs_are_told_apart_by_their_request_ids(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued("toolu_1"), *queued("toolu_5", OTHER_REQUEST_ID))

        recorder.record_result(
            answered(poll("check_job", request_id=OTHER_REQUEST_ID), status_reply("COMPLETED"))
        )

        assert entry_at(ledger.path, "toolu_5").state == "completed"
        assert entry_at(ledger.path, "toolu_1").state == "pending"


class TestAdoption:
    def test_a_poll_that_names_an_unknown_job_gives_it_to_the_oldest_call_without_one(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(poll("check_job"), status_reply("IN_PROGRESS")))

        entry = entry_at(ledger.path)
        [row] = rows_like(ledger.path, "pending")
        assert kinds(ledger.path) == ["reserved", "pending", "status"]
        assert (entry.state, entry.request_id, entry.last_status) == (
            "pending",
            REQUEST_ID,
            "in_progress",
        )
        assert row.fields["adopted"] is True
        assert row.fields["via"] == "toolu_2"

    def test_an_answer_that_names_the_adopted_job_adds_no_second_pending_row(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(
            answered(poll("check_job"), status_reply("IN_PROGRESS", request_id=REQUEST_ID))
        )

        assert kinds(ledger.path) == ["reserved", "pending", "status"]

    def test_the_urls_the_poll_carried_are_kept_with_the_adopted_id(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        links = queue_links()

        call = poll("check_job", **links)
        recorder.record_result(answered(call, status_reply("IN_PROGRESS")))

        entry = entry_at(ledger.path)
        assert (entry.status_url, entry.response_url, entry.cancel_url) == tuple(links.values())

    def test_an_url_that_is_not_one_is_not_kept(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        call = poll("check_job", status_url="javascript:alert(1)", cancel_url=5)
        recorder.record_result(answered(call, status_reply("IN_PROGRESS")))

        entry = entry_at(ledger.path)
        assert (entry.request_id, entry.status_url, entry.cancel_url) == (REQUEST_ID, None, None)

    def test_the_oldest_of_two_calls_is_taken_first(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held("toolu_1", t=100.0), held("toolu_3", t=200.0))

        recorder.record_result(answered(poll("check_job", "toolu_8"), status_reply("IN_QUEUE")))
        recorder.record_result(
            answered(poll("check_job", "toolu_9", OTHER_REQUEST_ID), status_reply("IN_QUEUE"))
        )

        assert entry_at(ledger.path, "toolu_1").request_id == REQUEST_ID
        assert entry_at(ledger.path, "toolu_3").request_id == OTHER_REQUEST_ID

    def test_a_job_adopted_once_is_found_by_its_id_and_not_adopted_again(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held("toolu_1", t=100.0), held("toolu_3", t=200.0))
        recorder.record_result(answered(poll("check_job", "toolu_8"), status_reply("IN_QUEUE")))

        recorder.record_result(answered(poll("check_job", "toolu_9"), status_reply("COMPLETED")))

        assert len(rows_like(ledger.path, "pending")) == 1
        assert entry_at(ledger.path, "toolu_1").state == "completed"
        assert entry_at(ledger.path, "toolu_3").request_id is None

    def test_a_call_that_lost_its_reservation_to_a_timeout_can_still_be_adopted(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held(), event("orphaned", 150.0, tool_use_id="toolu_1"))

        recorder.record_result(answered(poll("check_job"), status_reply("IN_PROGRESS")))

        assert entry_at(ledger.path).state == "pending"

    @pytest.mark.parametrize(
        "rows",
        [
            [held(endpoint=SPEECH)],
            queued(),
            [
                held(),
                event("failed", 110.0, tool_use_id="toolu_1", phase="call", error={"kind": "auth"}),
            ],
        ],
        ids=["another endpoint", "already has an id", "already ended"],
    )
    def test_a_call_that_cannot_take_the_id_does_not_get_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, rows: list[Event]
    ) -> None:
        put_rows(*rows)
        before = ledger.path.read_bytes()

        recorder.record_result(
            answered(poll("check_job", request_id=OTHER_REQUEST_ID), status_reply("X"))
        )

        assert ledger.path.read_bytes() == before

    @pytest.mark.parametrize(
        "response",
        [
            {"error": "Request not found"},
            [{"type": "text", "text": "Request not found"}],
            None,
        ],
    )
    def test_an_answer_that_is_an_error_or_no_answer_does_not_adopt(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, response: object
    ) -> None:
        put_rows(held())
        before = ledger.path.read_bytes()

        recorder.record_result(after(poll("check_job"), response))

        assert ledger.path.read_bytes() == before

    def test_a_failed_poll_does_not_adopt(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        before = ledger.path.read_bytes()

        recorder.record_failure(failed(poll("check_job"), "404 Request not found"))

        assert ledger.path.read_bytes() == before

    def test_the_adoption_is_logged_as_a_warning(
        self, recorder: PostRecorder, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(held())
        caplog.set_level(logging.INFO, logger="falkit.hook_post")

        recorder.record_result(answered(poll("check_job"), status_reply("IN_PROGRESS")))

        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert warnings == [f"request {REQUEST_ID} adopted by the call toolu_1"]


class TestCancel:
    def test_a_cancel_that_went_through_ends_the_call_that_is_still_out(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(
            answered(poll("cancel_job", "toolu_2"), {"status": "CANCELLATION_REQUESTED"})
        )

        [row] = rows_like(ledger.path, "cancelled")
        assert entry_at(ledger.path).state == "cancelled"
        assert (row.fields["request_id"], row.fields["via"]) == (REQUEST_ID, "toolu_2")

    @pytest.mark.parametrize("response", [None, [], "cancelled", {"message": "ok"}])
    def test_an_answer_of_a_shape_nobody_has_seen_still_counts_as_a_cancel(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, response: object
    ) -> None:
        put_rows(*queued())

        recorder.record_result(after(poll("cancel_job"), response))

        assert entry_at(ledger.path).state == "cancelled"

    def test_the_charge_stays_the_worst_case_after_a_cancel(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("cancel_job"), {"status": "CANCELLATION_REQUESTED"}))

        assert charge_of(entry_at(ledger.path)) == 2.1

    @pytest.mark.parametrize("status", ["COMPLETED", "ALREADY_COMPLETED", "completed"])
    def test_a_cancel_that_found_the_job_finished_does_not_end_the_call(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, status: str
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("cancel_job"), {"status": status}))

        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_a_cancel_of_a_call_that_has_a_result_changes_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued(), event("completed", 120.0, tool_use_id="toolu_1"))
        before = ledger.path.read_bytes()

        recorder.record_result(answered(poll("cancel_job"), {"status": "CANCELLATION_REQUESTED"}))

        assert ledger.path.read_bytes() == before

    def test_a_cancel_that_failed_is_noted_with_the_masked_error(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll("cancel_job"), "400 cannot cancel, token=abcd1234efgh"))

        [note] = rows_like(ledger.path, "note")
        assert note.fields["topic"] == "cancel_error"
        assert note.fields["text"] == "400 cannot cancel, token=***"
        assert entry_at(ledger.path).state == "pending"

    def test_a_long_error_of_a_cancel_is_cut_to_the_length_of_a_note(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("cancel_job"), {"error": "too late " * 100}))

        [note] = rows_like(ledger.path, "note")
        assert len(str(note.fields["text"])) == 400
        assert str(note.fields["text"]).endswith("...")

    def test_a_cancel_whose_answer_is_an_error_object_is_noted_too(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("cancel_job"), {"error": "too late"}))

        [note] = rows_like(ledger.path, "note")
        assert (note.fields["topic"], note.fields["text"]) == ("cancel_error", "error: too late")
        assert entry_at(ledger.path).state == "pending"

    def test_a_cancel_of_an_unknown_job_is_not_adopted_by_a_reservation(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        before = ledger.path.read_bytes()

        recorder.record_result(answered(poll("cancel_job"), {"status": "CANCELLATION_REQUESTED"}))

        assert ledger.path.read_bytes() == before

    def test_the_cancel_url_alone_finds_the_call(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(
            answered(poll("cancel_job", request_id=None, cancel_url=CANCEL_URL), {})
        )

        assert entry_at(ledger.path).state == "cancelled"


class TestFromGuardToResult:
    def test_a_job_goes_from_the_guard_to_its_files(
        self,
        guard: PreGuard,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
    ) -> None:
        put_rows(budget_row(50.0))
        call = video_call()
        verdict = guard.judge(call)

        recorder.record_result(answered(call, submit_reply(status="IN_QUEUE")))
        recorder.record_result(answered(poll("check_job", "toolu_2"), status_reply("IN_PROGRESS")))
        recorder.record_result(answered(poll("check_job", "toolu_3"), status_reply("COMPLETED")))
        recorder.record_result(answered(poll("get_job_result", "toolu_4"), clip_result()))

        entry = entry_at(ledger.path)
        assert verdict.decision == "allow"
        assert kinds(ledger.path) == [
            "budget",
            "reserved",
            "pending",
            "status",
            "status",
            "completed",
            "completed",
        ]
        assert (entry.state, entry.late) == ("completed", False)
        assert entry.urls == (OutputUrl("video.url", CLIP_URL),)
        assert charge_of(entry) == 2.1

    def test_a_job_whose_submit_answer_was_lost_is_found_again_by_a_poll(
        self,
        guard: PreGuard,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
    ) -> None:
        put_rows(budget_row(50.0))
        guard.judge(video_call())

        recorder.record_result(
            answered(poll("check_job", status_url=STATUS_URL), status_reply("COMPLETED"))
        )
        recorder.record_result(answered(poll("get_job_result", "toolu_3"), clip_result()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.request_id) == ("completed", REQUEST_ID)
        assert entry.urls == (OutputUrl("video.url", CLIP_URL),)
