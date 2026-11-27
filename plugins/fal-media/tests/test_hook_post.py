"""The Post hook for the tools that spend money: what a submit or a run answered, per call."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

import pytest
from fal_hook_docs import VIDEO, speech_call, tool_call, video_call
from fal_ledger_docs import PutRaw, PutRows, entry_of, rows_of
from fal_post_docs import (
    OTHER_REQUEST_ID,
    REQUEST_ID,
    SECRET_PROMPT,
    VOICE_URL,
    after,
    answered,
    as_blocks,
    as_plain,
    as_string,
    as_structured,
    done_reply,
    entry_at,
    held,
    held_speech,
    kinds,
    policy_error,
    queue_links,
    recorded_response,
    rows_like,
    submit_reply,
    voice_result,
)
from falkit import hook_post
from falkit.billable_request import read_request
from falkit.hook_post import PostRecorder
from falkit.ledger import Ledger
from falkit.ledger_entry import OutputUrl
from falkit.ledger_events import InvalidEventError
from falkit.ledger_file import LockTimeoutError
from falkit.ledger_money import charge_of

SHAPES = [as_blocks, as_string, as_structured, as_plain]
FREE_AND_OTHER_TOOLS = [
    "search_models",
    "get_model_schema",
    "get_pricing",
    "search_docs",
    "recommend_model",
    "upload_file",
    "select_account",
    "wait_for_jobs",
    "a_new_tool",
]


def too_long(row: object) -> str:
    raise InvalidEventError("the line is longer than a ledger line may be")


class TestSubmitAnswer:
    def test_the_job_links_of_the_answer_are_filed_under_the_reservation(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), submit_reply()))

        entry = entry_at(ledger.path)
        links = queue_links()
        assert kinds(ledger.path) == ["reserved", "pending"]
        assert entry.state == "pending"
        assert (entry.request_id, entry.status_url) == (REQUEST_ID, links["status_url"])
        assert (entry.response_url, entry.cancel_url) == (
            links["response_url"],
            links["cancel_url"],
        )

    @pytest.mark.parametrize("shape", SHAPES, ids=lambda shape: shape.__name__)
    def test_every_shape_in_which_the_answer_can_arrive_is_read(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        shape: Callable[[object], object],
    ) -> None:
        put_rows(held())

        recorder.record_result(after(video_call(), shape(submit_reply())))

        assert entry_at(ledger.path).request_id == REQUEST_ID

    @pytest.mark.parametrize(
        ("name", "request_id", "status_url"),
        [
            ("post_text_blocks.json", "req-0001", "https://example.invalid/status/1"),
            ("post_structured_string.json", "req-0002", "https://example.invalid/status/2"),
        ],
    )
    def test_the_answers_recorded_from_claude_code_are_read(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        name: str,
        request_id: str,
        status_url: str,
    ) -> None:
        put_rows(held())

        recorder.record_result(after(video_call(), recorded_response(name)))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.request_id, entry.status_url) == (
            "pending",
            request_id,
            status_url,
        )

    def test_what_the_user_typed_is_in_no_row_although_the_server_echoes_it(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), submit_reply(status="IN_QUEUE")))

        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_a_billable_row_carries_no_via_because_the_call_is_its_own_source(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), submit_reply(status="IN_QUEUE")))

        rows = rows_like(ledger.path, "pending") + rows_like(ledger.path, "status")
        assert [("via" in row.fields) for row in rows] == [False, False]

    def test_a_status_in_the_answer_is_recorded_once_in_lower_case(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()

        recorder.record_result(answered(call, submit_reply(status="IN_QUEUE")))
        recorder.record_result(answered(call, submit_reply(status="in_queue")))

        assert kinds(ledger.path) == ["reserved", "pending", "status"]
        assert entry_at(ledger.path).last_status == "in_queue"

    def test_the_same_answer_twice_adds_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()
        recorder.record_result(answered(call, submit_reply()))
        before = ledger.path.read_bytes()

        recorder.record_result(answered(call, submit_reply()))

        assert ledger.path.read_bytes() == before

    def test_a_link_that_comes_later_is_added_and_the_ones_known_are_kept(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()
        recorder.record_result(answered(call, {"request_id": REQUEST_ID}))

        recorder.record_result(answered(call, submit_reply(request_id=OTHER_REQUEST_ID)))

        entry = entry_at(ledger.path)
        [first, second] = rows_like(ledger.path, "pending")
        assert entry.request_id == REQUEST_ID
        assert entry.status_url == queue_links(OTHER_REQUEST_ID)["status_url"]
        assert "request_id" not in second.fields
        assert first.fields["request_id"] == REQUEST_ID

    def test_a_unreadable_link_is_left_out_and_the_good_ones_are_kept(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        reply = submit_reply(status_url="javascript:alert(1)", cancel_url=5)

        recorder.record_result(answered(video_call(), reply))

        entry = entry_at(ledger.path)
        assert (entry.status_url, entry.cancel_url) == (None, None)
        assert entry.response_url == queue_links()["response_url"]


class TestNothingToFile:
    def test_text_that_is_no_json_is_kept_as_a_note_and_the_reservation_stays(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(
            after(video_call(), [{"type": "text", "text": "Job queued, check back later"}])
        )

        [note] = rows_like(ledger.path, "note")
        assert note.fields["topic"] == "unparsed"
        assert note.fields["text"] == "Job queued, check back later"
        assert (note.fields["tool"], note.fields["entry"]) == ("submit_job", "toolu_1")
        assert entry_at(ledger.path).state == "reserved"

    def test_a_readable_answer_that_names_nothing_is_noted_as_it_came(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), {"seed": 1}))

        [note] = rows_like(ledger.path, "note")
        assert note.fields["text"] == '{"seed":1}'

    @pytest.mark.parametrize("response", [None, [], "", 5])
    def test_an_empty_answer_is_noted_as_empty(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, response: object
    ) -> None:
        put_rows(held())

        recorder.record_result(after(video_call(), response))

        [note] = rows_like(ledger.path, "note")
        assert note.fields["text"] == "(empty)"

    def test_the_raw_text_is_masked_and_cut_before_it_is_kept(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        secret = "abcd1234efgh5678"
        raw = f"Queued. Authorization: Key {secret} " + "word " * 2000

        recorder.record_result(after(video_call(), [{"type": "text", "text": raw}]))

        [note] = rows_like(ledger.path, "note")
        text = str(note.fields["text"])
        assert secret not in text
        assert text.startswith("Queued. Authorization: Key ***")
        assert len(text) == 4000
        assert text.endswith("...")


class TestSyncAnswer:
    def test_a_run_that_finished_within_the_call_is_completed_with_its_files(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply()))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "completed"]
        assert entry.state == "completed"
        assert entry.urls == (OutputUrl("result.audio.url", VOICE_URL),)

    def test_the_stored_body_is_the_answer_without_the_recipe(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply()))

        [row] = rows_like(ledger.path, "completed")
        assert json.loads(str(row.fields["body"])) == {
            "status": "completed",
            "result": voice_result(),
        }
        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_an_answer_that_is_only_files_is_a_finished_job_too(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), voice_result()))

        assert entry_at(ledger.path).state == "completed"

    def test_an_answer_with_files_and_a_status_url_is_a_job_still_to_come(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        body = {**voice_result(), **queue_links()}

        recorder.record_result(answered(speech_call(), body))

        assert kinds(ledger.path) == ["reserved", "pending"]

    def test_a_run_that_outlasts_the_call_answers_like_a_submit(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), submit_reply(status="processing")))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending", "status"]
        assert (entry.state, entry.last_status) == ("pending", "processing")

    def test_a_completed_answer_without_files_still_completes_the_call(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply({"text": "hello"})))

        [row] = rows_like(ledger.path, "completed")
        assert entry_at(ledger.path).state == "completed"
        assert "urls" not in row.fields

    def test_a_second_delivery_of_the_finished_answer_adds_nothing(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        call = speech_call()
        recorder.record_result(answered(call, done_reply()))
        before = ledger.path.read_bytes()

        recorder.record_result(answered(call, done_reply()))

        assert ledger.path.read_bytes() == before

    def test_the_charge_stays_the_worst_case_until_a_price_is_known(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply()))

        assert charge_of(entry_at(ledger.path)) == 0.105


class TestLargeAnswers:
    def test_a_body_longer_than_the_limit_is_cut(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply({"text": "word " * 3000})))

        [row] = rows_like(ledger.path, "completed")
        body = str(row.fields["body"])
        assert len(body) == 8000
        assert body.endswith("...")

    def test_no_more_urls_than_a_row_may_hold_are_stored(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        files = [{"url": f"https://v3.fal.media/files/{n}.mp3"} for n in range(150)]

        recorder.record_result(answered(speech_call(), done_reply({"files": files})))

        assert len(entry_at(ledger.path).urls) == 100

    def test_urls_that_do_not_fit_a_line_are_shortened_and_the_row_is_still_written(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        quoted = [{"url": "https://example.com/" + '"' * 2000 + str(n)} for n in range(100)]

        recorder.record_result(answered(speech_call(), done_reply({"files": quoted})))

        entry = entry_at(ledger.path)
        [row] = rows_like(ledger.path, "completed")
        assert entry.state == "completed"
        assert 0 < len(entry.urls) < 100
        assert "body" not in row.fields
        assert len(rows_of(ledger.path)) == 2

    def test_a_row_that_cannot_be_cut_to_fit_is_an_error_and_not_an_endless_cut(
        self,
        recorder: PostRecorder,
        put_rows: PutRows,
        ledger: Ledger,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        put_rows(held_speech())
        monkeypatch.setattr(hook_post, "encode_event", too_long)
        files = [{"url": f"https://example.com/{n}"} for n in range(5)]

        with pytest.raises(InvalidEventError):
            recorder.record_result(answered(speech_call(), done_reply({"files": files})))

        assert kinds(ledger.path) == ["reserved"]

    def test_a_path_with_letters_outside_ascii_is_stored_whole(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        path = "\N{CYRILLIC SMALL LETTER YA}\N{CYRILLIC SMALL LETTER YA}"
        body = done_reply({path: {"url": VOICE_URL}})

        recorder.record_result(answered(speech_call(), body))

        assert entry_at(ledger.path).urls == (OutputUrl(f"result.{path}.url", VOICE_URL),)
        assert ledger.path.read_bytes().isascii()


class TestErrorsInAnswers:
    def test_a_completed_answer_that_carries_an_error_is_a_failure(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())

        recorder.record_result(answered(speech_call(), done_reply(error="the model fell over")))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "failed"]
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "failed",
            "unclassified",
            "call",
        )
        assert entry.error_message == "error: the model fell over"

    def test_a_refused_prompt_is_a_refusal_whose_text_leaves_the_prompt_out(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), policy_error()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_kind, entry.error_phase) == (
            "refused",
            "content_policy",
            "call",
        )
        assert entry.error_message == (
            "content_policy_violation at body.prompt: The content could not be processed"
        )
        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_the_same_error_delivered_twice_is_recorded_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()
        recorder.record_result(answered(call, policy_error()))
        recorder.record_result(answered(call, policy_error()))

        assert kinds(ledger.path) == ["reserved", "refused"]

    def test_an_error_does_not_undo_a_result_that_is_already_stored(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held_speech())
        call = speech_call()
        recorder.record_result(answered(call, done_reply()))

        recorder.record_result(answered(call, {"error": "late noise"}))

        assert kinds(ledger.path) == ["reserved", "completed"]


class TestLateReservation:
    def test_a_call_the_guard_only_asked_about_is_reserved_when_its_answer_comes(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_result(answered(video_call(), submit_reply()))

        entry = entry_at(ledger.path)
        assert kinds(ledger.path) == ["reserved", "pending"]
        assert (entry.late, entry.tool, entry.endpoint) == (True, "submit_job", VIDEO)
        assert (entry.cwd, entry.session) == ("/home/user/project", "sess-1")
        assert charge_of(entry) == 2.1

    def test_a_late_reservation_holds_the_hash_of_the_input_and_not_the_input(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = video_call(prompt=SECRET_PROMPT)

        recorder.record_result(answered(call, submit_reply()))

        [row] = rows_like(ledger.path, "reserved")
        assert row.fields["input_sha256"] == read_request(call.tool_input).input_sha256
        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_a_synchronous_run_is_reserved_late_at_its_own_worst_case(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        recorder.record_result(answered(speech_call(), done_reply()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.usd_reserved, entry.late) == ("completed", 0.105, True)

    def test_a_call_with_a_price_nobody_knows_is_held_at_zero_and_noted(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = tool_call("submit_job", {"endpoint_id": "other/unknown", "input": {"prompt": "x"}})

        recorder.record_result(answered(call, submit_reply(endpoint="other/unknown")))

        [note] = rows_like(ledger.path, "note")
        assert kinds(ledger.path) == ["note", "reserved", "pending"]
        assert note.fields["topic"] == "late_unpriced"
        assert (note.fields["tool"], note.fields["tool_use_id"]) == ("submit_job", call.tool_use_id)
        assert entry_at(ledger.path).usd_reserved == 0.0

    def test_a_call_whose_input_cannot_be_read_is_noted_and_not_reserved(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = tool_call("submit_job", {"input": {"prompt": "x"}})

        recorder.record_result(answered(call, submit_reply()))

        [note] = rows_like(ledger.path, "note")
        assert kinds(ledger.path) == ["note"]
        assert note.fields["topic"] == "late_unreadable"
        assert (note.fields["tool"], note.fields["tool_use_id"]) == ("submit_job", call.tool_use_id)
        assert str(note.fields["text"]).startswith("submit_job ran without a reservation")

    def test_a_second_answer_finds_the_late_reservation_and_does_not_make_another(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = video_call()
        recorder.record_result(answered(call, submit_reply()))

        recorder.record_result(answered(call, submit_reply(status="IN_QUEUE")))

        assert kinds(ledger.path) == ["reserved", "pending", "status"]


class TestIgnoredCalls:
    @pytest.mark.parametrize("name", FREE_AND_OTHER_TOOLS)
    def test_a_tool_that_spends_nothing_leaves_the_ledger_alone(
        self, recorder: PostRecorder, ledger: Ledger, name: str
    ) -> None:
        recorder.record_result(answered(tool_call(name), {"request_id": REQUEST_ID}))

        assert not ledger.path.exists()

    def test_a_tool_of_another_server_leaves_the_ledger_alone(
        self, recorder: PostRecorder, ledger: Ledger
    ) -> None:
        call = tool_call("run_model", {"endpoint_id": VIDEO, "input": {}})
        other = type(call)("mcp__github__create_issue", "toolu_9", call.tool_input)

        recorder.record_result(answered(other, submit_reply()))

        assert not ledger.path.exists()


class TestStorage:
    def test_a_lock_that_cannot_be_taken_is_raised_and_not_hidden(
        self, locked_out_recorder: PostRecorder
    ) -> None:
        with pytest.raises(LockTimeoutError, match=r"held by another process"):
            locked_out_recorder.record_result(answered(video_call(), submit_reply()))

    def test_a_damaged_line_in_the_ledger_does_not_stop_the_recording(
        self, recorder: PostRecorder, put_raw: PutRaw, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        put_raw(b"garbage\n")

        recorder.record_result(answered(video_call(), submit_reply()))

        state = ledger.snapshot()
        assert entry_of(state).request_id == REQUEST_ID
        assert state.damaged


class TestLogging:
    def test_a_late_reservation_is_logged_as_a_warning(
        self, recorder: PostRecorder, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.hook_post")

        recorder.record_result(answered(video_call(), submit_reply()))

        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert warnings == [f"submit_job on {VIDEO} had no reservation; reserved 2.1 late"]

    def test_a_tool_that_is_not_recorded_is_logged_at_debug_level_only(
        self, recorder: PostRecorder, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.hook_post")

        recorder.record_result(answered(tool_call("search_models"), {}))

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.DEBUG, "nothing to record for mcp__plugin_fal-media_fal__search_models")
        ]

    def test_a_finished_job_is_logged_with_the_number_of_files(
        self, recorder: PostRecorder, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(held_speech())
        caplog.set_level(logging.INFO, logger="falkit.hook_post")

        recorder.record_result(answered(speech_call(), done_reply()))

        assert [r.getMessage() for r in caplog.records] == [
            "toolu_1 completed with 1 output url(s)"
        ]
