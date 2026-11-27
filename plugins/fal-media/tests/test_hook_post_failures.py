"""The Post hook for failed calls: the error kind, the row it makes, and what the call costs."""

from __future__ import annotations

import json
import logging

import pytest
from fal_hook_docs import real_payload, speech_call, tool_call, video_call
from fal_ledger_docs import PutRows, event
from fal_post_docs import (
    REQUEST_ID,
    answered,
    entry_at,
    failed,
    held,
    held_speech,
    kinds,
    policy_error,
    poll,
    queued,
    rows_like,
    status_reply,
    submit_reply,
)
from falkit.hook_post import PostRecorder
from falkit.ledger import Ledger
from falkit.ledger_money import charge_of

# (text of the error, row it makes, error kind, dollars the call still costs)
SUBMIT_FAILURES = [
    ("401 Unauthorized", "failed", "auth", 0.0),
    ("403 Forbidden", "failed", "auth", 0.0),
    ("account locked: exhausted balance", "failed", "lock", 0.0),
    ("422 validation error", "failed", "validation", 0.0),
    ("500 Internal Server Error", "failed", "server", 0.0),
    ("no_media_generated", "failed", "no_media_generated", 0.0),
    ("Request timed out", "failed", "timeout", 2.1),
    ("something nobody has seen", "failed", "unclassified", 2.1),
    ("422 content_policy_violation", "refused", "content_policy", 0.0),
    ("model_moderated", "refused", "model_moderated", 0.0),
]
RUN_FAILURES = [
    ("422 validation error", "failed", "validation", 0.0),
    ("500 Internal Server Error", "failed", "server", 0.105),
    ("401 Unauthorized", "failed", "auth", 0.105),
    ("Request timed out", "failed", "timeout", 0.105),
    ("something nobody has seen", "failed", "unclassified", 0.105),
    ("422 content_policy_violation", "refused", "content_policy", 0.105),
]
# What a failed poll says about the job, and what it says only about the moment.
POLL_ABOUT_THE_JOB = [
    ("401 Unauthorized", "failed", "auth"),
    ("account locked", "failed", "lock"),
    ("no_media_generated", "failed", "no_media_generated"),
    ("422 content_policy_violation", "refused", "content_policy"),
    ("model_moderated", "refused", "model_moderated"),
]
POLL_ABOUT_THE_MOMENT = [
    ("502 Bad Gateway", "server"),
    ("500 Internal Server Error", "server"),
    ("Request timed out", "timeout"),
    ("404 Request not found", "validation"),
    ("422 validation error", "validation"),
    ("something nobody has seen", "unclassified"),
]
POLL_TOOLS = ["check_job", "get_job_result"]
UNKNOWN_TEXT = "something nobody has seen"


def fail_polls(recorder: PostRecorder, tool: str, error: str, times: int) -> None:
    """The one queued job polled `times` times, every poll reporting the same error."""
    for number in range(times):
        recorder.record_failure(failed(poll(tool, f"toolu_p{number}"), error))


def fail_jobs(recorder: PostRecorder, tool: str, error: str, times: int) -> None:
    """`times` queued jobs (`req-1`...), each polled once and each poll reporting the error."""
    for number in range(1, times + 1):
        call = poll(tool, f"toolu_p{number}", request_id=f"req-{number}")
        recorder.record_failure(failed(call, error))


