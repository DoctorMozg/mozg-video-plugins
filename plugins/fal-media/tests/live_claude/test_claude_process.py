"""The nested session starts from a scrubbed environment and is stopped when it shows a stranger."""

from __future__ import annotations

import json
import os
import pwd
import stat
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import pytest
from live_claude.claude_process import (
    FAKE_API_KEY,
    ISOLATION_FLAGS,
    MAX_TURNS,
    MODEL,
    RUN_TIMEOUT_SECONDS,
    SCRIPTED_KEY_SOURCE,
    SESSION_ENVIRONMENT,
    SYSTEM_PROMPT,
    Driven,
    claude_argv,
    completeness_problems,
    drive,
    isolation_problems,
    key_problems,
    mcp_prefix,
    session_env,
)
from live_claude.fake_claude import FakeSpec, install
from live_claude.session_events import Init
from live_claude.spend_book import MAX_RUN_USD
from live_claude.stream_samples import (
    ACCOUNT_FIELDS,
    BUILTIN_PLUGINS,
    PREFIX,
    SERVER,
    STUB_TOOLS,
    Json,
    init_event,
    result_event,
    tool_result_event,
    tool_use_event,
)

PARENT = {
    "PATH": "/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "HOME": "/tmp/throwaway-home",
    "CLAUDECODE": "1",
    "CLAUDE_CODE_ENTRYPOINT": "cli",
    "CLAUDE_CODE_OAUTH_TOKEN": "must-not-pass",
    "ANTHROPIC_API_KEY": "must-not-pass",
    "ANTHROPIC_BASE_URL": "https://example.invalid",
    "FAL_KEY": "must-not-pass",
    "SSH_AUTH_SOCK": "/run/agent",
}
HOLD_SECONDS = 30
DRIVE_LIMIT_SECONDS = 10.0

Fake = Callable[..., Path]


def init_of(
    tools: Sequence[str] = STUB_TOOLS,
    servers: Sequence[tuple[str, str]] = ((SERVER, "connected"),),
    plugins: Sequence[str] = ("fal-media", *BUILTIN_PLUGINS),
    key_source: str = SCRIPTED_KEY_SOURCE,
) -> Init:
    return Init.of(init_event(tools, servers, plugins, key_source))


