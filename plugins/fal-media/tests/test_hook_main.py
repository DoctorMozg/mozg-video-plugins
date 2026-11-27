"""The guard hook as Claude Code runs it: a payload on stdin, an answer on stdout, a code back."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import stat
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import ClassVar

import pytest
from fal_hook_docs import fal_payload, real_payload
from fal_ledger_docs import PutRows, budget_row, readable_rows
from fal_main_docs import Hook, Ran
from falkit import hook_io, hook_main
from falkit.hook_main import main
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.models import ModelDataError, Models
from falkit.text import clipped
from falkit.tools import ToolDataError, ToolTable

SPEECH = "fal-ai/elevenlabs/tts/eleven-v4"
VIDEO = "bytedance/seedance-2.5/text-to-video"
SECRET = "sk-prompt-secret-7731"
KEY = "fal-key-0f3a9c-do-not-print"


pytestmark = pytest.mark.usefixtures("frozen_calendar")

LOG_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (INFO|ERROR) falkit\.[a-z_]+: ")


class ClosingHandler(RotatingFileHandler):
    """A log handler that remembers which files it was asked to close."""

    closed: ClassVar[list[str]] = []

    def close(self) -> None:
        type(self).closed.append(self.baseFilename)
        super().close()


@pytest.fixture(autouse=True)
def clean_logging() -> None:
    """The hook attaches and removes its own handler; a test must find none left behind."""
    assert logging.getLogger("falkit").handlers == []


@pytest.fixture
def quiet_package_logger() -> Iterator[logging.Logger]:
    """The package logger at WARNING, so a change made by the hook would show."""
    logger = logging.getLogger("falkit")
    previous = logger.level
    logger.setLevel(logging.WARNING)
    yield logger
    logger.setLevel(previous)


@pytest.fixture
def small_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """A limit of 64 characters, which is 256 bytes of UTF-8 at most."""
    monkeypatch.setattr(hook_io, "MAX_INPUT_CHARS", 64)
    monkeypatch.setattr(hook_main, "MAX_INPUT_BYTES", 256)


def padded(length: int, filler: str = " ") -> bytes:
    """A hook input of exactly `length` characters: a call of a tool that is not fal's, padded."""
    body = '{"tool_name": "Read", "tool_use_id": "t", "x": "'
    return (body + filler * (length - len(body) - 2) + '"}').encode("utf-8")


def run_times(hook: Hook, payload: dict[str, object], times: int) -> list[Ran]:
    return [hook(payload) for _ in range(times)]


def current_umask() -> int:
    current = os.umask(0)
    os.umask(current)
    return current


def answer(ran: Ran) -> dict[str, str]:
    """The decision part of what the hook printed."""
    decision: dict[str, str] = json.loads(ran.out)["hookSpecificOutput"]
    return decision


def speech(text: str = "hello world", tool_use_id: str = "toolu_1") -> dict[str, object]:
    arguments = {"endpoint_id": SPEECH, "input": {"text": text}}
    return fal_payload("pre", "run_model", arguments, tool_use_id)


def video(tool_use_id: str = "toolu_1") -> dict[str, object]:
    arguments = {"endpoint_id": VIDEO, "input": {"prompt": "a street", "duration": 5}}
    return fal_payload("pre", "submit_job", arguments, tool_use_id)