class TestFailedSubmit:
    @pytest.mark.parametrize(("error", "row", "kind", "charge"), SUBMIT_FAILURES)
    def test_a_failed_submit_is_filed_by_the_kind_of_its_error_and_priced_by_it(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        error: str,
        row: str,
        kind: str,
        charge: float,
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), error))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", row]
        assert (entry.state, entry.error_kind, entry.error_phase) == (row, kind, "call")
        assert charge_of(entry) == charge

    @pytest.mark.parametrize(("error", "row", "kind", "charge"), RUN_FAILURES)
    def test_a_run_that_failed_is_free_only_when_the_request_itself_was_bad(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        error: str,
        row: str,
        kind: str,
        charge: float,
    ) -> None:
        put_rows(held_speech())

        recorder.record_failure(failed(speech_call(), error))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind) == (row, kind)
        assert charge_of(entry) == charge

    def test_the_row_carries_the_kind_and_the_message_and_no_via(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), "401 Unauthorized"))

        [row] = rows_like(ledger.path, "failed")
        assert row.fields["phase"] == "call"
        assert row.fields["error"] == {"kind": "auth", "message_redacted": "401 Unauthorized"}
        assert "via" not in row.fields

    def test_the_error_text_of_a_recorded_claude_code_frame_is_a_refusal(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        error = json.loads(real_payload("failure_text_error.json"))["error"]

        recorder.record_failure(failed(video_call(), error))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind) == ("refused", "content_policy")
        assert entry.error_message == "upstream exploded: 422 content_policy_violation"

    def test_a_text_with_a_key_and_a_url_query_is_kept_without_either(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        error = (
            "401 Unauthorized: Key abcd1234efgh5678 at https://api.example.com/x?api_key=zz9988zz"
        )

        recorder.record_failure(failed(video_call(), error))

        text = ledger.path.read_text(encoding="utf-8")
        assert "abcd1234efgh5678" not in text
        assert "zz9988zz" not in text
        assert entry_at(ledger.path).error_message == (
            "401 Unauthorized: Key *** at https://api.example.com/x"
        )

    def test_a_long_text_is_cut_to_one_line_of_the_limit(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), "500 error\n" + "word " * 1000))

        message = entry_at(ledger.path).error_message or ""
        assert len(message) == 240
        assert "\n" not in message
        assert message.endswith("...")

    @pytest.mark.parametrize("error", [None, "", "   "])
    def test_a_failure_without_a_text_is_unclassified_and_says_so(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, error: str | None
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), error))

        entry = entry_at(ledger.path)
        assert (entry.error_kind, entry.error_message) == ("unclassified", "no error text")


class TestInterrupts:
    @pytest.mark.parametrize("tool", ["submit_job", "run_model"])
    def test_an_interrupted_call_stays_open_like_a_timeout(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, tool: str
    ) -> None:
        put_rows(held(tool=tool))

        recorder.record_failure(failed(video_call(tool), "Tool call was interrupted", True))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind) == ("failed", "timeout")
        assert entry.error_message == "interrupted: Tool call was interrupted"
        assert charge_of(entry) == 2.1

    def test_the_text_of_an_interrupt_is_masked_like_any_other(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), "cancelled with Key abcd1234efgh5678", True))

        assert entry_at(ledger.path).error_message == "interrupted: cancelled with Key ***"
        assert "abcd1234efgh5678" not in ledger.path.read_text(encoding="utf-8")

    def test_an_interrupt_without_a_text_still_says_it_was_one(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), None, True))

        assert entry_at(ledger.path).error_message == "interrupted: no error text"


class TestRepeatsAndOrder:
    def test_the_same_failure_twice_is_recorded_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()

        recorder.record_failure(failed(call, "401 Unauthorized"))
        recorder.record_failure(failed(call, "401 Unauthorized"))

        assert kinds(ledger.path) == ["reserved", "failed"]

    def test_a_different_failure_of_the_same_call_is_recorded_as_the_new_truth(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()

        recorder.record_failure(failed(call, "500 Internal Server Error"))
        recorder.record_failure(failed(call, "Request timed out"))

        assert kinds(ledger.path) == ["reserved", "failed", "failed"]
        assert entry_at(ledger.path).error_kind == "timeout"

    def test_a_failure_does_not_undo_a_result_that_is_stored(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held(), event("completed", 120.0, tool_use_id="toolu_1"))

        recorder.record_failure(failed(video_call(), "500 Internal Server Error"))

        assert kinds(ledger.path) == ["reserved", "completed"]

    def test_a_failure_of_a_call_that_was_never_reserved_is_reserved_late_first(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_failure(failed(speech_call(), "500 Internal Server Error"))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "failed"]
        assert (entry.late, entry.state) == (True, "failed")
        assert charge_of(entry) == 0.105

    def test_a_failure_of_a_call_with_unreadable_input_is_only_noted(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = tool_call("submit_job", {"endpoint_id": 5})

        recorder.record_failure(failed(call, "500 Internal Server Error"))

        assert kinds(ledger.path) == ["note"]

    def test_a_tool_that_spends_nothing_is_not_recorded_when_it_fails(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_failure(failed(tool_call("search_models"), "500 Internal Server Error"))

        assert not ledger.path.exists()


class TestBreaker:
    def test_three_failures_of_the_kinds_that_repeat_trip_the_breaker(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held("toolu_1"), held("toolu_2"), held("toolu_3"))

        recorder.record_failure(failed(video_call(tool_use_id="toolu_1"), "401 Unauthorized"))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_2"), "something odd"))
        assert not ledger.snapshot().breaker_tripped
        recorder.record_failure(failed(video_call(tool_use_id="toolu_3"), "account locked"))

        assert ledger.snapshot().breaker_tripped

    def test_server_errors_do_not_trip_it_however_many_there_are(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held("toolu_1"), held("toolu_2"), held("toolu_3"), held("toolu_4"))

        recorder.record_failure(failed(video_call(tool_use_id="toolu_1"), "500 error"))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_2"), "502 bad gateway"))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_3"), "Request timed out"))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_4"), "422 validation"))

        assert not ledger.snapshot().breaker_tripped

    def test_a_good_answer_between_failures_starts_the_count_again(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held("toolu_1"), held("toolu_2"), held("toolu_3"), held("toolu_4"))

        recorder.record_failure(failed(video_call(tool_use_id="toolu_1"), "401 Unauthorized"))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_2"), "401 Unauthorized"))
        recorder.record_result(answered(video_call(tool_use_id="toolu_3"), submit_reply()))
        recorder.record_failure(failed(video_call(tool_use_id="toolu_4"), "401 Unauthorized"))

        assert not ledger.snapshot().breaker_tripped
        assert ledger.snapshot().breaker_streak == 1

    def test_unknown_errors_of_a_run_trip_it_like_those_of_a_submit(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*[held_speech(f"toolu_{n}") for n in (1, 2, 3)])

        recorder.record_failure(failed(speech_call(tool_use_id="toolu_1"), UNKNOWN_TEXT))
        recorder.record_failure(failed(speech_call(tool_use_id="toolu_2"), UNKNOWN_TEXT))
        assert not ledger.snapshot().breaker_tripped
        recorder.record_failure(failed(speech_call(tool_use_id="toolu_3"), UNKNOWN_TEXT))

        assert ledger.snapshot().breaker_tripped