class TestEnvironment:
    def test_only_what_the_session_needs_is_passed_on(self) -> None:
        environment = session_env(Path("/h"), parent=PARENT)

        assert set(environment) == {
            "PATH",
            "LANG",
            "HOME",
            "FAL_MEDIA_HOME",
            "FAL_MEDIA_LOGIN_HOME",
            *SESSION_ENVIRONMENT,
        }

    def test_the_path_and_language_of_the_parent_are_kept(self) -> None:
        environment = session_env(Path("/h"), parent=PARENT)

        assert (environment["PATH"], environment["LANG"]) == ("/usr/bin:/bin", "C.UTF-8")

    def test_home_is_the_login_home_and_not_the_throwaway_one_of_the_tests(self) -> None:
        environment = session_env(Path("/h"), parent=PARENT)

        assert environment["HOME"] == pwd.getpwuid(os.getuid()).pw_dir

    def test_the_data_home_of_the_plugin_is_the_one_of_the_run(self) -> None:
        assert session_env(Path("/runs/1/home"), parent=PARENT)["FAL_MEDIA_HOME"] == "/runs/1/home"

    def test_the_hooks_record_their_data_home_inside_the_run_and_not_the_login_home(self) -> None:
        environment = session_env(Path("/runs/1/home"), parent=PARENT)

        assert environment["FAL_MEDIA_LOGIN_HOME"] == "/runs/1/home/login"

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("ENABLE_TOOL_SEARCH", "false"),
            ("ENABLE_CLAUDEAI_MCP_SERVERS", "false"),
            ("MCP_CONNECTION_NONBLOCKING", "0"),
            ("CLAUDE_CODE_DISABLE_CLAUDE_MDS", "1"),
            ("DISABLE_AUTOUPDATER", "1"),
        ],
    )
    def test_the_session_is_told_to_keep_to_itself(self, name: str, value: str) -> None:
        assert session_env(Path("/h"), parent=PARENT)[name] == value

    def test_without_a_stand_in_the_session_gets_no_key_and_no_base_url(self) -> None:
        environment = session_env(Path("/h"), parent=PARENT)

        assert not {"ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"} & set(environment)

    def test_with_a_stand_in_the_session_gets_its_address_and_a_dummy_key(self) -> None:
        environment = session_env(Path("/h"), "http://127.0.0.1:5", parent=PARENT)

        assert environment["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:5"
        assert environment["ANTHROPIC_API_KEY"] == FAKE_API_KEY

    def test_the_environment_of_the_caller_is_left_as_it_was(self) -> None:
        before = dict(PARENT)

        session_env(Path("/h"), "http://127.0.0.1:5", parent=PARENT)

        assert before == PARENT


class TestArgv:
    @staticmethod
    def argv(max_turns: int = MAX_TURNS, isolation: Sequence[str] = ISOLATION_FLAGS) -> list[str]:
        return claude_argv(
            Path("/bin/claude"), "do it", Path("/p"), Path("/d.log"), isolation, max_turns
        )

    def test_the_prompt_follows_print_at_once_so_no_list_flag_can_take_it(self) -> None:
        assert self.argv()[:3] == ["/bin/claude", "-p", "do it"]

    def test_the_model_is_haiku_and_a_run_may_spend_fifty_cents(self) -> None:
        argv = self.argv()

        assert argv[argv.index("--model") + 1] == MODEL == "haiku"
        assert argv[argv.index("--max-budget-usd") + 1] == str(MAX_RUN_USD) == "0.5"

    @pytest.mark.parametrize("turns", [1, MAX_TURNS, 12])
    def test_the_turns_are_the_ones_asked_for(self, turns: int) -> None:
        argv = self.argv(max_turns=turns)

        assert argv[argv.index("--max-turns") + 1] == str(turns)

    @pytest.mark.parametrize(
        "flag", ["--verbose", "--include-hook-events", "--plugin-dir", "--debug-file"]
    )
    def test_the_stream_carries_the_hook_events_and_the_plugin_is_loaded(self, flag: str) -> None:
        assert flag in self.argv()

    def test_the_format_is_stream_json(self) -> None:
        argv = self.argv()

        assert argv[argv.index("--output-format") + 1] == "stream-json"

    def test_the_system_prompt_is_the_short_harness_one(self) -> None:
        argv = self.argv()

        assert argv[argv.index("--system-prompt") + 1] == SYSTEM_PROMPT

    def test_the_isolation_flags_come_last_and_whole(self) -> None:
        argv = self.argv()

        assert tuple(argv[-len(ISOLATION_FLAGS) :]) == ISOLATION_FLAGS

    def test_every_built_in_tool_is_switched_off_with_an_empty_list(self) -> None:
        flags = list(ISOLATION_FLAGS)

        assert flags[flags.index("--tools") + 1] == ""

    @pytest.mark.parametrize(
        "flag", ["--restricted", "--disable-slash-commands", "--no-session-persistence"]
    )
    def test_the_session_is_cut_down_and_leaves_no_transcript(self, flag: str) -> None:
        assert flag in ISOLATION_FLAGS

    def test_nobody_is_asked_to_approve_anything(self) -> None:
        flags = list(ISOLATION_FLAGS)

        assert flags[flags.index("--permission-prompts") + 1] == "none"

    def test_other_isolation_flags_replace_the_default(self) -> None:
        assert self.argv(isolation=("--only",))[-1] == "--only"

    def test_no_tool_is_pre_approved_by_a_flag_so_the_hook_alone_decides(self) -> None:
        assert "--allowedTools" not in self.argv()


class TestPrefix:
    @pytest.mark.parametrize(
        ("server", "prefix"),
        [("plugin:fal-media:fal", "mcp__plugin_fal-media_fal__"), ("fal", "mcp__fal__")],
    )
    def test_the_tools_of_a_server_are_named_after_it(self, server: str, prefix: str) -> None:
        assert mcp_prefix(server) == prefix

    def test_the_stub_prefix_of_the_samples_is_the_plugin_one(self) -> None:
        assert mcp_prefix(SERVER) == PREFIX


class TestIsolation:
    def test_the_session_of_the_probes_is_isolated(self) -> None:
        assert isolation_problems(init_of()) == []

    def test_the_built_in_plugins_of_claude_code_do_not_count(self) -> None:
        assert isolation_problems(init_of(plugins=("fal-media", "cc-plugin-anything"))) == []

    def test_end_conversation_is_harmless(self) -> None:
        assert isolation_problems(init_of(tools=(*STUB_TOOLS, "EndConversation"))) == []

    @pytest.mark.parametrize(
        "tool", ["Bash", "Read", "WebFetch", "mcp__claude_ai_Gmail__send_message"]
    )
    def test_a_tool_that_is_not_the_stubs_is_a_breach(self, tool: str) -> None:
        found = isolation_problems(init_of(tools=(*STUB_TOOLS, tool)))

        assert len(found) == 1
        assert tool in found[0]

    def test_a_server_that_is_not_the_stubs_is_a_breach(self) -> None:
        found = isolation_problems(
            init_of(servers=((SERVER, "connected"), ("linear", "connected")))
        )

        assert found == ["servers that are not the stub's: ['linear']"]

    def test_a_plugin_that_is_not_ours_or_built_in_is_a_breach(self) -> None:
        found = isolation_problems(init_of(plugins=("fal-media", "mz-dev-base")))

        assert len(found) == 1
        assert "mz-dev-base" in found[0]

    def test_a_session_without_our_plugin_is_a_breach(self) -> None:
        assert len(isolation_problems(init_of(plugins=("cc-plugin-agents-md",)))) == 1

    def test_a_plugin_that_failed_to_load_is_reported(self) -> None:
        event = {**init_event(), "plugin_errors": [{"plugin": "fal-media", "error": "bad"}]}

        assert any("plugin error" in found for found in isolation_problems(Init.of(event)))

    def test_every_problem_is_reported_not_only_the_first(self) -> None:
        init = init_of(
            tools=(*STUB_TOOLS, "Bash"), servers=(("x", "connected"),), plugins=("other",)
        )

        assert len(isolation_problems(init)) == 3


class TestCompleteness:
    def test_a_connected_stub_with_all_its_tools_is_complete(self) -> None:
        assert completeness_problems(init_of()) == []

    def test_a_server_that_is_still_pending_is_not_ready(self) -> None:
        found = completeness_problems(init_of(servers=((SERVER, "pending"),)))

        assert found == [f"server {SERVER!r} is pending"]

    def test_missing_tools_are_counted(self) -> None:
        found = completeness_problems(init_of(tools=STUB_TOOLS[:-2]))

        assert len(found) == 1
        assert found[0].startswith("2 stub tools are not listed yet")

    def test_no_server_at_all_is_reported(self) -> None:
        found = completeness_problems(init_of(servers=(), tools=()))

        assert "no MCP server is listed" in found


class TestKeySource:
    def test_a_stand_in_run_must_use_the_dummy_key(self) -> None:
        assert key_problems(init_of(key_source=SCRIPTED_KEY_SOURCE), scripted=True) == []

    @pytest.mark.parametrize("source", ["none", "claude.ai", "/login managed key", ""])
    def test_a_stand_in_run_that_would_use_the_login_is_a_breach(self, source: str) -> None:
        found = key_problems(init_of(key_source=source), scripted=True)

        assert len(found) == 1
        assert "login could reach the stand-in" in found[0]

    @pytest.mark.parametrize("source", ["none", "claude.ai", SCRIPTED_KEY_SOURCE])
    def test_a_run_on_the_real_api_may_use_any_source(self, source: str) -> None:
        assert key_problems(init_of(key_source=source), scripted=False) == []


def as_lines(*events: Json) -> list[str]:
    return [json.dumps(event) for event in events]


@pytest.fixture
def fake_claude(tmp_path: Path) -> Fake:
    """Writes an executable that prints the given lines, then holds or exits like claude would."""

    def build(
        lines: Sequence[str],
        hold: float = 0.0,
        exit_code: int = 0,
        child_pid_file: Path | None = None,
    ) -> Path:
        pid_file = str(child_pid_file) if child_pid_file else None
        return install(tmp_path, FakeSpec(tuple(lines), hold, exit_code, pid_file))

    return build


def run(
    fake: Path,
    tmp_path: Path,
    on_init: Callable[[Init], list[str]] = isolation_problems,
    timeout: float = RUN_TIMEOUT_SECONDS,
) -> Driven:
    environment = {"PATH": os.environ["PATH"]}
    return drive([str(fake)], environment, tmp_path, tmp_path / "err.txt", on_init, timeout)


def process_is_gone(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not Path(f"/proc/{pid}").exists():
            return True
        time.sleep(0.05)
    return False


class TestDrive:
    def test_a_finished_session_gives_its_facts_its_exit_code_and_stored_events(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        lines = as_lines(
            init_event(),
            tool_use_event("t1", "search_models", {}),
            tool_result_event("t1", "ok"),
            result_event(0.002, 2),
        )

        done = run(fake_claude(lines), tmp_path)

        assert (done.exit_code, done.timed_out, done.breach) == (0, False, [])
        assert done.session.outcome is not None
        assert done.session.outcome.cost_usd == 0.002
        assert [e["type"] for e in done.events] == ["system", "assistant", "user", "result"]

    def test_the_stored_init_has_no_account_field(self, fake_claude: Fake, tmp_path: Path) -> None:
        done = run(fake_claude(as_lines(init_event(), result_event())), tmp_path)

        assert not set(ACCOUNT_FIELDS) & set(done.events[0])

    def test_lines_that_are_not_events_are_skipped(self, fake_claude: Fake, tmp_path: Path) -> None:
        lines = ["warming up", *as_lines(init_event()), "[1]", *as_lines(result_event())]

        done = run(fake_claude(lines), tmp_path)

        assert len(done.events) == 2

    def test_the_stderr_of_the_session_goes_to_a_file(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        run(fake_claude(as_lines(init_event(), result_event())), tmp_path)

        assert (tmp_path / "err.txt").read_text() == "fake stderr\n"

    def test_a_session_that_shows_a_stranger_is_stopped_at_once(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        stranger = init_event(tools=(*STUB_TOOLS, "Bash"))
        started = time.monotonic()

        done = run(fake_claude(as_lines(stranger), hold=HOLD_SECONDS), tmp_path)

        assert time.monotonic() - started < DRIVE_LIMIT_SECONDS
        assert any("Bash" in problem for problem in done.breach)
        assert done.exit_code != 0

    def test_nothing_after_a_breach_is_read(self, fake_claude: Fake, tmp_path: Path) -> None:
        lines = as_lines(init_event(tools=("Bash",)), result_event())

        done = run(fake_claude(lines), tmp_path)

        assert done.session.outcome is None

    def test_the_check_of_the_init_event_can_be_replaced(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        done = run(
            fake_claude(as_lines(init_event(), result_event())),
            tmp_path,
            on_init=lambda init: ["not today"],
        )

        assert done.breach == ["not today"]

    def test_a_session_that_says_nothing_is_stopped_when_the_time_is_up(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        started = time.monotonic()

        done = run(fake_claude([], hold=HOLD_SECONDS), tmp_path, timeout=1.0)

        assert (done.timed_out, done.exit_code != 0) == (True, True)
        assert time.monotonic() - started < DRIVE_LIMIT_SECONDS

    def test_everything_the_session_started_is_stopped_with_it(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        pid_file = tmp_path / "child.pid"

        run(fake_claude([], hold=HOLD_SECONDS, child_pid_file=pid_file), tmp_path, timeout=1.0)

        assert process_is_gone(int(pid_file.read_text()))

    def test_a_failing_session_reports_its_exit_code(
        self, fake_claude: Fake, tmp_path: Path
    ) -> None:
        done = run(fake_claude(as_lines(init_event()), exit_code=3), tmp_path)

        assert done.exit_code == 3

    def test_the_session_runs_in_the_folder_it_is_given(self, tmp_path: Path) -> None:
        script = tmp_path / "where"
        script.write_text(
            f"#!{sys.executable}\nimport json, os\n"
            "print(json.dumps({'type': 'x', 'cwd': os.getcwd()}))\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        work = tmp_path / "work"
        work.mkdir()

        done = drive([str(script)], {"PATH": os.environ["PATH"]}, work, tmp_path / "e.txt")

        assert done.events[0]["cwd"] == str(work.resolve())

    def test_the_session_sees_the_environment_it_is_given_and_not_that_of_the_caller(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("LEAK_ME", "x")
        script = tmp_path / "env"
        script.write_text(
            f"#!{sys.executable}\nimport json, os\n"
            "print(json.dumps({'type': 'x', 'names': sorted(os.environ)}))\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

        done = drive([str(script)], {"ONLY": "this"}, tmp_path, tmp_path / "e.txt")

        names = cast("list[str]", done.events[0]["names"])
        assert "ONLY" in names
        assert "LEAK_ME" not in names
