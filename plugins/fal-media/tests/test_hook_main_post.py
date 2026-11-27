"""The Post hooks as Claude Code runs them: a payload on stdin, the ledger and the log as effect."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from fal_hook_docs import fal_payload, real_payload
from fal_ledger_docs import PutRows, budget_row, readable_rows
from fal_main_docs import Hook
from fal_post_docs import REQUEST_ID, SECRET_PROMPT, as_blocks, policy_error, submit_reply
from falkit.hook_post import PostRecorder
from falkit.models import ModelDataError, Models

pytestmark = pytest.mark.usefixtures("frozen_calendar")

VIDEO = "bytedance/seedance-2.5/text-to-video"
KEY = "fal-key-0f3a9c-do-not-print"
FAILED_TO_RECORD = "fal-media could not record this fal call ("


def video_args() -> dict[str, object]:
    return {"endpoint_id": VIDEO, "input": {"prompt": SECRET_PROMPT, "duration": 5}}


def pre_video(tool_use_id: str = "toolu_1") -> dict[str, object]:
    return fal_payload("pre", "submit_job", video_args(), tool_use_id)


def post_video(response: object, tool_use_id: str = "toolu_1") -> dict[str, object]:
    return fal_payload("post", "submit_job", video_args(), tool_use_id, tool_response=response)


def fail_video(error: str, tool_use_id: str = "toolu_1") -> dict[str, object]:
    extra = {"error": error, "is_interrupt": False}
    return fal_payload("fail", "submit_job", video_args(), tool_use_id, **extra)


def kinds(fal_home: Path) -> list[str]:
    return [row.kind for row in readable_rows(fal_home / "ledger.jsonl")]


class TestPostMode:
    def test_the_answer_of_a_submit_is_filed_and_the_hook_says_nothing(
        self, hook: Hook, put_rows: PutRows, fal_home: Path
    ) -> None:
        put_rows(budget_row(50.0))
        hook(pre_video())

        ran = hook(post_video(as_blocks(submit_reply())), "post")

        [_, _, pending] = readable_rows(fal_home / "ledger.jsonl")
        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert kinds(fal_home) == ["budget", "reserved", "pending"]
        assert pending.fields["request_id"] == REQUEST_ID

    def test_the_answer_is_filed_in_the_ledger_of_the_home_the_environment_names(
        self, hook: Hook, fal_home: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"

        ran = hook(
            post_video(as_blocks(submit_reply())), "post", env={"FAL_MEDIA_HOME": str(elsewhere)}
        )

        assert ran.code == 0
        assert kinds(elsewhere) == ["reserved", "pending"]
        assert not (fal_home / "ledger.jsonl").exists()

    def test_a_call_the_guard_asked_about_keeps_its_reservation_when_its_answer_comes(
        self, hook: Hook, put_rows: PutRows, fal_home: Path
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=0.01))
        asked = hook(pre_video())

        ran = hook(post_video(as_blocks(submit_reply())), "post")

        [_, reserved, pending] = readable_rows(fal_home / "ledger.jsonl")
        assert json.loads(asked.out)["hookSpecificOutput"]["permissionDecision"] == "ask"
        assert (ran.code, ran.out) == (0, "")
        assert (reserved.flag("asked"), reserved.flag("late")) == (True, False)
        assert pending.fields["request_id"] == REQUEST_ID

    def test_a_call_no_guard_judged_is_reserved_late_when_its_answer_comes(
        self, hook: Hook, fal_home: Path
    ) -> None:
        ran = hook(post_video(as_blocks(submit_reply())), "post")

        [reserved, _] = readable_rows(fal_home / "ledger.jsonl")
        assert ran.code == 0
        assert reserved.fields["late"] is True
        assert float(str(reserved.fields["usd_reserved"])) > 0

    def test_a_tool_of_another_server_is_left_alone(self, hook: Hook, fal_home: Path) -> None:
        raw = real_payload("post_text_blocks.json")

        ran = hook(raw, "post")

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert not (fal_home / "ledger.jsonl").exists()
        assert "ignoring" in (fal_home / "hook.log").read_text(encoding="utf-8")

    def test_a_pre_input_given_to_the_post_command_fails_and_says_what_it_expected(
        self, hook: Hook
    ) -> None:
        ran = hook(pre_video(), "post")

        assert (ran.code, ran.out) == (2, "")
        assert ran.err.startswith(f"{FAILED_TO_RECORD}HookInputError: ")
        assert "expected a PostToolUse input, got the event 'PreToolUse'" in ran.err

    def test_an_input_that_cannot_be_read_fails_with_the_text_for_a_call_that_has_run(
        self, hook: Hook
    ) -> None:
        ran = hook(b"not json", "post")

        assert (ran.code, ran.out) == (2, "")
        assert ran.err == (
            f"{FAILED_TO_RECORD}HookInputError: the hook input is not valid JSON: "
            "Expecting value: line 1 column 1 (char 0)). A reservation of the call stays and "
            "counts as billed, so do not submit it again; poll its job instead. "
            "Run `falkit doctor`; hook.log in the data folder has the details.\n"
        )

    def test_the_text_of_a_failure_never_says_the_call_was_blocked(self, hook: Hook) -> None:
        ran = hook(b"not json", "post")

        assert "blocked" not in ran.err

    def test_an_error_inside_the_recorder_fails_and_is_named_in_the_log(
        self, hook: Hook, fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(self: PostRecorder, payload: object) -> None:
            raise RuntimeError("the ledger fell over")

        monkeypatch.setattr(PostRecorder, "record_result", explode)

        ran = hook(post_video(as_blocks(submit_reply())), "post")

        assert (ran.code, ran.out) == (2, "")
        assert ran.err.startswith(f"{FAILED_TO_RECORD}RuntimeError: the ledger fell over). ")
        log = (fal_home / "hook.log").read_text(encoding="utf-8")
        assert "the post hook failed" in log
        assert "RuntimeError: the ledger fell over" in log

    def test_price_data_that_cannot_be_read_fails_the_recording(
        self, hook: Hook, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*args: object, **kwargs: object) -> Models:
            raise ModelDataError("models.json: the fact f has no unit")

        monkeypatch.setattr(Models, "load", broken)

        ran = hook(post_video(as_blocks(submit_reply())), "post")

        assert ran.code == 2
        assert "ModelDataError: models.json: the fact f has no unit" in ran.err


class TestFailMode:
    def test_the_error_of_a_call_is_filed_and_the_hook_says_nothing(
        self, hook: Hook, put_rows: PutRows, fal_home: Path
    ) -> None:
        put_rows(budget_row(50.0))
        hook(pre_video())

        ran = hook(fail_video("401 Unauthorized"), "fail")

        failed = readable_rows(fal_home / "ledger.jsonl")[-1]
        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert kinds(fal_home) == ["budget", "reserved", "failed"]
        assert failed.fields["error"] == {"kind": "auth", "message_redacted": "401 Unauthorized"}

    def test_the_error_of_a_call_the_guard_asked_about_ends_the_reservation_it_holds(
        self, hook: Hook, put_rows: PutRows, fal_home: Path
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=0.01))
        hook(pre_video())

        ran = hook(fail_video("401 Unauthorized"), "fail")

        [_, reserved, failed] = readable_rows(fal_home / "ledger.jsonl")
        assert (ran.code, ran.out) == (0, "")
        assert (reserved.flag("asked"), failed.kind) == (True, "failed")

    def test_a_refused_prompt_is_filed_as_a_refusal(self, hook: Hook, fal_home: Path) -> None:
        ran = hook(post_video(as_blocks(policy_error())), "post")

        assert ran.code == 0
        assert kinds(fal_home) == ["reserved", "refused"]

    def test_a_tool_of_another_server_is_left_alone(self, hook: Hook, fal_home: Path) -> None:
        ran = hook(real_payload("failure_text_error.json"), "fail")

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert not (fal_home / "ledger.jsonl").exists()

    def test_a_post_input_given_to_the_fail_command_fails_and_says_what_it_expected(
        self, hook: Hook
    ) -> None:
        ran = hook(post_video(as_blocks(submit_reply())), "fail")

        assert ran.code == 2
        assert "expected a PostToolUseFailure input, got the event 'PostToolUse'" in ran.err

    def test_an_error_inside_the_recorder_fails_and_is_named_in_the_log(
        self, hook: Hook, fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(self: PostRecorder, payload: object) -> None:
            raise RuntimeError("the lock was lost")

        monkeypatch.setattr(PostRecorder, "record_failure", explode)

        ran = hook(fail_video("401 Unauthorized"), "fail")

        assert ran.code == 2
        assert ran.err.startswith(f"{FAILED_TO_RECORD}RuntimeError: the lock was lost). ")
        assert "the fail hook failed" in (fal_home / "hook.log").read_text(encoding="utf-8")


class TestPrivacy:
    def test_the_prompt_and_the_key_reach_no_output_log_or_ledger(
        self, hook: Hook, fal_home: Path
    ) -> None:
        text = f"401 Unauthorized: Key {KEY}"
        ran_post = hook(post_video(as_blocks(submit_reply(status="IN_QUEUE"))), "post")
        ran_fail = hook(fail_video(text, tool_use_id="toolu_2"), "fail")

        everything = "".join(
            [ran_post.out, ran_post.err, ran_fail.out, ran_fail.err]
            + [path.read_text(encoding="utf-8") for path in fal_home.iterdir() if path.is_file()]
        )
        assert SECRET_PROMPT not in everything
        assert KEY not in everything
        assert "Key ***" in everything

    def test_the_ledger_and_the_log_are_private_to_the_user(
        self, hook: Hook, fal_home: Path, open_umask: None
    ) -> None:
        hook(post_video(as_blocks(submit_reply())), "post")

        modes = {
            name: stat.S_IMODE((fal_home / name).stat().st_mode)
            for name in ("ledger.jsonl", "hook.log")
        }
        assert modes == {"ledger.jsonl": 0o600, "hook.log": 0o600}