class TestPollErrorsAndTheBreaker:
    @pytest.mark.parametrize("tool", POLL_TOOLS)
    def test_unknown_errors_of_polls_never_trip_it_however_many_there_are(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, tool: str
    ) -> None:
        put_rows(*queued())

        fail_polls(recorder, tool, UNKNOWN_TEXT, times=4)

        assert kinds(ledger.path) == ["reserved", "pending", "note", "note", "note", "note"]
        assert ledger.snapshot().breaker_streak == 0

    def test_an_unknown_error_of_a_poll_between_two_strikes_counts_for_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued("toolu_p"), held("toolu_1"), held("toolu_2"), held("toolu_3"))

        recorder.record_failure(failed(video_call(tool_use_id="toolu_1"), "401 Unauthorized"))
        fail_polls(recorder, "check_job", UNKNOWN_TEXT, times=1)
        assert ledger.snapshot().breaker_streak == 1
        recorder.record_failure(failed(video_call(tool_use_id="toolu_2"), "account locked"))
        assert not ledger.snapshot().breaker_tripped
        recorder.record_failure(failed(video_call(tool_use_id="toolu_3"), "401 Unauthorized"))

        assert ledger.snapshot().breaker_tripped

    @pytest.mark.parametrize("tool", POLL_TOOLS)
    @pytest.mark.parametrize("error", ["401 Unauthorized", "account locked"])
    def test_errors_of_polls_that_name_the_key_or_the_account_still_trip_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, tool: str, error: str
    ) -> None:
        put_rows(*[row for n in (1, 2, 3) for row in queued(f"toolu_{n}", f"req-{n}")])

        fail_jobs(recorder, tool, error, times=3)

        assert ledger.snapshot().breaker_tripped
        assert kinds(ledger.path).count("failed") == 3


class TestFailedCancel:
    @pytest.mark.parametrize(
        "error", [UNKNOWN_TEXT, "401 Unauthorized", "account locked", "Request timed out"]
    )
    def test_a_cancel_that_failed_is_a_note_whatever_the_text_and_never_a_strike(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, error: str
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll("cancel_job"), error))

        [note] = rows_like(ledger.path, "note")
        assert kinds(ledger.path) == ["reserved", "pending", "note"]
        assert note.fields["topic"] == "cancel_error"
        assert entry_at(ledger.path).state == "pending"
        assert ledger.snapshot().breaker_streak == 0


