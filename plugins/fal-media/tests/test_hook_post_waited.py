"""The Post hook reads what `wait_for_jobs` hands back and files each finished job like a poll."""

from __future__ import annotations

import json
import logging

import pytest
from fal_fetch_docs import FakePricer
from fal_hook_docs import PAYLOADS, SPEECH, VIDEO, tool_call, video_call
from fal_ledger_docs import PutRows, budget_row, event, reserved
from fal_post_docs import (
    OTHER_REQUEST_ID,
    REQUEST_ID,
    VOICE_URL,
    after,
    answered,
    as_string,
    as_structured,
    entry_at,
    failed,
    held,
    kinds,
    policy_error,
    poll,
    queued,
    rows_like,
    submit_reply,
    waited_job,
    waited_reply,
)
from falkit.fetch_record import FetchRecorder
from falkit.hook_io import ToolCall
from falkit.hook_post import PostRecorder
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_entry import OutputUrl
from falkit.ledger_events import Event
from falkit.settle import Settlement

VOICE_DESIGN = "fal-ai/qwen-3-tts/voice-design/1.7b"
MUSIC = "elevenlabs/music/v2.5"
WAIT_ID = "toolu_wait"


def waiting() -> ToolCall:
    """The call of `wait_for_jobs` on one job."""
    return tool_call("wait_for_jobs", {"jobs": [{"request_id": REQUEST_ID}]}, WAIT_ID)


def recorded_reply() -> dict[str, object]:
    """A reply of the live server, one completed voice-design job (ids and urls replaced)."""
    reply: dict[str, object] = json.loads(
        (PAYLOADS / "wait_for_jobs_resolved.json").read_text(encoding="utf-8")
    )
    return reply


def voice_job_rows(tool_use_id: str = "toolu_1", request_id: str = REQUEST_ID) -> list[Event]:
    """A voice-design run that was submitted and named its job, as the guard files it."""
    return [
        reserved(tool_use_id, 100.0, tool="submit_job", endpoint=VOICE_DESIGN, usd_reserved=0.4),
        event("pending", 101.0, tool_use_id=tool_use_id, request_id=request_id),
    ]


