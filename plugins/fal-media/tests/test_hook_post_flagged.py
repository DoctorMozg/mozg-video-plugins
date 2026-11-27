"""The Post hook for a refusal: what fal says of the flagged input is filed, the echo is not."""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest
from fal_hook_docs import video_call
from fal_ledger_docs import PutRows, event
from fal_post_docs import (
    SECRET_PROMPT,
    answered,
    entry_at,
    failed,
    held,
    kinds,
    policy_error,
    poll,
    queued,
    rows_like,
)
from falkit.flagged import Flagged
from falkit.hook_post import PostRecorder
from falkit.ledger import Ledger

LOC = ("body", "image_urls", 1)
FLAGGED = Flagged(LOC, ("violence",))
LINE = "content_policy_violation at body.image_urls.1: The content could not be processed"
FILED = {
    "kind": "content_policy",
    "message_redacted": LINE,
    "loc": ["body", "image_urls", 1],
    "categories": ["violence"],
}


def refusal() -> dict[str, object]:
    return policy_error(loc=LOC, categories=["violence"])


def error_of(ledger: Ledger, kind: str = "refused") -> Mapping[str, object]:
    [row] = rows_like(ledger.path, kind)
    error = row.maybe_object("error")
    assert error is not None
    return error


class TestARefusalThatCameAsAnAnswer:
    def test_the_row_keeps_the_place_and_the_labels(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), refusal()))

        assert error_of(ledger) == FILED

    def test_the_call_holds_them_after_the_replay(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), refusal()))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_flagged) == ("refused", FLAGGED)

    def test_a_refusal_with_a_place_alone_files_only_that(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), policy_error()))

        assert set(error_of(ledger)) == {"kind", "message_redacted", "loc"}

    def test_the_label_of_the_model_is_filed_among_the_labels_and_the_kind_stays(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        body = policy_error(categories=["sexual", "model_moderated"])
        recorder.record_result(answered(video_call(), body))

        error = error_of(ledger)
        assert (error["kind"], error["categories"]) == (
            "content_policy",
            ["sexual", "model_moderated"],
        )

    def test_the_prompt_that_fal_echoes_is_in_no_row(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_result(answered(video_call(), refusal()))

        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_the_same_refusal_twice_is_filed_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()

        recorder.record_result(answered(call, refusal()))
        recorder.record_result(answered(call, refusal()))

        assert kinds(ledger.path) == ["reserved", "refused"]

    def test_a_refusal_that_fal_reports_in_error_fields_has_no_place_to_file(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        body = {"status": "COMPLETED", "error_type": "content_policy_violation", "error": "no"}

        recorder.record_result(answered(video_call(), body))

        assert error_of(ledger) == {
            "kind": "content_policy",
            "message_redacted": "error: no error_type: content_policy_violation",
        }

    def test_a_refusal_by_the_model_itself_is_filed_as_the_model_s(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        declined = "The model's safety system declined this request (content_policy_violation)."

        recorder.record_result(answered(poll("check_job"), {"error": declined}))

        assert error_of(ledger) == {
            "kind": "model_moderated",
            "message_redacted": f"error: {declined}",
        }

    def test_an_error_of_another_kind_files_no_place_though_its_item_has_one(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        item = {"loc": ["body", "x"], "msg": "bad", "type": "value_error", "categories": ["hate"]}

        recorder.record_result(answered(video_call(), {"detail": [item]}))

        assert error_of(ledger, "failed") == {
            "kind": "validation",
            "message_redacted": "value_error at body.x: bad",
        }


class TestARefusalThatCameAsAnErrorText:
    @pytest.mark.parametrize("lead_in", ["", "HTTP 422: ", "MCP error -32603: "])
    def test_the_body_in_the_text_is_filed_as_an_answer_would_be(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, lead_in: str
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), lead_in + json.dumps(refusal())))

        assert error_of(ledger) == FILED

    def test_the_prompt_that_fal_echoes_is_in_no_row(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), json.dumps(refusal())))

        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_a_refusal_in_plain_words_files_its_kind_and_no_place(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), "422 content_policy_violation"))

        assert error_of(ledger) == {
            "kind": "content_policy",
            "message_redacted": "422 content_policy_violation",
        }

    def test_an_error_list_of_another_kind_is_filed_without_its_echo(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        item = {"loc": ["body", "prompt"], "msg": "too long", "type": "value_error"}
        text = json.dumps({"detail": [{**item, "input": SECRET_PROMPT}]})

        recorder.record_failure(failed(video_call(), text))

        assert error_of(ledger, "failed") == {
            "kind": "validation",
            "message_redacted": "value_error at body.prompt: too long",
        }
        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")

    def test_a_text_that_holds_json_without_an_error_is_filed_as_it_is(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), '{"code": 7}'))

        assert error_of(ledger, "failed") == {
            "kind": "unclassified",
            "message_redacted": '{"code": 7}',
        }

    def test_the_same_refusal_twice_is_filed_once(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())
        call = video_call()

        recorder.record_failure(failed(call, json.dumps(refusal())))
        recorder.record_failure(failed(call, json.dumps(refusal())))

        assert kinds(ledger.path) == ["reserved", "refused"]


class TestARefusalFoundOnAPoll:
    @pytest.mark.parametrize("tool", ["check_job", "get_job_result"])
    def test_a_failed_poll_files_the_place_and_the_labels_for_the_job(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger, tool: str
    ) -> None:
        put_rows(*queued())

        recorder.record_failure(failed(poll(tool, "toolu_2"), json.dumps(refusal())))

        entry = entry_at(ledger.path)
        assert (entry.state, entry.error_phase, entry.error_flagged) == (
            "refused",
            "result",
            FLAGGED,
        )

    def test_an_answer_that_names_a_refusal_files_them_too(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())

        recorder.record_result(answered(poll("get_job_result", "toolu_2"), refusal()))

        assert error_of(ledger) == FILED

    def test_a_server_error_of_the_poll_is_a_note_without_the_echo(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*queued())
        item = {"loc": [], "msg": "down", "type": "internal_server_error", "input": SECRET_PROMPT}

        recorder.record_failure(failed(poll("check_job"), json.dumps({"detail": [item]})))

        [note] = rows_like(ledger.path, "note")
        assert note.fields["text"] == "check_job: server: internal_server_error: down"
        assert SECRET_PROMPT not in ledger.path.read_text(encoding="utf-8")


class TestWhatTheLedgerAcceptsBack:
    def test_the_filed_row_is_read_back_as_written(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held())

        recorder.record_failure(failed(video_call(), json.dumps(refusal())))

        snapshot = ledger.snapshot()
        assert snapshot.damaged == []
        assert snapshot.entries["toolu_1"].error_flagged == FLAGGED

    def test_a_row_made_by_hand_with_the_same_fields_gives_the_same_call(
        self, recorder: PostRecorder, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(held(), event("refused", 200.0, tool_use_id="toolu_1", error=FILED))

        assert entry_at(ledger.path).error_flagged == FLAGGED