class TestFailedPoll:
    @pytest.mark.parametrize("tool", POLL_TOOLS)
    @pytest.mark.parametrize(("error", "row", "kind"), POLL_ABOUT_THE_JOB)
    def test_a_poll_failure_that_tells_of_the_job_is_filed_and_the_job_still_costs(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        tool: str,
        error: str,
        row: str,
        kind: str,
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll(tool, "toolu_2"), error))

        [made] = rows_like(ledger.path, row)
        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind, entry.error_phase) == (row, kind, "result")
        assert made.fields["via"] == "toolu_2"
        assert charge_of(entry) == 2.1

    @pytest.mark.parametrize("tool", POLL_TOOLS)
    @pytest.mark.parametrize(("error", "kind"), POLL_ABOUT_THE_MOMENT)
    def test_a_poll_failure_that_tells_only_of_the_moment_is_a_note(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        tool: str,
        error: str,
        kind: str,
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll(tool), error))

        [note] = rows_like(ledger.path, "note")
        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending", "note"]
        assert note.fields["topic"] == "poll_error"
        assert str(note.fields["text"]).startswith(f"{tool}: {kind}: ")
        assert note.fields["entry"] == "toolu_1"
        assert (entry.state, entry.error_kind, entry.error_phase) == ("pending", None, None)
        assert charge_of(entry) == 2.1

    def test_a_job_whose_poll_failed_can_still_complete(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        recorder.record_failure(failed(poll("check_job", "toolu_2"), "401 Unauthorized"))

        recorder.record_result(answered(poll("check_job", "toolu_3"), status_reply("COMPLETED")))

        assert entry_at(ledger.path).state == "completed"

    def test_a_poll_failure_does_not_undo_a_result(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued(), event("completed", 120.0, tool_use_id="toolu_1"))

        recorder.record_failure(failed(poll("get_job_result"), "401 Unauthorized"))

        assert kinds(ledger.path) == ["reserved", "pending", "completed"]

    def test_the_same_failure_of_a_poll_twice_is_recorded_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        recorder.record_failure(failed(poll("get_job_result"), "401 Unauthorized"))
        before = ledger.path.read_bytes()

        recorder.record_failure(failed(poll("get_job_result", "toolu_3"), "401 Unauthorized"))

        assert ledger.path.read_bytes() == before

    @pytest.mark.parametrize("tool", POLL_TOOLS)
    def test_an_error_with_no_status_of_the_job_is_a_note_and_the_job_stays_open(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, tool: str
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll(tool, "toolu_2"), {"error": "the model fell over"}))

        [note] = rows_like(ledger.path, "note")
        assert kinds(ledger.path) == ["reserved", "pending", "note"]
        assert note.fields["text"] == f"{tool}: unclassified: error: the model fell over"
        assert entry_at(ledger.path).state == "pending"
        assert ledger.snapshot().breaker_streak == 0

    @pytest.mark.parametrize("tool", POLL_TOOLS)
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(status_reply("FAILED"), id="a bare failed status"),
            pytest.param(
                {
                    "status": "FAILED",
                    "error": "audio_duration_too_short",
                    "detail": "Minimum 2.0 s",
                },
                id="a failed status with the model's reason",
            ),
            pytest.param(
                {"status": "COMPLETED", "error": "no media was generated"},
                id="a completed job that carries an error",
            ),
        ],
    )
    def test_a_status_that_says_the_job_ended_badly_files_it_and_frees_the_request(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        tool: str,
        body: dict[str, object],
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll(tool, "toolu_2"), body))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_phase) == ("failed", "result")
        assert rows_like(ledger.path, "note") == []
        assert not entry.in_flight

    def test_the_recorded_rejection_of_a_completed_job_files_it_failed_and_frees_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        # check_job of the user-scope fal server on 2026-11-14: COMPLETED, an error, no error_type.
        put_rows(*queued())
        body = json.loads(real_payload("check_job_rejected.json"))

        recorder.record_result(answered(poll("check_job", "toolu_2"), body))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "failed",
            "validation",
            "result",
        )
        assert rows_like(ledger.path, "note") == []
        assert not entry.in_flight

    def test_an_answer_that_names_a_refusal_still_ends_the_job(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("get_job_result", "toolu_2"), policy_error()))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending", "refused"]
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "refused",
            "content_policy",
            "result",
        )

    def test_a_poll_for_a_job_nobody_knows_that_fails_is_ignored(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_failure(
            failed(poll("check_job", request_id=REQUEST_ID), "401 Unauthorized")
        )

        assert not ledger.path.exists()

    def test_a_failure_of_a_poll_is_never_adopted_by_a_reservation(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(poll("check_job"), "401 Unauthorized"))

        assert kinds(ledger.path) == ["reserved"]

    def test_an_interrupted_poll_is_a_note_about_the_moment(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll("check_job"), "Tool call was interrupted", True))

        [note] = rows_like(ledger.path, "note")
        assert str(note.fields["text"]).startswith("check_job: timeout: interrupted:")


class TestLogging:
    def test_a_filed_failure_is_logged_as_a_warning_with_the_kind(
        self, recorder: PostRecorder, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(held())
        caplog.set_level(logging.INFO, logger="falkit.hook_post")

        recorder.record_failure(failed(video_call(), "401 Unauthorized"))

        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert warnings == ["submit_job on toolu_1 ended in auth"]