class TestFinishedJobs:
    def test_a_recorded_reply_completes_the_job_with_its_file(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*voice_job_rows())

        recorder.record_result(answered(waiting(), recorded_reply()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.has_result) == ("completed", True)
        assert entry.urls == (OutputUrl("result.audio.url", VOICE_URL),)
        assert kinds(ledger.path)[-1] == "completed"
        [row] = rows_like(ledger.path, "completed")
        assert row.fields["via"] == WAIT_ID

    @pytest.mark.parametrize("shape", [answered, lambda c, b: after(c, as_string(b))])
    def test_the_reply_is_read_in_every_shape_a_tool_answer_comes_in(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, shape: object
    ) -> None:
        put_rows(*voice_job_rows())

        recorder.record_result(shape(waiting(), recorded_reply()))  # type: ignore[operator]

        assert entry_at(ledger.path).state == "completed"

    def test_the_structured_form_of_the_reply_is_read_too(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*voice_job_rows())

        recorder.record_result(after(waiting(), as_structured(recorded_reply())))

        assert entry_at(ledger.path).state == "completed"

    def test_fetch_finds_the_result_by_the_request_id(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*voice_job_rows())
        recorder.record_result(answered(waiting(), recorded_reply()))

        plan = FetchRecorder(ledger, FakePricer(Settlement(None, "x"))).plan(REQUEST_ID)

        assert plan.links == (VOICE_URL,)

    def test_the_same_reply_twice_adds_nothing_the_second_time(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*voice_job_rows())
        recorder.record_result(answered(waiting(), recorded_reply()))
        before = ledger.path.read_bytes()

        recorder.record_result(answered(waiting(), recorded_reply()))

        assert ledger.path.read_bytes() == before

    def test_a_job_filed_by_wait_is_filed_the_same_as_by_get_job_result(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued("toolu_1", REQUEST_ID), *queued("toolu_2", OTHER_REQUEST_ID))
        job = waited_job()
        body = job["result"]

        recorder.record_result(answered(waiting(), waited_reply(job)))
        recorder.record_result(
            answered(poll("get_job_result", "toolu_9", OTHER_REQUEST_ID), {"result": body})
        )

        first, second = entry_at(ledger.path), entry_at(ledger.path, "toolu_2")
        assert (first.state, first.urls) == (second.state, second.urls)
        assert first.urls == (OutputUrl("result.audio.url", VOICE_URL),)

    def test_a_retake_of_the_same_input_asks_once_the_wait_filed_the_result(
        self, guard: PreGuard, recorder: PostRecorder, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        assert guard.judge(video_call()).rule == "reserved"
        recorder.record_result(answered(video_call(), submit_reply()))
        assert guard.judge(video_call(tool_use_id="toolu_2")).rule == "duplicate_in_flight"

        recorder.record_result(answered(waiting(), waited_reply(waited_job())))

        verdict = guard.judge(video_call(tool_use_id="toolu_3"))
        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_finished")


class TestMixedGroups:
    def test_only_the_job_that_finished_changes(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        ids = ["req-a", "req-b", "req-c"]
        put_rows(*[row for n, r in enumerate(ids, 1) for row in queued(f"toolu_{n}", r)])
        before = ledger.path.read_bytes()
        reply = waited_reply(
            waited_job("in_progress", ids[0], VIDEO),
            waited_job("completed", ids[1], VIDEO),
            waited_job("in_queue", ids[2], VIDEO),
        )

        recorder.record_result(answered(waiting(), reply))

        assert [entry_at(ledger.path, f"toolu_{n}").state for n in (1, 2, 3)] == [
            "pending",
            "completed",
            "pending",
        ]
        assert ledger.path.read_bytes().startswith(before)

    def test_a_group_with_nothing_finished_leaves_the_ledger_alone(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()

        recorder.record_result(answered(waiting(), waited_reply(waited_job("in_progress"))))

        assert ledger.path.read_bytes() == before

    def test_a_terminal_job_with_no_result_files_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()
        job = waited_job("completed", has_result=False, result=None)

        recorder.record_result(answered(waiting(), waited_reply(job)))

        assert ledger.path.read_bytes() == before

    def test_a_refused_job_is_filed_as_a_refused_poll_would_file_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued("toolu_1", "req-a"), *queued("toolu_2", "req-b"))
        job = {**waited_job("failed", "req-a", VIDEO, terminal=True), **policy_error()}

        recorder.record_result(answered(waiting(), waited_reply(job)))
        recorder.record_result(answered(poll("check_job", "toolu_9", "req-b"), policy_error()))

        waited, polled = entry_at(ledger.path), entry_at(ledger.path, "toolu_2")
        assert (waited.state, waited.error_kind, waited.error_phase) == (
            "refused",
            "content_policy",
            "result",
        )
        assert (waited.state, waited.error_kind, waited.error_phase) == (
            polled.state,
            polled.error_kind,
            polled.error_phase,
        )

    @pytest.mark.parametrize(
        ("error", "kind"),
        [
            pytest.param("the generator crashed", "unclassified", id="a plain error"),
            pytest.param(
                "422 audio_duration_too_short: Minimum is 2.0 seconds",
                "validation",
                id="the model refused its input",
            ),
        ],
    )
    def test_a_job_that_ended_failed_is_filed_failed_and_no_longer_out(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, error: str, kind: str
    ) -> None:
        put_rows(*queued())
        job = waited_job("failed", terminal=True, error=error)

        recorder.record_result(answered(waiting(), waited_reply(job)))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind, entry.error_phase) == ("failed", kind, "result")
        assert rows_like(ledger.path, "note") == []

    def test_the_recorded_rejection_of_a_job_files_it_failed_and_frees_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        # wait_for_jobs of the user-scope fal server on 2026-11-14, on a music job fal refused.
        put_rows(reserved("toolu_1", 100.0, tool="submit_job", endpoint=MUSIC, usd_reserved=0.84))
        put_rows(event("pending", 101.0, tool_use_id="toolu_1", request_id=REQUEST_ID))
        reply = json.loads((PAYLOADS / "wait_for_jobs_rejected.json").read_text(encoding="utf-8"))

        recorder.record_result(answered(waiting(), reply))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "failed",
            "validation",
            "result",
        )
        assert rows_like(ledger.path, "note") == []
        assert not entry.in_flight

    def test_a_failed_job_that_is_not_terminal_changes_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()
        job = {**waited_job("failed", terminal=False), **policy_error()}

        recorder.record_result(answered(waiting(), waited_reply(job)))

        assert ledger.path.read_bytes() == before


class TestJobsTheLedgerCannotPlace:
    def test_a_job_the_ledger_does_not_know_is_logged_and_makes_no_entry(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()

        with caplog.at_level(logging.INFO):
            recorder.record_result(
                answered(waiting(), waited_reply(waited_job(request_id="req-unknown")))
            )

        assert ledger.path.read_bytes() == before
        assert any("req-unknown" in record.getMessage() for record in caplog.records)

    def test_a_job_that_names_another_endpoint_than_the_call_is_not_filed(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()

        with caplog.at_level(logging.WARNING):
            recorder.record_result(answered(waiting(), waited_reply(waited_job(endpoint=SPEECH))))

        assert ledger.path.read_bytes() == before
        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    def test_a_job_that_names_no_endpoint_is_not_filed(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()
        job = waited_job()
        del job["endpoint_id"]

        recorder.record_result(answered(waiting(), waited_reply(job)))

        assert ledger.path.read_bytes() == before

    def test_a_job_with_no_request_id_is_skipped_and_the_next_one_is_filed(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*queued())
        nameless = waited_job()
        del nameless["request_id"]

        with caplog.at_level(logging.WARNING):
            recorder.record_result(answered(waiting(), waited_reply(nameless, waited_job())))

        assert entry_at(ledger.path).state == "completed"
        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    @pytest.mark.parametrize("request_id", ["", "bad id", 5, ["a"], {"a": 1}])
    def test_a_job_whose_request_id_is_not_one_is_skipped(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, request_id: object
    ) -> None:
        put_rows(*queued())
        odd = waited_job(request_id=request_id)  # type: ignore[arg-type]

        recorder.record_result(answered(waiting(), waited_reply(odd, waited_job())))

        assert entry_at(ledger.path).state == "completed"

    def test_a_reservation_that_lost_its_id_is_not_adopted_by_a_wait(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        before = ledger.path.read_bytes()

        recorder.record_result(answered(waiting(), waited_reply(waited_job())))

        assert ledger.path.read_bytes() == before


class TestUnreadableReplies:
    @pytest.mark.parametrize(
        "response",
        [
            [{"type": "text", "text": "waiting timed out"}],
            "not json at all",
            {"jobs": "none"},
            {"jobs": {"a": 1}},
            {"status": "resolved"},
            [],
            None,
            42,
        ],
        ids=["text", "string", "jobs-text", "jobs-object", "no-jobs", "list", "none", "number"],
    )
    def test_a_reply_that_cannot_be_read_is_a_warning_and_changes_nothing(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        caplog: pytest.LogCaptureFixture,
        response: object,
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()

        with caplog.at_level(logging.WARNING):
            recorder.record_result(after(waiting(), response))

        assert ledger.path.read_bytes() == before
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_a_job_that_is_not_an_object_is_skipped_and_the_rest_is_filed(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        reply = waited_reply(waited_job())
        reply["jobs"] = ["junk", 7, None, *reply["jobs"]]  # type: ignore[misc]

        recorder.record_result(answered(waiting(), reply))

        assert entry_at(ledger.path).state == "completed"

    def test_a_wait_that_failed_as_a_tool_changes_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        before = ledger.path.read_bytes()

        recorder.record_failure(failed(waiting(), "timeout while waiting"))

        assert ledger.path.read_bytes() == before
