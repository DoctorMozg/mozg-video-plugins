"""Guard engine: what a whole tool call is judged to be, from Bash text to MCP scripts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.api_classes import ApiClassTable
from dvrkit.guard_engine import (
    CALL,
    COMMAND,
    MAX_LISTED,
    MAX_MESSAGE,
    GuardEngine,
    Located,
    ToolCall,
    Verdict,
)
from dvrkit.guard_types import Finding, ScanError
from dvrkit.script_files import INLINE

RUN = "mcp__davinci_resolve__run_script"
UNSAFE = "mcp__davinci_resolve__run_script_unsafe"
# The vendor server registered by hand under names the guard watches, and as a server of a plugin.
SERVERS = [
    "mcp__davinci_resolve__",
    "mcp__resolve__",
    "mcp__Resolve__",
    "mcp__davinci__",
    "mcp__DaVinci__",
    "mcp__plugin_studio-kit_resolve__",
]
HEADER = "import DaVinciResolveScript\n"
PROJECT = "project = resolve.GetProjectManager().GetCurrentProject()\n"
READ_ONLY = HEADER + PROJECT + "print(project.GetName())\n"
CHANGES = HEADER + PROJECT + "project.SetSetting('timelineFrameRate', '24')\n"
DELETES = HEADER + PROJECT + "project.GetMediaPool().DeleteClips([])\n"
# The plugin's own session module, even with a banned call inside, is never judged itself.
SESSION_FILES = {
    "/plugin/src/dvrkit/__init__.py": "",
    "/plugin/src/dvrkit/session.py": HEADER + "def purge(project): project.DeleteTimelines([])\n",
}

MakeEngine = Callable[..., GuardEngine]


def bash(command: str, cwd: str = "/work") -> ToolCall:
    return ToolCall("Bash", command=command, cwd=cwd)


def script(tool: str, text: str | None) -> ToolCall:
    return ToolCall(tool, script=text)


class TestOrdinaryBash:
    @pytest.mark.parametrize(
        "command",
        [
            "ls -la",
            "git status && git diff",
            "python3 -c 'print(1)'",
            "echo hello | wc -c",
            "ffprobe -v error clip.mp4",
            "python3 tool.py --input clip.mp4",
        ],
    )
    def test_commands_with_no_resolve_in_them_pass_without_a_word(
        self, engine: GuardEngine, command: str
    ) -> None:
        assert engine.check(bash(command)) == Verdict()


class TestBashRules:
    def test_killing_resolve_is_denied(self, engine: GuardEngine) -> None:
        verdict = engine.check(bash("pkill resolve"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G10",))

    def test_starting_resolve_asks(self, engine: GuardEngine) -> None:
        verdict = engine.check(bash("/opt/resolve/bin/resolve"))
        assert (verdict.decision, verdict.rules) == ("ask", ("G11",))

    def test_license_flags_are_denied(self, engine: GuardEngine) -> None:
        verdict = engine.check(bash("/opt/resolve/bin/resolve -deactivate"))
        assert verdict.decision == "deny"
        assert "G12" in verdict.rules

    def test_findings_are_placed_in_the_command(self, engine: GuardEngine) -> None:
        (item,) = engine.check(bash("pkill resolve")).findings
        assert item.origin == COMMAND
        assert item.where == "line 1 of the command"


class TestMonitor:
    """Monitor runs shell commands like Bash does, so the same rules apply to it."""

    def test_it_is_judged_like_bash(self, engine: GuardEngine) -> None:
        verdict = engine.check(ToolCall("Monitor", command="pkill resolve"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G10",))

    def test_the_scripts_it_runs_are_read(self, make_engine: MakeEngine) -> None:
        call = ToolCall("Monitor", command="python3 run.py", cwd="/work")
        assert make_engine({"/work/run.py": DELETES}).check(call).rules == ("G1",)

    def test_a_harmless_watch_passes(self, engine: GuardEngine) -> None:
        assert engine.check(ToolCall("Monitor", command="tail -f build.log")) == Verdict()

    def test_a_websocket_watch_has_no_command_and_passes(self, engine: GuardEngine) -> None:
        assert engine.check(ToolCall("Monitor")) == Verdict()


class TestScriptsOnDisk:
    def test_a_banned_call_in_the_script_file_is_denied_with_its_place(
        self, make_engine: MakeEngine
    ) -> None:
        verdict = make_engine({"/work/run.py": DELETES}).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G1",))
        assert verdict.findings[0].where == "/work/run.py line 3"

    def test_a_script_run_twice_is_reported_once(self, make_engine: MakeEngine) -> None:
        verdict = make_engine({"/work/run.py": DELETES}).check(
            bash("python3 run.py && python3 ./run.py")
        )
        assert len(verdict.findings) == 1

    def test_inline_code_is_named_as_such(self, engine: GuardEngine) -> None:
        code = f"{HEADER}{PROJECT}project.GetMediaPool().DeleteClips([])\n"
        verdict = engine.check(bash(f"python3 -c '{code}'"))
        assert verdict.rules == ("G1",)
        assert verdict.findings[0].origin == INLINE
        assert verdict.findings[0].where == "line 3 of the inline code"

    def test_a_here_document_is_read(self, engine: GuardEngine) -> None:
        verdict = engine.check(bash(f"python3 - <<'PY'\n{DELETES}PY\n"))
        assert verdict.rules == ("G1",)

    def test_a_lua_file_run_by_fuscript(self, make_engine: MakeEngine) -> None:
        lua = "local project = resolve:GetProjectManager():GetCurrentProject()\n"
        lua += "project:DeleteClips({})\n"
        verdict = make_engine({"/work/run.lua": lua}).check(bash("fuscript -l lua run.lua"))
        assert (verdict.rules, verdict.findings[0].where) == (("G1",), "/work/run.lua line 2")

    def test_a_script_that_never_touches_resolve_is_not_judged(
        self, make_engine: MakeEngine
    ) -> None:
        files = {"/work/run.py": "import os\nos.remove('x')\nobj.DeleteFolder([])\n"}
        assert make_engine(files).check(bash("python3 run.py")) == Verdict()

    def test_a_helper_is_judged_where_the_resolve_calls_are(self, make_engine: MakeEngine) -> None:
        files = {"/work/run.py": "import helper\nhelper.go()\n", "/work/helper.py": DELETES}
        verdict = make_engine(files).check(bash("python3 run.py"))
        assert verdict.rules == ("G1",)
        assert verdict.findings[0].origin == "/work/helper.py"

    def test_a_helper_that_is_only_handed_the_project_is_judged_too(
        self, make_engine: MakeEngine
    ) -> None:
        files = {
            "/work/run.py": HEADER + "import cleanup\ncleanup.purge(project)\n",
            "/work/cleanup.py": "def purge(pool):\n    pool.DeleteClips([])\n",
        }
        verdict = make_engine(files).check(bash("python3 run.py"))
        assert verdict.rules == ("G1",)
        assert verdict.findings[0].origin == "/work/cleanup.py"

    def test_a_helper_that_changes_the_project_needs_a_backup(
        self, make_engine: MakeEngine
    ) -> None:
        helper = "def go(project):\n    project.GetMediaPool().AppendToTimeline([])\n"
        files = {
            "/work/run.py": HEADER + "import edit\nedit.go(project)\n",
            "/work/edit.py": helper,
        }
        assert make_engine(files).check(bash("python3 run.py")).rules == ("G7",)

    def test_deny_findings_of_every_scanner_are_ordered_by_rule_number(
        self, make_engine: MakeEngine
    ) -> None:
        verdict = make_engine({"/work/run.py": DELETES}).check(
            bash("pkill resolve && python3 run.py")
        )
        assert verdict.rules == ("G1", "G10")
        assert [item.finding.rule for item in verdict.findings] == ["G1", "G10"]


class TestPluginSession:
    def test_a_call_made_through_the_session_is_still_judged(self, make_engine: MakeEngine) -> None:
        run = (
            "from dvrkit.session import ResolveSession\n"
            "session = ResolveSession.connect()\n"
            "session.project().GetMediaPool().DeleteClips([])\n"
        )
        verdict = make_engine({"/work/run.py": run, **SESSION_FILES}).check(bash("python3 run.py"))
        assert verdict.rules == ("G1",)
        assert verdict.findings[0].where == "/work/run.py line 3"

    def test_the_session_itself_is_not_judged(self, make_engine: MakeEngine) -> None:
        run = "from dvrkit.session import ResolveSession\nprint(ResolveSession)\n"
        engine = make_engine({"/work/run.py": run, **SESSION_FILES})
        assert engine.check(bash("python3 run.py")) == Verdict()

    def test_the_plugins_own_tools_run_as_modules_pass(self, make_engine: MakeEngine) -> None:
        engine = make_engine(SESSION_FILES)
        assert engine.check(bash("python3 -m dvrkit.session")) == Verdict()


class TestBackupGate:
    def test_changes_without_any_backup_are_denied(self, make_engine: MakeEngine) -> None:
        verdict = make_engine({"/work/run.py": CHANGES}).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G7",))
        message = verdict.findings[0].finding.message
        assert "SetSetting" in message
        assert "holds no backup" in message
        assert "dvr-backup" in message

    def test_a_recent_backup_lets_them_through(
        self, make_engine: MakeEngine, add_backup: Callable[..., Path]
    ) -> None:
        add_backup("Reel_20261019-040000.drp", age=120)
        assert make_engine({"/work/run.py": CHANGES}).check(bash("python3 run.py")) == Verdict()

    def test_a_stale_backup_is_named_with_its_age_and_the_limit(
        self, make_engine: MakeEngine, add_backup: Callable[..., Path]
    ) -> None:
        add_backup("Reel.drp", age=3 * 3600)
        verdict = make_engine({"/work/run.py": CHANGES}).check(bash("python3 run.py"))
        message = verdict.findings[0].finding.message
        assert "is 3 h old" in message
        assert "limit 30 min" in message

    def test_reading_needs_no_backup(self, make_engine: MakeEngine) -> None:
        assert make_engine({"/work/run.py": READ_ONLY}).check(bash("python3 run.py")) == Verdict()

    def test_navigation_needs_no_backup(self, make_engine: MakeEngine) -> None:
        text = (
            HEADER
            + PROJECT
            + "resolve.OpenPage('edit')\nresolve.GetProjectManager().SaveProject()\n"
        )
        assert make_engine({"/work/run.py": text}).check(bash("python3 run.py")) == Verdict()

    def test_many_changes_are_summarised(self, make_engine: MakeEngine) -> None:
        names = ["SetSetting", "AddRenderJob", "ImportMedia", "ExportProject", "StartRendering"]
        names += ["AppendToTimeline", "CreateEmptyTimeline", "LoadRenderPreset"]
        text = HEADER + PROJECT + "".join(f"project.{name}()\n" for name in names)
        verdict = make_engine({"/work/run.py": text}).check(bash("python3 run.py"))
        message = verdict.findings[0].finding.message
        assert message.startswith("AddRenderJob, AppendToTimeline, CreateEmptyTimeline, ")
        assert ", ... write to the project" in message

    def test_a_backup_does_not_excuse_a_banned_call(
        self, make_engine: MakeEngine, add_backup: Callable[..., Path]
    ) -> None:
        add_backup("Reel.drp", age=10)
        verdict = make_engine({"/work/run.py": DELETES}).check(bash("python3 run.py"))
        assert verdict.rules == ("G1",)

    def test_both_reasons_are_given_at_once(self, make_engine: MakeEngine) -> None:
        text = CHANGES + "project.GetMediaPool().DeleteClips([])\n"
        verdict = make_engine({"/work/run.py": text}).check(bash("python3 run.py"))
        assert verdict.rules == ("G1", "G7")

    def test_unknown_calls_are_reported_but_never_block(self, make_engine: MakeEngine) -> None:
        text = HEADER + PROJECT + "project.SomeFutureCall()\n"
        verdict = make_engine({"/work/run.py": text}).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.unknown) == (None, ("SomeFutureCall",))


class TestRenderFolders:
    def test_a_literal_folder_outside_the_roots_is_denied(self, make_engine: MakeEngine) -> None:
        text = HEADER + PROJECT + "project.GetName()\nsettings = {'TargetDir': '/tmp/out'}\n"
        verdict = make_engine({"/work/run.py": text}).check(bash("python3 run.py"))
        assert verdict.rules == ("G6",)

    def test_a_folder_inside_a_root_is_fine(self, make_engine: MakeEngine) -> None:
        text = HEADER + PROJECT + "settings = {'TargetDir': '/home/user/Videos/out'}\n"
        assert make_engine({"/work/run.py": text}).check(bash("python3 run.py")) == Verdict()


class TestProjectImports:
    def test_a_project_file_from_elsewhere_asks_and_a_backup_is_needed_too(
        self, make_engine: MakeEngine, add_backup: Callable[..., Path]
    ) -> None:
        add_backup("Reel.drp", age=10)
        text = HEADER + "resolve.GetProjectManager().ImportProject('/downloads/x.drp')\n"
        verdict = make_engine({"/work/run.py": text}).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("ask", ("G8",))


class TestFailClosed:
    def test_a_resolve_script_that_does_not_parse_is_denied(self, make_engine: MakeEngine) -> None:
        verdict = make_engine({"/work/run.py": HEADER + "def (:\n"}).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))
        assert "/work/run.py" in verdict.findings[0].finding.message

    def test_a_script_that_is_not_for_resolve_may_fail_to_parse(
        self, make_engine: MakeEngine
    ) -> None:
        assert make_engine({"/work/run.py": "def (:\n"}).check(bash("python3 run.py")) == Verdict()

    def test_a_script_too_big_to_read_is_denied(self, make_engine: MakeEngine) -> None:
        def too_big(path: Path) -> str | None:
            raise ScanError(f"{path} is too big for the guard")

        verdict = make_engine(read=too_big).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))
        assert "too big" in verdict.findings[0].finding.message

    def test_a_surprise_inside_the_guard_is_a_denial(self, make_engine: MakeEngine) -> None:
        def boom(path: Path) -> str | None:
            raise RuntimeError("boom")

        verdict = make_engine(read=boom).check(bash("python3 run.py"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))
        assert "RuntimeError: boom" in verdict.findings[0].finding.message

    def test_a_command_too_long_to_read_is_denied(self, engine: GuardEngine) -> None:
        verdict = engine.check(bash("echo " + "a" * 600_000))
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))

    @pytest.mark.parametrize(
        "call",
        [ToolCall("Bash"), ToolCall(RUN), ToolCall(UNSAFE)],
        ids=["bash", "run_script", "run_script_unsafe"],
    )
    def test_a_call_without_text_is_denied(self, engine: GuardEngine, call: ToolCall) -> None:
        verdict = engine.check(call)
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))
        assert verdict.findings[0].origin == CALL


class TestMcpScripts:
    @pytest.mark.parametrize("server", SERVERS)
    def test_a_read_only_script_passes_under_any_server_name(
        self, engine: GuardEngine, server: str
    ) -> None:
        assert engine.check(script(server + "run_script", READ_ONLY)) == Verdict()

    @pytest.mark.parametrize("server", SERVERS)
    def test_a_banned_call_is_denied_under_any_server_name(
        self, engine: GuardEngine, server: str
    ) -> None:
        verdict = engine.check(script(server + "run_script", DELETES))
        assert (verdict.decision, verdict.rules) == ("deny", ("G1",))

    def test_text_without_a_marker_is_still_a_resolve_script(self, engine: GuardEngine) -> None:
        verdict = engine.check(script(RUN, "project.GetMediaPool().DeleteClips([])\n"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G1",))
        assert verdict.findings[0].where == "line 1 of the script"

    def test_changes_need_a_backup(self, engine: GuardEngine) -> None:
        verdict = engine.check(script(RUN, CHANGES))
        assert (verdict.decision, verdict.rules) == ("deny", ("G7",))

    def test_changes_pass_with_a_backup(
        self, engine: GuardEngine, add_backup: Callable[..., Path]
    ) -> None:
        add_backup("Reel.drp", age=5)
        assert engine.check(script(RUN, CHANGES)) == Verdict()

    def test_a_script_that_does_not_parse_is_denied(self, engine: GuardEngine) -> None:
        verdict = engine.check(script(RUN, "def (:\n"))
        assert (verdict.decision, verdict.rules) == ("deny", ("G14",))

    def test_local_imports_are_not_followed_inside_resolves_sandbox(
        self, make_engine: MakeEngine
    ) -> None:
        files = {"/work/helper.py": DELETES}
        assert make_engine(files).check(script(RUN, "import helper\n")) == Verdict()


class TestUnsafeScripts:
    def test_they_always_ask(self, engine: GuardEngine) -> None:
        verdict = engine.check(script(UNSAFE, READ_ONLY))
        assert (verdict.decision, verdict.rules) == ("ask", ("G9",))

    def test_a_banned_call_turns_the_ask_into_a_denial_and_both_are_listed(
        self, engine: GuardEngine
    ) -> None:
        verdict = engine.check(script(UNSAFE, DELETES))
        assert (verdict.decision, verdict.rules) == ("deny", ("G1", "G9"))

    def test_changes_still_need_a_backup(self, engine: GuardEngine) -> None:
        verdict = engine.check(script(UNSAFE, CHANGES))
        assert (verdict.decision, verdict.rules) == ("deny", ("G7", "G9"))


class TestOtherMcpTools:
    @pytest.mark.parametrize("server", SERVERS)
    def test_launching_resolve_asks(self, engine: GuardEngine, server: str) -> None:
        verdict = engine.check(ToolCall(server + "launch_resolve"))
        assert (verdict.decision, verdict.rules) == ("ask", ("G11",))
        assert "dvr-doctor recover" in verdict.reason

    @pytest.mark.parametrize("name", ["delete_dctl", "delete_lut"])
    @pytest.mark.parametrize("server", SERVERS)
    def test_deleting_files_is_denied(self, engine: GuardEngine, server: str, name: str) -> None:
        verdict = engine.check(ToolCall(server + name))
        assert (verdict.decision, verdict.rules) == ("deny", ("G13",))
        assert name in verdict.reason

    @pytest.mark.parametrize("name", ["generate_lut", "update_dctl"])
    @pytest.mark.parametrize("server", SERVERS)
    def test_tools_that_run_code_or_write_files_beyond_the_scanned_text_ask(
        self, engine: GuardEngine, server: str, name: str
    ) -> None:
        verdict = engine.check(ToolCall(server + name))
        assert (verdict.decision, verdict.rules) == ("ask", ("G9",))
        assert name in verdict.reason

    @pytest.mark.parametrize("name", ["generate_lut", "update_dctl"])
    def test_their_text_is_not_judged_as_a_resolve_script(
        self, engine: GuardEngine, name: str
    ) -> None:
        call = ToolCall(f"mcp__davinci_resolve__{name}", script=DELETES, command="pkill resolve")
        verdict = engine.check(call)
        assert (verdict.decision, verdict.rules) == ("ask", ("G9",))

    @pytest.mark.parametrize(
        "tool",
        [
            "Read",
            "Write",
            "mcp__fal__submit_job",
            "mcp__davinci_resolve__get_resolve_status",
            "mcp__davinci_resolve__generate_lut_later",
            "mcp__davinci_resolve__update_dctl_later",
            "mcp__fal__generate_lut",
            "mcp__plugin_fal-media_fal__update_dctl",
            "mcp__davinci_resolve__run_script_later",
            "mcp__other_server__run_script",
            "mcp__plugin_fal-media_fal__run_script",
            # The word in the tool name does not make the server a Resolve server.
            "mcp__fal__launch_resolve",
            "mcp__plugin_studio-kit_resolve__get_scripting_docs",
        ],
    )
    def test_tools_the_guard_does_not_watch_pass(self, engine: GuardEngine, tool: str) -> None:
        assert engine.check(ToolCall(tool, script=DELETES, command="pkill resolve")) == Verdict()


class TestContract:
    def test_the_config_must_be_a_guard_config(self, table: ApiClassTable) -> None:
        with pytest.raises(TypeError, match="GuardConfig"):
            GuardEngine(table.lookup, "not a config")  # type: ignore[arg-type]

    def test_a_call_must_be_a_tool_call(self, engine: GuardEngine) -> None:
        with pytest.raises(TypeError, match="ToolCall"):
            engine.check("ls")  # type: ignore[arg-type]


class TestVerdict:
    @staticmethod
    def located(rule: str, decision: str, message: str = "m", origin: str = CALL) -> Located:
        finding = Finding(rule, decision, message, 4)  # type: ignore[arg-type]
        return Located(finding, origin)

    def test_nothing_found_says_nothing(self) -> None:
        verdict = Verdict()
        assert (verdict.decision, verdict.rules, verdict.reason) == (None, (), "")

    def test_only_asks_make_an_ask(self) -> None:
        verdict = Verdict((self.located("G9", "ask"),))
        assert verdict.decision == "ask"
        assert verdict.reason.startswith("DaVinci Resolve guard: needs the user's approval.")

    def test_one_deny_makes_it_a_denial(self) -> None:
        verdict = Verdict((self.located("G9", "ask"), self.located("G1", "deny")))
        assert verdict.decision == "deny"
        assert verdict.reason.startswith("DaVinci Resolve guard: blocked.")

    def test_rules_sort_by_number_not_by_text(self) -> None:
        verdict = Verdict((self.located("G10", "deny"), self.located("G2", "deny")))
        assert verdict.rules == ("G2", "G10")

    @pytest.mark.parametrize(
        ("origin", "text"),
        [
            (CALL, ""),
            (COMMAND, "line 4 of the command"),
            (INLINE, "line 4 of the inline code"),
            ("/work/run.py", "/work/run.py line 4"),
        ],
    )
    def test_a_place_reads_naturally(self, origin: str, text: str) -> None:
        assert self.located("G1", "deny", origin=origin).where == text

    def test_a_place_without_a_line(self) -> None:
        item = Located(Finding("G1", "deny", "m"), "/work/run.py")
        assert item.where == "/work/run.py"

    def test_the_reason_lists_each_finding_with_rule_and_place(self) -> None:
        verdict = Verdict((self.located("G1", "deny", "bad call", "/work/run.py"),))
        assert verdict.reason.splitlines()[1:] == ["- G1 (/work/run.py line 4): bad call"]

    def test_a_long_list_is_cut_with_a_count(self) -> None:
        verdict = Verdict(tuple(self.located("G1", "deny", f"m{i}") for i in range(MAX_LISTED + 4)))
        lines = verdict.reason.splitlines()
        assert len(lines) == 1 + MAX_LISTED + 1
        assert lines[-1] == "- ... and 4 more"

    def test_a_long_message_is_clipped(self) -> None:
        verdict = Verdict((self.located("G1", "deny", "x" * 5000),))
        assert len(verdict.reason.splitlines()[1]) < MAX_MESSAGE + 30
        assert verdict.reason.endswith("...")