class TestAnswers:
    def test_a_tool_that_spends_nothing_gets_no_answer_so_the_permission_flow_decides(
        self, hook: Hook, ledger: Ledger
    ) -> None:
        ran = hook(fal_payload("pre", "check_job", {"endpoint_id": VIDEO, "request_id": "r1"}))

        assert ran == Ran(0, "", "")
        assert not ledger.path.exists()

    def test_a_question_comes_in_claude_codes_format(self, hook: Hook) -> None:
        ran = hook(fal_payload("pre", "select_account", {"account": "team"}))

        assert (ran.code, ran.err) == (0, "")
        assert answer(ran) == {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                "select_account changes the account that fal bills. Allow it only if that is meant."
            ),
        }

    def test_the_answer_is_one_compact_line_of_ascii(self, hook: Hook) -> None:
        ran = hook(fal_payload("pre", "get_p\N{LATIN SMALL LETTER U WITH DIAERESIS}ricing"))

        assert ran.out.isascii()
        assert "\n" not in ran.out
        assert answer(ran)["permissionDecision"] == "deny"
        assert "\\u00fc" in ran.out

    def test_a_billable_call_with_a_budget_is_reserved_and_allowed(
        self, hook: Hook, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        ran = hook(video(tool_use_id="toolu_7"))

        assert (ran.code, answer(ran)["permissionDecision"]) == (0, "allow")
        assert answer(ran)["permissionDecisionReason"].startswith(
            f"Reserved up to $2.48325 for {VIDEO}; "
        )
        entry = ledger.snapshot().entries["toolu_7"]
        assert (entry.state, entry.endpoint, entry.usd_reserved) == ("reserved", VIDEO, 2.48325)

    def test_the_reservation_carries_the_place_and_the_session_of_the_call(
        self, hook: Hook, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        hook(speech(tool_use_id="toolu_8"))

        row = readable_rows(ledger.path)[-1]
        assert (row.kind, row.text("cwd"), row.text("session")) == (
            "reserved",
            "/home/user/project",
            "11111111-2222-4333-8444-555555555555",
        )

    def test_without_a_budget_a_billable_call_is_denied_with_the_way_out(self, hook: Hook) -> None:
        ran = hook(video())

        assert (ran.code, answer(ran)["permissionDecision"]) == (0, "deny")
        assert "falkit budget set --total USD" in answer(ran)["permissionDecisionReason"]

    def test_a_call_that_needs_a_yes_is_passed_on_as_a_question(
        self, hook: Hook, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(confirm_above_usd=1.0))

        ran = hook(video())

        assert (ran.code, answer(ran)["permissionDecision"]) == (0, "ask")
        assert "confirmation threshold of $1.00" in answer(ran)["permissionDecisionReason"]

    def test_a_long_reason_is_cut_to_the_limit_of_the_format(self, hook: Hook) -> None:
        ran = hook(fal_payload("pre", "x" * 3000))

        assert len(answer(ran)["permissionDecisionReason"]) == hook_io.MAX_REASON

    def test_two_calls_in_a_row_share_one_ledger(
        self, hook: Hook, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        first = hook(video(tool_use_id="toolu_1"))
        second = hook(video(tool_use_id="toolu_2"))

        assert answer(first)["permissionDecision"] == "allow"
        assert "already in flight as toolu_1" in answer(second)["permissionDecisionReason"]


class TestNoOpinion:
    def test_a_tool_of_another_kind_gets_no_answer_at_all(self, hook: Hook, ledger: Ledger) -> None:
        ran = hook(real_payload("pre_bash.json"))

        assert ran == Ran(0, "", "")
        assert not ledger.path.exists()

    @pytest.mark.parametrize(
        "tool_name",
        [
            "mcp__plugin_linear_linear__create_attachment",
            "mcp__davinci_resolve__run_script",
            "mcp__falcon__run_model",
            "mcp__fallback__submit_job",
            "Read",
        ],
    )
    def test_a_tool_of_another_server_is_left_alone_whatever_its_name(
        self, hook: Hook, ledger: Ledger, tool_name: str
    ) -> None:
        payload = fal_payload("pre", "run_model", {"endpoint_id": VIDEO, "input": {}})
        payload.update(tool_name=tool_name, mcp_server={"name": "other", "source": "user"})

        assert hook(payload) == Ran(0, "", "")
        assert not ledger.path.exists()

    def test_a_server_that_calls_itself_fal_is_judged_under_any_tool_name(self, hook: Hook) -> None:
        payload = fal_payload("pre", "library_delete")
        payload["tool_name"] = "mcp__renamed__library_delete"

        assert answer(hook(payload))["permissionDecision"] == "ask"

    @pytest.mark.parametrize(
        "tool_name",
        ["mcp__fal__run_model", "mcp__fal-ai__run_model", "mcp__plugin_fal-media_fal__run_model"],
    )
    def test_the_usual_names_of_a_fal_server_are_judged(self, hook: Hook, tool_name: str) -> None:
        payload = fal_payload("pre", "run_model", {"endpoint_id": VIDEO, "input": {}})
        payload.update(tool_name=tool_name, mcp_server={"name": "x", "source": "user"})

        assert answer(hook(payload))["permissionDecision"] == "deny"


class TestFailClosed:
    @pytest.mark.parametrize(
        ("raw", "reason"),
        [
            (b"", "the hook input is not valid JSON"),
            (b"not json", "the hook input is not valid JSON"),
            (b"[1, 2]", "the hook input must be a JSON object, not list"),
            (b'{"tool_use_id": "t"}', "the hook input has no tool_name"),
            (b'{"tool_name": "x"}', "the hook input has no tool_use_id"),
            (b'{"a": 1, "a": 2}', "appears twice"),
            (b"\xff\xfe{}", "the hook input is not UTF-8 text: invalid start byte"),
        ],
        ids=["empty", "garbage", "array", "no tool", "no id", "duplicate key", "not utf-8"],
    )
    def test_an_input_that_cannot_be_read_blocks_the_call(
        self, hook: Hook, raw: bytes, reason: str
    ) -> None:
        ran = hook(raw)

        assert (ran.code, ran.out) == (2, "")
        assert ran.err.startswith("fal-media guard failed (HookInputError: ")
        assert reason in ran.err
        assert ran.err.endswith(
            "); the call is blocked. Run `falkit doctor`; "
            "hook.log in the data folder has the details.\n"
        )

    def test_the_log_keeps_the_decoding_error_behind_a_text_that_is_not_utf_8(
        self, hook: Hook, fal_home: Path
    ) -> None:
        hook(b"\xff\xfe{}")

        assert "UnicodeDecodeError" in (fal_home / "hook.log").read_text(encoding="utf-8")

    def test_an_input_of_another_event_blocks_the_call(self, hook: Hook) -> None:
        ran = hook(fal_payload("post", "check_job"))

        assert ran.code == 2
        assert "expected a PreToolUse input, got the event 'PostToolUse'" in ran.err

    def test_an_input_at_the_character_limit_is_read_and_one_character_more_is_not(
        self, hook: Hook, small_limits: None
    ) -> None:
        exact = hook(padded(64))
        over = hook(padded(65))

        assert exact == Ran(0, "", "")
        assert over.code == 2
        assert "longer than 64 characters" in over.err

    def test_the_limit_counts_characters_and_not_the_bytes_they_take(
        self, hook: Hook, small_limits: None
    ) -> None:
        in_two_byte_letters = padded(64, filler="\N{CYRILLIC SMALL LETTER YA}")

        assert len(in_two_byte_letters) > 64
        assert hook(in_two_byte_letters) == Ran(0, "", "")

    def test_an_input_past_the_byte_limit_is_refused_by_size_and_not_by_a_cut_character(
        self, hook: Hook, small_limits: None
    ) -> None:
        ran = hook(padded(200, filler="\N{CYRILLIC SMALL LETTER YA}"))

        assert ran.code == 2
        assert "longer than 256 bytes" in ran.err
        assert "not UTF-8" not in ran.err

    def test_the_byte_limit_is_four_bytes_for_every_character_the_parser_allows(self) -> None:
        assert hook_main.MAX_INPUT_BYTES == 4 * hook_io.MAX_INPUT_CHARS

    def test_an_input_of_exactly_the_byte_limit_is_read_and_one_byte_more_is_not(
        self, hook: Hook, small_limits: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        body = padded(64, filler="\N{GRINNING FACE}")
        monkeypatch.setattr(hook_main, "MAX_INPUT_BYTES", len(body))
        exact = hook(body)
        monkeypatch.setattr(hook_main, "MAX_INPUT_BYTES", len(body) - 1)
        over = hook(body)

        assert exact == Ran(0, "", "")
        assert over.code == 2
        assert f"longer than {len(body) - 1} bytes" in over.err

    def test_only_one_byte_past_the_byte_limit_is_read_from_a_huge_input(
        self, small_limits: None
    ) -> None:
        stdin = io.BytesIO(b"x" * 100_000)

        code = main(["pre"], stdin=stdin, stdout=io.StringIO(), stderr=io.StringIO())

        assert (code, stdin.tell()) == (2, 257)

    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["pre", "extra"],
            ["pre", "post"],
            ["fail", "pre"],
            ["end", "pre"],
            ["--help"],
            ["PRE"],
            ["POST"],
            ["END"],
            ["pre|post|fail|end"],
            [""],
        ],
    )
    def test_a_command_line_that_is_not_one_mode_blocks_without_reading_the_input(
        self, argv: list[str]
    ) -> None:
        stdin = io.BytesIO(b"{}")
        err = io.StringIO()

        code = main(argv, stdin=stdin, stdout=io.StringIO(), stderr=err)

        assert (code, stdin.tell()) == (2, 0)
        assert err.getvalue().startswith(
            "fal-media guard: usage: guard.py pre|post|fail|end|start, got "
        )
        assert err.getvalue().endswith("\n")

    def test_a_long_argument_is_cut_in_the_usage_message(self) -> None:
        err = io.StringIO()

        main(["x" * 500], stdin=io.BytesIO(b""), stdout=io.StringIO(), stderr=err)

        shown = clipped("x" * 500, 80)
        assert err.getvalue() == (
            f"fal-media guard: usage: guard.py pre|post|fail|end|start, got {shown!r}\n"
        )

    def test_an_error_inside_the_guard_blocks_the_call_and_is_named(
        self, hook: Hook, fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(self: PreGuard, call: object) -> None:
            raise RuntimeError("the table fell over")

        monkeypatch.setattr(PreGuard, "judge", explode)

        ran = hook(video())

        assert (ran.code, ran.out) == (2, "")
        assert ran.err.startswith(
            "fal-media guard failed (RuntimeError: the table fell over); the call is blocked."
        )
        log = (fal_home / "hook.log").read_text(encoding="utf-8")
        assert "the pre hook failed" in log
        assert "RuntimeError: the table fell over" in log

    def test_a_long_message_of_the_error_is_cut_in_what_the_user_sees(
        self, hook: Hook, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(self: PreGuard, call: object) -> None:
            raise RuntimeError("boom " * 200)

        monkeypatch.setattr(PreGuard, "judge", explode)

        ran = hook(video())

        assert f"(RuntimeError: {clipped('boom ' * 200)})" in ran.err
        assert len(ran.err) < 400

    def test_tool_data_that_cannot_be_read_blocks_even_a_free_tool(
        self, hook: Hook, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*args: object, **kwargs: object) -> ToolTable:
            raise ToolDataError("tools.json: tools/x/class: must be one of free")

        monkeypatch.setattr(ToolTable, "load", broken)

        ran = hook(fal_payload("pre", "check_job"))

        assert (ran.code, ran.out) == (2, "")
        assert "ToolDataError: tools.json: tools/x/class" in ran.err

    def test_price_data_that_cannot_be_read_blocks_a_billable_call_and_not_a_free_one(
        self, hook: Hook, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*args: object, **kwargs: object) -> Models:
            raise ModelDataError("models.json: the fact f has no unit")

        monkeypatch.setattr(Models, "load", broken)

        billable = hook(video())
        free = hook(fal_payload("pre", "check_job"))

        assert (billable.code, billable.out) == (2, "")
        assert "ModelDataError: models.json: the fact f has no unit" in billable.err
        assert free == Ran(0, "", "")

    def test_a_relative_data_folder_blocks_the_call(self, hook: Hook) -> None:
        ran = hook(video(), env={"FAL_MEDIA_HOME": "relative/folder"})

        assert ran.code == 2
        assert "FAL_MEDIA_HOME must be an absolute path" in ran.err

    def test_a_ledger_that_cannot_be_written_denies_a_billable_call_but_not_a_free_one(
        self, hook: Hook, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "a-file"
        blocker.write_text("not a folder")
        env = {"FAL_MEDIA_HOME": str(blocker / "data")}

        free = hook(fal_payload("pre", "check_job"), env=env)
        billable = hook(video(), env=env)

        assert free == Ran(0, "", "")
        assert (billable.code, answer(billable)["permissionDecision"]) == (0, "deny")
        assert "The ledger cannot be used" in answer(billable)["permissionDecisionReason"]


class TestLog:
    def test_every_run_leaves_its_decision_in_the_hook_log(
        self, hook: Hook, fal_home: Path
    ) -> None:
        hook(fal_payload("pre", "check_job"))
        hook(fal_payload("pre", "list_apps"))

        lines = (fal_home / "hook.log").read_text(encoding="utf-8").splitlines()
        assert [LOG_LINE.sub("", line) for line in lines] == [
            "check_job: no decision by free",
            "list_apps: deny by unaudited",
        ]
        assert all(LOG_LINE.match(line) for line in lines)

    def test_the_log_and_its_folder_are_private_to_the_user(
        self, hook: Hook, fal_home: Path, open_umask: None
    ) -> None:
        hook(fal_payload("pre", "check_job"))

        assert stat.S_IMODE((fal_home / "hook.log").stat().st_mode) == 0o600
        assert stat.S_IMODE(fal_home.stat().st_mode) == 0o700

    def test_a_call_left_alone_is_noted_in_the_log(self, hook: Hook, fal_home: Path) -> None:
        hook(real_payload("pre_bash.json"))

        text = (fal_home / "hook.log").read_text(encoding="utf-8")
        assert "ignoring Bash: not a tool of a fal server" in text

    def test_a_name_outside_ascii_is_logged_as_it_is(self, hook: Hook, fal_home: Path) -> None:
        ran = hook(fal_payload("pre", "get_p\N{LATIN SMALL LETTER U WITH DIAERESIS}ricing"))

        assert ran.err == ""
        text = (fal_home / "hook.log").read_text(encoding="utf-8")
        assert "get_p\N{LATIN SMALL LETTER U WITH DIAERESIS}ricing: deny by unaudited" in text

    def test_a_long_name_of_a_tool_left_alone_is_cut_in_the_log(
        self, hook: Hook, fal_home: Path
    ) -> None:
        payload = fal_payload("pre", "run_model")
        payload.update(tool_name="Bash" + "x" * 500, mcp_server={"name": "o", "source": "user"})

        hook(payload)

        [line] = (fal_home / "hook.log").read_text(encoding="utf-8").splitlines()
        assert line.endswith("...: not a tool of a fal server")
        assert len(line) < 400

    def test_the_log_rolls_over_instead_of_growing_without_end(
        self, hook: Hook, fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(hook_main, "LOG_MAX_BYTES", 200)

        run_times(hook, fal_payload("pre", "check_job"), 8)

        names = sorted(path.name for path in fal_home.glob("hook.log*"))
        assert names == ["hook.log", "hook.log.1", "hook.log.2"]

    def test_the_hook_leaves_the_logging_and_the_umask_as_it_found_them(
        self, hook: Hook, quiet_package_logger: logging.Logger, open_umask: None
    ) -> None:
        hook(fal_payload("pre", "check_job"))

        assert current_umask() == 0o022
        assert quiet_package_logger.handlers == []
        assert quiet_package_logger.level == logging.WARNING

    def test_a_log_that_cannot_be_opened_does_not_stop_the_hook(
        self, hook: Hook, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "a-file"
        blocker.write_text("not a folder")

        ran = hook(fal_payload("pre", "check_job"), env={"FAL_MEDIA_HOME": str(blocker / "data")})

        assert (ran.code, ran.err) == (0, "")

    def test_the_data_folder_is_made_together_with_the_folders_above_it(
        self, hook: Hook, tmp_path: Path
    ) -> None:
        deep = tmp_path / "one" / "two" / "fal-media"

        hook(fal_payload("pre", "check_job"), env={"FAL_MEDIA_HOME": str(deep)})

        assert (deep / "hook.log").is_file()

    def test_the_log_file_is_closed_when_the_run_ends(
        self, hook: Hook, fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ClosingHandler.closed.clear()
        monkeypatch.setattr(hook_main, "RotatingFileHandler", ClosingHandler)

        hook(fal_payload("pre", "check_job"))

        assert ClosingHandler.closed == [str(fal_home / "hook.log")]


class TestSecrets:
    def test_the_key_and_the_prompt_reach_no_output_log_or_ledger(
        self,
        hook: Hook,
        ledger: Ledger,
        fal_home: Path,
        put_rows: PutRows,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("FAL_KEY", KEY)
        monkeypatch.setenv("FAL_API_KEY", KEY)
        put_rows(budget_row())
        runs = [
            hook(speech(text=SECRET)),
            hook(video(tool_use_id="toolu_2")),
            hook(fal_payload("pre", "list_apps", {"note": SECRET})),
            hook(b"garbage " + SECRET.encode()),
        ]

        everything = "".join(f"{ran.out}{ran.err}" for ran in runs)
        everything += (fal_home / "hook.log").read_text(encoding="utf-8")
        everything += ledger.path.read_text(encoding="utf-8")
        assert KEY not in everything
        assert SECRET not in everything
