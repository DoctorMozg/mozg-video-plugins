"""Hook entry: JSON in, decision out, one audit line per denial or question."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from dvrkit import guard_hook
from dvrkit.cli_io import MAX_JSON_BYTES
from dvrkit.guard_config import ConfigError
from dvrkit.guard_engine import CALL, GuardEngine, Located, Verdict
from dvrkit.guard_hook import (
    AUDIT_LOG,
    BLOCK,
    DEBUG_LOG,
    FIX_CONFIG,
    MAX_INPUT_CHARS,
    MAX_PLACES_LOGGED,
    AuditLog,
    GuardHook,
    HookInputError,
    HookResult,
    audit_entry,
    configure_logging,
    decision_json,
    main,
    parse_input,
    state_folder,
)
from dvrkit.guard_types import Finding, ScanError

MakeEngine = Callable[..., GuardEngine]
RUN = "mcp__davinci_resolve__run_script"
LAUNCH = "mcp__davinci_resolve__launch_resolve"
DELETE_LUT = "mcp__davinci_resolve__delete_lut"
PROJECT = "project = resolve.GetProjectManager().GetCurrentProject()\n"
CHANGES = PROJECT + "project.SetSetting('timelineFrameRate', '24')\n"
# Every Python command passes through the guard, so these stay out of an allowed call's start-up.
DEFERRED_MODULES = frozenset({"argparse", "datetime", "hashlib", "logging.handlers"})
HELPER_DELETES = (
    "import DaVinciResolveScript\n" + PROJECT + "project.GetMediaPool().DeleteClips([])\n"
)
LARGEST_INT = int(sys.float_info.max)
HUGE_INT = "1" + "0" * 400


def payload(tool: str, cwd: str = "/work", **tool_input: object) -> str:
    """A PreToolUse input shaped like the one Claude Code sends."""
    return json.dumps(
        {
            "session_id": "0123456789abcdef",
            "transcript_path": "/tmp/session.jsonl",
            "cwd": cwd,
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": tool_input,
            "tool_use_id": "toolu_01",
        }
    )


def logged(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def verdict_with(count: int) -> Verdict:
    return Verdict(tuple(Located(Finding("G1", "deny", f"m{i}", i), CALL) for i in range(count)))


@pytest.fixture
def audit_path(tmp_path: Path) -> Path:
    return tmp_path / "state" / "davinci-resolve" / AUDIT_LOG


@pytest.fixture
def hook_for(audit_path: Path, clock: Callable[[], float]) -> Callable[[GuardEngine], GuardHook]:
    def build(engine: GuardEngine) -> GuardHook:
        return GuardHook(engine, AuditLog(audit_path), clock)

    return build


@pytest.fixture
def hook(engine: GuardEngine, hook_for: Callable[[GuardEngine], GuardHook]) -> GuardHook:
    return hook_for(engine)


@pytest.fixture
def root_logger() -> Iterator[logging.Logger]:
    """The root logger as found: `configure_logging` changes it for the whole process."""
    root = logging.getLogger()
    handlers, level, raising = list(root.handlers), root.level, logging.raiseExceptions
    yield root
    for added in [handler for handler in root.handlers if handler not in handlers]:
        root.removeHandler(added)
        added.close()
    root.setLevel(level)
    logging.raiseExceptions = raising


class TestParseInput:
    def test_a_bash_call(self) -> None:
        parsed = parse_input(payload("Bash", command="ls", description="list"))
        assert (parsed.call.tool, parsed.call.command, parsed.call.cwd) == ("Bash", "ls", "/work")
        assert (parsed.session, parsed.mode) == ("0123456789abcdef", "default")

    def test_an_mcp_script_call(self) -> None:
        parsed = parse_input(payload(RUN, script="print(1)", timeout=10))
        assert (parsed.call.tool, parsed.call.script, parsed.call.command) == (
            RUN,
            "print(1)",
            None,
        )

    def test_fields_the_guard_does_not_use_are_ignored(self) -> None:
        data = json.loads(payload("Bash", command="ls"))
        data.update({"mcp_server": {"name": "x"}, "effort": {"level": "high"}, "agent_id": "a1"})
        assert parse_input(json.dumps(data)).call.command == "ls"

    @pytest.mark.parametrize("tool_input", [None, "ls", ["ls"], 5])
    def test_tool_input_that_is_not_an_object_has_no_text(self, tool_input: object) -> None:
        data = {"tool_name": "Bash", "tool_input": tool_input}
        assert parse_input(json.dumps(data)).call.command is None

    def test_a_command_that_is_not_text_counts_as_missing(self) -> None:
        data = {"tool_name": "Bash", "tool_input": {"command": 123}}
        assert parse_input(json.dumps(data)).call.command is None

    @pytest.mark.parametrize(
        ("raw", "problem"),
        [
            ("", "not valid JSON"),
            ("{not json", "not valid JSON"),
            ("[" * 100_000, "not valid JSON"),
            ("[]", "must be a JSON object, not list"),
            ('"text"', "must be a JSON object, not str"),
            ("{}", "no tool_name"),
            ('{"tool_name": ""}', "no tool_name"),
            ('{"tool_name": 5}', "no tool_name"),
        ],
    )
    def test_input_that_cannot_be_judged(self, raw: str, problem: str) -> None:
        with pytest.raises(HookInputError, match=problem):
            parse_input(raw)

    def test_input_over_the_limit(self) -> None:
        with pytest.raises(HookInputError, match="longer than"):
            parse_input(" " * (MAX_INPUT_CHARS + 1))

    def test_input_at_the_limit_is_read(self) -> None:
        padding = "x" * (MAX_INPUT_CHARS - len(payload("Bash", command="")))
        raw = payload("Bash", command=padding)
        assert (len(raw), parse_input(raw).call.command) == (MAX_INPUT_CHARS, padding)


class TestStrictInput:
    """The input is read by `loads_strict`: what the stock parser lets by blocks the call."""

    @pytest.mark.parametrize(
        ("raw", "problem"),
        [
            ('{"tool_name": "Bash", "tool_name": "Bash"}', "the key 'tool_name' appears twice"),
            (
                '{"tool_name": "Bash", "tool_input": {"command": "ls", "command": "pkill x"}}',
                "the key 'command' appears twice",
            ),
            ('{"tool_name": "Bash", "tool_input": {"timeout": NaN}}', "NaN is not a finite"),
            ('{"tool_name": "Bash", "tool_input": {"timeout": Infinity}}', "Infinity is not a"),
            ('{"tool_name": "Bash", "tool_input": {"timeout": -Infinity}}', "-Infinity is not a"),
            ('{"tool_name": "Bash", "tool_input": {"timeout": 1e999}}', "1e999 is not a finite"),
            (
                f'{{"tool_name": "Bash", "x": {HUGE_INT}}}',
                r"100000000000\.\.\. \(401 characters\) is",
            ),
        ],
        ids=[
            "key-twice",
            "command-twice",
            "nan",
            "infinity",
            "minus-infinity",
            "1e999",
            "huge-int",
        ],
    )
    def test_loose_json_is_refused(self, raw: str, problem: str) -> None:
        with pytest.raises(HookInputError, match=f"^the hook input is not valid JSON: {problem}"):
            parse_input(raw)

    def test_the_largest_float_sized_integer_is_still_read(self) -> None:
        raw = f'{{"tool_name": "Bash", "tool_input": {{"timeout": {LARGEST_INT}}}}}'
        assert parse_input(raw).call.tool == "Bash"

    def test_a_long_repeated_key_is_clipped_in_the_message(self) -> None:
        key = "k" * 5000
        with pytest.raises(HookInputError) as caught:
            parse_input(f'{{"tool_name": "Bash", "{key}": 1, "{key}": 2}}')
        assert str(caught.value).endswith("…")
        assert len(str(caught.value)) < 300

    def test_a_repeated_command_blocks_the_call_unlogged(
        self, hook: GuardHook, audit_path: Path
    ) -> None:
        raw = '{"tool_name": "Bash", "tool_input": {"command": "pkill resolve", "command": "ls"}}'
        result = hook.handle(raw)
        assert (result.exit_code, result.stdout) == (BLOCK, "")
        assert result.stderr == (
            "DaVinci Resolve guard: the hook input is not valid JSON: "
            "the key 'command' appears twice in one object"
        )
        assert not audit_path.exists()


class TestDecisionJson:
    def test_it_has_the_shape_claude_code_reads(self) -> None:
        assert json.loads(decision_json("deny", "no")) == {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "no",
            }
        }

    def test_it_is_one_line_even_when_the_reason_is_not(self) -> None:
        output = decision_json("ask", "first\nsecond")
        assert "\n" not in output
        assert (
            json.loads(output)["hookSpecificOutput"]["permissionDecisionReason"] == "first\nsecond"
        )


class TestHandle:
    def test_a_harmless_call_gets_no_answer_and_no_log(
        self, hook: GuardHook, audit_path: Path
    ) -> None:
        assert hook.handle(payload("Bash", command="ls -la")) == HookResult()
        assert not audit_path.exists()

    def test_a_denial_is_sent_and_logged(self, hook: GuardHook, audit_path: Path) -> None:
        result = hook.handle(payload("Bash", command="pkill resolve"))
        assert (result.exit_code, result.stderr) == (0, "")
        answer = json.loads(result.stdout)["hookSpecificOutput"]
        assert answer["permissionDecision"] == "deny"
        assert "G10" in answer["permissionDecisionReason"]
        (entry,) = logged(audit_path)
        assert entry["tool"] == "Bash"
        assert entry["decision"] == "deny"
        assert entry["rules"] == ["G10"]
        assert (entry["mode"], entry["session"]) == ("default", "01234567")
        assert str(entry["time"]).startswith("2027-01-15T")

    def test_a_question_is_sent_and_logged(self, hook: GuardHook, audit_path: Path) -> None:
        result = hook.handle(payload(LAUNCH))
        assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"
        assert logged(audit_path)[0]["decision"] == "ask"

    def test_where_it_happened_is_logged_without_the_text_itself(
        self, hook: GuardHook, audit_path: Path
    ) -> None:
        text = "import DaVinciResolveScript\nproject.GetMediaPool().DeleteClips([])  # KEY_abc123\n"
        hook.handle(payload(RUN, script=text))
        assert "KEY_abc123" not in audit_path.read_text()
        (entry,) = logged(audit_path)
        assert entry["where"] == ["G1 line 2 of the script"]
        assert entry["chars"] == len(text)

    def test_the_digest_tells_repeats_apart_from_new_calls(
        self, hook: GuardHook, audit_path: Path
    ) -> None:
        for command in ("pkill resolve", "pkill resolve", "killall resolve"):
            hook.handle(payload("Bash", command=command))
        first, second, third = (str(entry["digest"]) for entry in logged(audit_path))
        assert first == second != third
        assert len(first) == 12

    def test_input_that_cannot_be_read_blocks_the_call(
        self, hook: GuardHook, audit_path: Path
    ) -> None:
        result = hook.handle("{not json")
        assert (result.exit_code, result.stdout) == (BLOCK, "")
        assert result.stderr.startswith("DaVinci Resolve guard: the hook input is not valid JSON")
        assert not audit_path.exists()

    def test_a_script_too_big_to_read_is_denied_as_g14(
        self, make_engine: MakeEngine, hook_for: Callable[[GuardEngine], GuardHook]
    ) -> None:
        def too_big(path: Path) -> str | None:
            raise ScanError(f"{path} is too big for the guard")

        result = hook_for(make_engine(read=too_big)).handle(payload("Bash", command="python3 x.py"))
        answer = json.loads(result.stdout)["hookSpecificOutput"]
        assert answer["permissionDecision"] == "deny"
        assert "G14" in answer["permissionDecisionReason"]

    def test_a_log_that_cannot_be_written_does_not_change_the_answer(
        self,
        engine: GuardEngine,
        tmp_path: Path,
        clock: Callable[[], float],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("a file where a folder is needed")
        broken = GuardHook(engine, AuditLog(blocker / AUDIT_LOG), clock)
        with caplog.at_level(logging.WARNING):
            result = broken.handle(payload("Bash", command="pkill resolve"))
        assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert "cannot write the audit log" in caplog.text


class TestAuditEntry:
    def test_the_time_is_utc_to_the_second(self) -> None:
        entry = audit_entry(0.75, parse_input(payload(LAUNCH)), verdict_with(1))
        assert entry["time"] == "1970-01-01T00:00:00+00:00"

    def test_a_call_with_no_text_logs_zero_characters(self) -> None:
        entry = audit_entry(0.0, parse_input(payload(LAUNCH)), verdict_with(1))
        assert entry["chars"] == 0

    def test_many_findings_are_cut_in_the_log(self) -> None:
        parsed = parse_input(payload("Bash", command="x"))
        places = audit_entry(0.0, parsed, verdict_with(MAX_PLACES_LOGGED + 12))["where"]
        assert isinstance(places, list)
        assert len(places) == MAX_PLACES_LOGGED


class TestAuditLog:
    def test_the_folder_and_file_are_private(self, audit_path: Path) -> None:
        AuditLog(audit_path).append({"a": 1})
        assert stat.S_IMODE(audit_path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(audit_path.stat().st_mode) == 0o600

    def test_each_entry_is_one_json_line(self, audit_path: Path) -> None:
        log = AuditLog(audit_path)
        log.append({"n": 1, "text": "é\nline"})
        log.append({"n": 2})
        assert logged(audit_path) == [{"n": 1, "text": "é\nline"}, {"n": 2}]

    def test_a_full_log_is_set_aside_and_a_new_one_started(self, audit_path: Path) -> None:
        entries = [{"n": number, "pad": "x" * 40} for number in range(10)]
        line = len(json.dumps(entries[0], separators=(",", ":"), sort_keys=True)) + 1
        log = AuditLog(audit_path, max_bytes=line * 3)
        for entry in entries:
            log.append(entry)
        older = audit_path.with_name(AUDIT_LOG + ".1")
        assert [entry["n"] for entry in logged(older)] == [6, 7, 8]
        assert [entry["n"] for entry in logged(audit_path)] == [9]
        assert sorted(path.name for path in audit_path.parent.iterdir()) == [
            AUDIT_LOG,
            AUDIT_LOG + ".1",
        ]

    def test_a_limit_must_be_positive(self, audit_path: Path) -> None:
        with pytest.raises(ValueError, match="max_bytes"):
            AuditLog(audit_path, max_bytes=0)


class TestStateFolder:
    def test_xdg_state_home_wins(self) -> None:
        env = {"HOME": "/home/user", "XDG_STATE_HOME": "/var/state"}
        assert state_folder(env) == Path("/var/state/davinci-resolve")

    def test_the_default_is_under_local_state(self) -> None:
        assert state_folder({"HOME": "/home/user"}) == Path(
            "/home/user/.local/state/davinci-resolve"
        )

    def test_a_relative_xdg_state_home_is_ignored(self) -> None:
        env = {"HOME": "/home/user", "XDG_STATE_HOME": "state"}
        assert state_folder(env) == Path("/home/user/.local/state/davinci-resolve")

    @pytest.mark.parametrize("env", [{}, {"HOME": "home"}], ids=["unset", "relative"])
    def test_without_an_absolute_home_the_account_home_is_used(self, env: dict[str, str]) -> None:
        assert state_folder(env) == Path.home() / ".local" / "state" / "davinci-resolve"


class TestConfigureLogging:
    def test_warnings_land_in_a_file_of_the_state_folder(
        self, tmp_path: Path, root_logger: logging.Logger
    ) -> None:
        configure_logging(tmp_path / "state")
        logging.getLogger("dvrkit.example").warning("something %s", "odd")
        logging.getLogger("dvrkit.other").error("and %s", "worse")
        text = (tmp_path / "state" / DEBUG_LOG).read_text()
        stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}"
        assert re.fullmatch(
            f"{stamp} WARNING dvrkit.example: something odd\n"
            f"{stamp} ERROR dvrkit.other: and worse\n",
            text,
        ), text

    def test_nothing_is_created_until_something_is_logged(
        self, tmp_path: Path, root_logger: logging.Logger
    ) -> None:
        configure_logging(tmp_path / "state")
        logging.getLogger("dvrkit.example").info("below the level")
        assert list((tmp_path / "state").iterdir()) == []

    def test_a_folder_that_cannot_be_made_leaves_logging_silent(
        self, tmp_path: Path, root_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("a file where a folder is needed")
        configure_logging(blocker / "state")
        logging.getLogger("dvrkit.example").error("nowhere to go")
        assert capsys.readouterr().err == ""

    def test_a_log_file_that_cannot_be_opened_leaves_logging_silent(
        self, tmp_path: Path, root_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "state" / DEBUG_LOG).mkdir(parents=True)
        configure_logging(tmp_path / "state")
        for attempt in range(2):
            logging.getLogger("dvrkit.example").error("attempt %d", attempt)
        assert capsys.readouterr().err == ""

    def test_the_file_is_set_aside_at_its_size_limit(
        self, tmp_path: Path, root_logger: logging.Logger, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(guard_hook, "MAX_DEBUG_BYTES", 300)
        configure_logging(tmp_path / "state")
        for number in range(12):
            logging.getLogger("dvrkit.example").warning("entry %d %s", number, "x" * 60)
        assert (tmp_path / "state" / (DEBUG_LOG + ".1")).exists()
        assert "entry 11" in (tmp_path / "state" / DEBUG_LOG).read_text()


class TestMain:
    """`main` in this process: the paths a real run cannot reach on demand."""

    @pytest.fixture(autouse=True)
    def isolated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root_logger: logging.Logger
    ) -> Iterator[None]:
        for name in ("HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME"):
            monkeypatch.setenv(name, str(tmp_path / name.lower()))
        old_umask = os.umask(0o022)
        yield
        os.umask(old_umask)

    def test_an_unexpected_failure_blocks_the_call_and_is_logged(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def explode(env: object) -> GuardHook:
            raise RuntimeError("table missing")

        monkeypatch.setattr(guard_hook, "build_hook", explode)
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload("Bash", command="ls")))
        assert main() == BLOCK
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == (
            "DaVinci Resolve guard failed (RuntimeError: table missing); the call is blocked\n"
        )
        debug = (tmp_path / "xdg_state_home" / "davinci-resolve" / DEBUG_LOG).read_text()
        assert "RuntimeError: table missing" in debug
        assert "Traceback" in debug

    def test_an_answer_goes_to_stdout_and_nothing_to_stderr(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload(DELETE_LUT, path="probe.cube")))
        assert main() == 0
        captured = capsys.readouterr()
        assert json.loads(captured.out)["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert captured.err == ""

    def test_the_files_it_creates_are_private(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload(DELETE_LUT, path="probe.cube")))
        main()
        log = tmp_path / "xdg_state_home" / "davinci-resolve" / AUDIT_LOG
        assert stat.S_IMODE(log.stat().st_mode) == 0o600

    def test_the_debug_log_is_private_too(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO("{not json"))
        main()
        debug = tmp_path / "xdg_state_home" / "davinci-resolve" / DEBUG_LOG
        assert stat.S_IMODE(debug.stat().st_mode) == 0o600

    def test_a_broken_config_blocks_and_names_the_fix(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def broken(env: object) -> GuardHook:
            raise ConfigError("cannot read /cfg/config.json")

        monkeypatch.setattr(guard_hook, "build_hook", broken)
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload("Bash", command="ls")))
        assert main() == BLOCK
        expected = f"DaVinci Resolve guard: cannot read /cfg/config.json. {FIX_CONFIG}\n"
        assert capsys.readouterr() == ("", expected)

    def test_stdin_past_the_limit_is_refused_as_too_long(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(" " * (MAX_INPUT_CHARS + 1)))
        assert main() == BLOCK
        assert "longer than" in capsys.readouterr().err

    @pytest.fixture
    def hook_folder(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """The folder the hook process runs in, holding a helper and a project of its own."""
        folder = tmp_path / "hook"
        (folder / "lib").mkdir(parents=True)
        (folder / "lib" / "helper.py").write_text(HELPER_DELETES)
        (folder / "proj").mkdir()
        monkeypatch.chdir(folder)
        return folder

    def judge_helper_call(
        self, work: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> str:
        work.mkdir()
        (work / "run.py").write_text("import helper\nhelper.go()\n")
        call = payload("Bash", cwd=str(work), command=f"python3 {work / 'run.py'}")
        monkeypatch.setattr(sys, "stdin", io.StringIO(call))
        assert main() == 0
        return capsys.readouterr().out

    def test_an_absolute_pythonpath_entry_is_searched_for_imports(
        self,
        hook_folder: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("PYTHONPATH", str(hook_folder / "lib"))
        decision = json.loads(self.judge_helper_call(tmp_path / "work", monkeypatch, capsys))
        assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_a_relative_pythonpath_entry_is_not_read_from_the_hook_folder(
        self,
        hook_folder: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # Python resolves the entry from the folder of the call, so lib/ beside the hook is not it.
        monkeypatch.setenv("PYTHONPATH", "lib")
        assert self.judge_helper_call(tmp_path / "work", monkeypatch, capsys) == ""

    @pytest.mark.parametrize(
        ("project_dir", "rules"),
        [("{hook}/proj", ["G7"]), ("proj", ["G7", "G8"])],
        ids=["absolute", "relative"],
    )
    def test_only_an_absolute_project_dir_lets_its_project_files_in(
        self,
        project_dir: str,
        rules: list[str],
        hook_folder: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # The same file under the hook folder: a relative project dir is no folder at all.
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", project_dir.format(hook=hook_folder))
        film = str(hook_folder / "proj" / "film.drp")
        script = f"resolve.GetProjectManager().ImportProject({film!r})\n"
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload(RUN, script=script)))
        assert main() == 0
        entry = logged(tmp_path / "xdg_state_home" / "davinci-resolve" / AUDIT_LOG)[0]
        assert entry["rules"] == rules


@dataclass(frozen=True)
class Ran:
    returncode: int
    stdout: str
    stderr: str

    @property
    def reason(self) -> str:
        """The text of the decision the hook printed."""
        return str(json.loads(self.stdout)["hookSpecificOutput"]["permissionDecisionReason"])


class TestRealProcess:
    """The hook as Claude Code starts it: a python process, JSON on stdin, files on disk."""

    @pytest.fixture
    def home(self, tmp_path: Path) -> Path:
        folder = tmp_path / "home"
        folder.mkdir()
        return folder

    @pytest.fixture
    def state(self, home: Path) -> Path:
        return home / ".local" / "state" / "davinci-resolve"

    @pytest.fixture
    def write_config(self, home: Path) -> Callable[[str], Path]:
        def write(text: str) -> Path:
            folder = home / ".config" / "davinci-resolve"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "config.json"
            path.write_text(text)
            return path

        return write

    @pytest.fixture
    def run(self, home: Path, plugin_root: Path, tmp_path: Path) -> Callable[..., Ran]:
        def start(stdin: str, **extra: str) -> Ran:
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin"),
                "HOME": str(home),
                "PYTHONPATH": str(plugin_root / "src"),
                "CLAUDE_PROJECT_DIR": str(tmp_path),
                "SHELL": "/bin/bash",
                **extra,
            }
            done = subprocess.run(
                [sys.executable, "-m", "dvrkit.guard_hook"],
                input=stdin,
                capture_output=True,
                text=True,
                env=env,
                cwd=tmp_path,
                timeout=60,
                check=False,
            )
            return Ran(done.returncode, done.stdout, done.stderr)

        return start

    def test_a_harmless_command_passes_in_silence(self, run: Callable[..., Ran]) -> None:
        assert run(payload("Bash", command="ls -la")) == Ran(0, "", "")

    def test_an_allowed_call_loads_nothing_only_a_denial_or_a_log_line_needs(
        self, run: Callable[..., Ran], state: Path
    ) -> None:
        done = run(payload("Bash", command="python3 -c pass"), PYTHONPROFILEIMPORTTIME="1")
        loaded = {line.rsplit("|", 1)[-1].strip() for line in done.stderr.splitlines()}
        assert (done.returncode, done.stdout, "dvrkit.guard_engine" in loaded) == (0, "", True)
        assert loaded & DEFERRED_MODULES == set()
        assert not (state / DEBUG_LOG).exists()

    def test_a_denial_comes_back_as_json_and_lands_in_the_log(
        self, run: Callable[..., Ran], state: Path
    ) -> None:
        done = run(payload(DELETE_LUT, path="probe.cube"))
        assert done.returncode == 0
        answer = json.loads(done.stdout)["hookSpecificOutput"]
        assert (answer["hookEventName"], answer["permissionDecision"]) == ("PreToolUse", "deny")
        assert logged(state / AUDIT_LOG)[0]["rules"] == ["G13"]

    def test_a_shell_command_is_judged_too(self, run: Callable[..., Ran]) -> None:
        done = run(payload("Bash", command="pkill -f resolve"))
        assert "G10" in done.reason

    def test_the_config_file_sets_the_render_roots(
        self, run: Callable[..., Ran], write_config: Callable[[str], Path], tmp_path: Path
    ) -> None:
        write_config(json.dumps({"render_roots": [str(tmp_path / "renders")]}))
        inside = f"project.SetRenderSettings({{'TargetDir': '{tmp_path}/renders/a'}})"
        outside = "project.SetRenderSettings({'TargetDir': '/tmp/elsewhere'})"
        assert "G6" not in run(payload(RUN, script=inside)).reason
        assert "G6" in run(payload(RUN, script=outside)).reason

    def test_a_write_needs_a_backup_that_is_there_and_fresh(
        self, run: Callable[..., Ran], home: Path
    ) -> None:
        assert "G7" in run(payload(RUN, script=CHANGES)).reason
        backups = home / "ResolveBackups"
        backups.mkdir()
        (backups / "Reel.drp").write_bytes(b"x" * 16)
        assert run(payload(RUN, script=CHANGES)) == Ran(0, "", "")

    def test_a_broken_config_blocks_and_says_which_file_to_fix(
        self, run: Callable[..., Ran], write_config: Callable[[str], Path], state: Path
    ) -> None:
        path = write_config("{broken")
        done = run(payload("Bash", command="ls"))
        assert (done.returncode, done.stdout) == (BLOCK, "")
        assert str(path) in done.stderr
        assert FIX_CONFIG in done.stderr
        assert "is not valid JSON" in (state / DEBUG_LOG).read_text()

    def test_a_config_over_the_size_limit_blocks_like_a_broken_one(
        self, run: Callable[..., Ran], write_config: Callable[[str], Path], state: Path
    ) -> None:
        path = write_config("")
        with path.open("r+b") as hole:
            hole.truncate(MAX_JSON_BYTES + 1)
        reason = f"[Errno 27] file is larger than {MAX_JSON_BYTES} bytes: '{path}'"
        done = run(payload("Bash", command="ls"))
        assert (done.returncode, done.stdout) == (BLOCK, "")
        assert done.stderr == f"DaVinci Resolve guard: cannot read {path}: {reason}. {FIX_CONFIG}\n"
        assert f"is larger than {MAX_JSON_BYTES} bytes" in (state / DEBUG_LOG).read_text()

    def test_garbage_on_stdin_blocks(self, run: Callable[..., Ran]) -> None:
        done = run("this is not json")
        assert (done.returncode, done.stdout) == (BLOCK, "")
        assert "not valid JSON" in done.stderr

    def test_problems_of_the_guard_itself_go_to_a_private_file_not_to_stderr(
        self,
        run: Callable[..., Ran],
        write_config: Callable[[str], Path],
        tmp_path: Path,
        state: Path,
    ) -> None:
        not_a_folder = tmp_path / "not-a-folder"
        not_a_folder.write_text("x")
        write_config(json.dumps({"backup_dir": str(not_a_folder)}))
        done = run(payload(RUN, script=CHANGES))
        assert "G7" in done.reason
        assert done.stderr == ""
        debug = state / DEBUG_LOG
        assert "cannot list the backup folder" in debug.read_text()
        assert stat.S_IMODE(debug.stat().st_mode) == 0o600

    def test_helpers_found_through_pythonpath_are_scanned(
        self, run: Callable[..., Ran], plugin_root: Path, tmp_path: Path
    ) -> None:
        lib = tmp_path / "lib"
        lib.mkdir()
        helper = "import DaVinciResolveScript\n\n\ndef purge(pool):\n    pool.DeleteClips([])\n"
        (lib / "cleanup.py").write_text(helper)
        (tmp_path / "job.py").write_text("import cleanup\n\ncleanup.purge(None)\n")
        call = payload("Bash", cwd=str(tmp_path), command="python3 job.py")
        with_lib = os.pathsep.join([str(plugin_root / "src"), str(lib)])
        found = run(call, PYTHONPATH=with_lib)
        assert "G1" in found.reason
        assert "cleanup.py" in found.reason
        assert run(call) == Ran(0, "", "")
