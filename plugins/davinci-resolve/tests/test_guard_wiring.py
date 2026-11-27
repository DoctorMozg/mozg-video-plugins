"""Hook wiring: what the registration selects, what the prefilter lets through, the launcher."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from dvrkit.guard_engine import SHELL_TOOLS, WATCHED_TOOLS, GuardEngine, ToolCall

MakeEngine = Callable[..., GuardEngine]
BASH = shutil.which("bash") or "/bin/bash"
STUB = """#!/bin/sh
printf '%s\\n' "$@" > "$STUB_ARGS"
cat > "$STUB_STDIN"
printf '%s' "${STUB_OUT:-}"
printf '%s' "${STUB_ERR:-}" >&2
exit "${STUB_EXIT:-0}"
"""

# Commands that cannot reach Resolve: the prefilter must end them without starting Python.
HARMLESS = [
    "ls -la",
    "git status && git diff",
    "git log --oneline -5",
    "ffprobe -v error -show_format clip.mp4",
    "ffmpeg -i in.mp4 -c copy out.mp4",
    "rg -n foo src",
    "grep -rn index .",
    "cat notes.md",
    "ls .claude/skills",
    "pytest -q tests",
    "ruff check .",
    "mypy --strict src",
    "make check",
    "jq . data.json",
    "curl -s https://example.com",
    "find . -name '*.md'",
    "cd /tmp && pwd",
    "echo hello | wc -c",
    "mkdir -p out && touch out/a.txt",
    "claude plugin validate . --strict",
    # Names that merely contain a trigger word are no trigger.
    "uvicorn app:app --port 8000",
    "rm -rf .pytest_cache .ruff_cache .mypy_cache",
    "cat types.pyi",
    "git add skills.md",
    "echo regions indexes",
]

# One command per word the prefilter watches, with no other trigger in it, so that dropping the
# word from guard.sh fails a test.
ONE_WORD_EACH = [
    "resolve",
    "ls /opt/resolve/Developer",
    "fuscript -l lua x.lua",
    "cat davinci-notes.md",
    "cat tool.py",
    "./tool.py",
    "python -c 1",
    "python3.11 -m tool",
    "/usr/bin/python3 -m tool",
    "ipython -i",
    "pypy3 -c 1",
    "kill 123",
    "pkill foo",
    "killall foo",
    "skill -9 foo",
    "uv run tool",
    "poetry run tool",
    "pipenv run tool",
    "pdm run tool",
    "hatch run tool",
    "rye run tool",
    "pyenv exec tool",
    "conda run -n env tool",
    "mamba run -n env tool",
    "micromamba run -n env tool",
    "gtk-launch app",
    "xdg-open app.desktop",
    "gio launch app.desktop",
    "dex app.desktop",
]

# Commands the analyzer reads, runs a script for, or may judge: the prefilter must pass them on.
ANALYZED = [
    *ONE_WORD_EACH,
    "python3 run.py",
    "PYTHONPATH=/x python3 y.py",
    "env FOO=1 python3 x.py",
    "sudo -u bob python3 x.py",
    "timeout 5 python3 x.py",
    "nohup python3 x.py &",
    "echo 'print(1)' | python3",
    "python3 <<'EOF'\nprint(1)\nEOF",
    "uv run --with rich python x.py",
    "xargs -a list.txt python3",
    "bash -c 'python3 x.py'",
    "kill -TERM $(pgrep -f resolve)",
    "killall -9 fuscript",
    "xargs kill",
    "setsid -f /opt/resolve/bin/resolve",
    "(cd /opt/resolve && ./bin/resolve)",
    "ResolvePython x.py",
    "resolve -activate",
    "git commit -m 'Fix Resolve crash'",
    "PYTHON3 X.PY",
    "PKILL RESOLVE",
]


@dataclass(frozen=True)
class Outcome:
    """What one run of guard.sh did; `started` is true when it handed over to python3."""

    returncode: int
    stdout: str
    stderr: str
    started: bool
    received: str = ""
    args: tuple[str, ...] = ()


def hook_input(tool: str, **tool_input: object) -> str:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "cwd": "/work",
            "tool_name": tool,
            "tool_input": tool_input,
        }
    )


def bash_input(command: str) -> str:
    return hook_input("Bash", command=command)


def run_python(
    args: list[str], env: dict[str, str], stdin: str = "{}"
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


@pytest.fixture(scope="module")
def hooks_dir(plugin_root: Path) -> Path:
    return plugin_root / "hooks"


@pytest.fixture
def registration(hooks_dir: Path) -> dict[str, Any]:
    config = json.loads((hooks_dir / "hooks.json").read_text())
    entries = config["hooks"]["PreToolUse"]
    assert len(entries) == 1
    entry: dict[str, Any] = entries[0]
    return entry


class TestRegistration:
    def test_the_guard_is_pretooluse_and_the_only_other_hook_is_the_page_refresh(
        self, hooks_dir: Path
    ) -> None:
        config = json.loads((hooks_dir / "hooks.json").read_text())
        assert list(config["hooks"]) == ["PreToolUse", "PostToolUse"]
        [after] = config["hooks"]["PostToolUse"]
        [hook] = after["hooks"]
        assert "args" not in hook
        assert shlex.split(hook["command"]) == [
            "python3",
            "-I",
            "-B",
            "${CLAUDE_PLUGIN_ROOT}/hooks/refresh.py",
        ]
        assert "onFailure" not in hook

    def test_the_command_includes_the_guard_script_and_fails_closed(
        self, registration: dict[str, Any], hooks_dir: Path
    ) -> None:
        (hook,) = registration["hooks"]
        assert hook == {
            "type": "command",
            "command": 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/guard.sh"',
            "timeout": 10,
            "onFailure": "block",
        }
        assert (hooks_dir / "guard.sh").is_file()

    def test_the_matcher_is_built_from_the_engine_constants(
        self, registration: dict[str, Any]
    ) -> None:
        shell = "|".join(sorted(SHELL_TOOLS))
        assert registration["matcher"] == f"^({shell}|{WATCHED_TOOLS.pattern})$"

    @pytest.mark.parametrize(
        "tool",
        [
            "Bash",
            "Monitor",
            "mcp__davinci_resolve__run_script",
            "mcp__davinci_resolve__run_script_unsafe",
            "mcp__davinci_resolve__launch_resolve",
            "mcp__davinci_resolve__delete_dctl",
            "mcp__davinci_resolve__delete_lut",
            "mcp__davinci_resolve__generate_lut",
            "mcp__davinci_resolve__update_dctl",
            "mcp__plugin_studio-kit_resolve__generate_lut",
            "mcp__plugin_studio-kit_davinci_resolve__run_script",
            "mcp__plugin_studio-kit_resolve__run_script",
            "mcp__plugin_studio-kit_resolve__launch_resolve",
            "mcp__DaVinciResolve__delete_lut",
            "mcp__resolve__run_script_unsafe",
            "Read",
            "Edit",
            "Write",
            "Agent",
            "BashOutput",
            "KillBash",
            "Monitor2",
            "mcp__davinci_resolve__get_resolve_status",
            "mcp__davinci_resolve__run_script_later",
            "mcp__davinci_resolve__generate_lut_later",
            "mcp__other__generate_lut",
            "mcp__other__run_script",
            "mcp__plugin_fal-media_fal__run_script",
            "mcp__fal__launch_resolve",
            "mcp__plugin_studio-kit_resolve__get_scripting_docs",
        ],
    )
    def test_the_matcher_selects_exactly_the_tools_the_engine_judges(
        self, registration: dict[str, Any], tool: str
    ) -> None:
        # Claude Code tests a regex matcher with an unanchored search, as re.search does here.
        selected = re.search(str(registration["matcher"]), tool) is not None
        judged = tool in SHELL_TOOLS or WATCHED_TOOLS.fullmatch(tool) is not None
        assert selected == judged


class TestPrefilter:
    @pytest.fixture(autouse=True)
    def jq_is_installed(self) -> None:
        assert shutil.which("jq"), "these tests need jq, as the guard does"

    @pytest.fixture
    def stub_bin(self, tmp_path: Path) -> Path:
        """A folder whose python3 only records how it was started."""
        folder = tmp_path / "stub-bin"
        folder.mkdir()
        stub = folder / "python3"
        stub.write_text(STUB)
        stub.chmod(0o755)
        return folder

    @pytest.fixture
    def run_guard(self, stub_bin: Path, hooks_dir: Path, tmp_path: Path) -> Callable[..., Outcome]:
        def run(stdin: str, *, path: str | None = None, **extra: str) -> Outcome:
            args_file, stdin_file = tmp_path / "args.txt", tmp_path / "stdin.txt"
            for record in (args_file, stdin_file):
                record.unlink(missing_ok=True)
            env = {
                "PATH": path if path is not None else f"{stub_bin}{os.pathsep}{os.environ['PATH']}",
                "STUB_ARGS": str(args_file),
                "STUB_STDIN": str(stdin_file),
                **extra,
            }
            done = subprocess.run(
                [BASH, str(hooks_dir / "guard.sh")],
                input=stdin,
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
                check=False,
            )
            if not args_file.exists():
                return Outcome(done.returncode, done.stdout, done.stderr, started=False)
            return Outcome(
                done.returncode,
                done.stdout,
                done.stderr,
                started=True,
                received=stdin_file.read_text(),
                args=tuple(args_file.read_text().splitlines()),
            )

        return run

    def test_the_script_is_valid_bash(self, hooks_dir: Path) -> None:
        done = subprocess.run(
            [BASH, "-n", str(hooks_dir / "guard.sh")], capture_output=True, text=True, check=False
        )
        assert (done.returncode, done.stderr) == (0, "")

    @pytest.mark.parametrize("command", HARMLESS)
    def test_commands_that_cannot_reach_resolve_end_in_the_prefilter(
        self, run_guard: Callable[..., Outcome], command: str
    ) -> None:
        done = run_guard(bash_input(command))
        assert (done.started, done.returncode, done.stdout, done.stderr) == (False, 0, "", "")

    @pytest.mark.parametrize("command", ANALYZED)
    def test_commands_the_analyzer_may_judge_reach_it(
        self, run_guard: Callable[..., Outcome], command: str
    ) -> None:
        assert run_guard(bash_input(command)).started

    @pytest.mark.parametrize("command", [*HARMLESS, *ANALYZED])
    def test_the_prefilter_never_skips_what_the_analyzer_acts_on(
        self, run_guard: Callable[..., Outcome], make_engine: MakeEngine, command: str
    ) -> None:
        opened: list[Path] = []

        def record(path: Path) -> str | None:
            opened.append(path)
            return None

        verdict = make_engine(read=record).check(ToolCall("Bash", command=command, cwd="/work"))
        if opened or verdict.findings:
            assert run_guard(bash_input(command)).started

    def test_monitor_commands_are_filtered_like_bash_commands(
        self, run_guard: Callable[..., Outcome]
    ) -> None:
        assert not run_guard(hook_input("Monitor", command="tail -f build.log")).started
        assert run_guard(hook_input("Monitor", command="python3 watch.py")).started

    @pytest.mark.parametrize(
        "stdin",
        [
            hook_input("mcp__davinci_resolve__run_script", script="print(1)"),
            hook_input("mcp__davinci_resolve__delete_lut", path="x.cube"),
            hook_input("Monitor", url="wss://example.com"),
            hook_input("Read", file_path="/etc/hosts"),
            hook_input("Bash"),
            hook_input("Bash", command=5),
            hook_input("Bash", command=["ls"]),
            json.dumps({"tool_input": {"command": "ls"}}),
            json.dumps({"tool_name": ["Bash"], "tool_input": {"command": "ls"}}),
            json.dumps({"tool_name": "Bash", "tool_input": "ls"}),
            json.dumps({"tool_name": "Bash", "tool_input": ["ls"]}),
            # Python refuses more than one document, so even two harmless ones must reach it.
            bash_input("ls") + bash_input("ls"),
            bash_input("ls") + "\n" + bash_input("pkill resolve"),
            bash_input("ls") + " trailing",
            f"[{bash_input('ls')}]",
            '"ls"',
            "null",
            "5",
            "{not json",
            "",
            " \n",
        ],
    )
    def test_whatever_is_not_a_plain_shell_command_reaches_the_analyzer(
        self, run_guard: Callable[..., Outcome], stdin: str
    ) -> None:
        assert run_guard(stdin).started

    def test_the_analyzer_gets_the_input_and_the_isolated_launcher(
        self, run_guard: Callable[..., Outcome], hooks_dir: Path
    ) -> None:
        stdin = bash_input("python3 run.py")
        done = run_guard(stdin)
        assert json.loads(done.received) == json.loads(stdin)
        assert done.args == ("-I", str(hooks_dir / "guard_main.py"))

    def test_its_answer_and_exit_code_come_back_unchanged(
        self, run_guard: Callable[..., Outcome]
    ) -> None:
        done = run_guard(
            bash_input("python3 run.py"), STUB_OUT="decision\n", STUB_ERR="reason", STUB_EXIT="2"
        )
        assert (done.returncode, done.stdout, done.stderr) == (2, "decision\n", "reason")

    def test_without_jq_every_call_goes_to_the_analyzer(
        self, run_guard: Callable[..., Outcome], stub_bin: Path
    ) -> None:
        assert run_guard(bash_input("ls -la"), path=str(stub_bin)).started

    def test_without_python_a_call_that_needs_it_is_blocked_with_a_reason(
        self, run_guard: Callable[..., Outcome], tmp_path: Path
    ) -> None:
        only_jq = tmp_path / "only-jq"
        only_jq.mkdir()
        (only_jq / "jq").symlink_to(str(shutil.which("jq")))
        done = run_guard(bash_input("python3 run.py"), path=str(only_jq))
        assert (done.started, done.returncode, done.stdout) == (False, 2, "")
        assert "python3 is not on PATH" in done.stderr

    def test_a_harmless_command_needs_no_python_at_all(
        self, run_guard: Callable[..., Outcome], tmp_path: Path
    ) -> None:
        only_jq = tmp_path / "only-jq"
        only_jq.mkdir()
        (only_jq / "jq").symlink_to(str(shutil.which("jq")))
        done = run_guard(bash_input("ls -la"), path=str(only_jq))
        assert (done.started, done.returncode, done.stderr) == (False, 0, "")

    def test_a_relative_script_path_finds_its_launcher(
        self, hooks_dir: Path, stub_bin: Path, tmp_path: Path
    ) -> None:
        args_file = tmp_path / "relative-args.txt"
        env = {
            "PATH": f"{stub_bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_ARGS": str(args_file),
            "STUB_STDIN": str(tmp_path / "relative-stdin.txt"),
        }
        subprocess.run(
            [BASH, "guard.sh"],
            input=bash_input("python3 run.py"),
            text=True,
            capture_output=True,
            env=env,
            cwd=hooks_dir,
            timeout=30,
            check=True,
        )
        assert args_file.read_text().splitlines() == ["-I", "./guard_main.py"]


class TestLauncher:
    @pytest.fixture
    def launcher(self, hooks_dir: Path) -> Path:
        return hooks_dir / "guard_main.py"

    @pytest.fixture
    def env(self, tmp_path: Path) -> dict[str, str]:
        home = tmp_path / "home"
        home.mkdir()
        return {"PATH": os.environ["PATH"], "HOME": str(home)}

    def test_stray_modules_on_pythonpath_cannot_replace_the_standard_library(
        self, launcher: Path, env: dict[str, str], tmp_path: Path
    ) -> None:
        evil, marker = tmp_path / "evil", tmp_path / "hijacked.txt"
        evil.mkdir()
        (evil / "json.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n")
        env = {**env, "PYTHONPATH": str(evil)}
        stdin = bash_input("ls")

        done = run_python(["-I", str(launcher)], env, stdin)
        assert (done.returncode, done.stdout, done.stderr, marker.exists()) == (0, "", "", False)

        # Control: without -I the same folder does shadow the module, so the test can fail.
        run_python([str(launcher)], env, stdin)
        assert marker.exists()

    def test_an_old_python_is_refused_with_a_message(
        self, launcher: Path, env: dict[str, str]
    ) -> None:
        code = (
            "import runpy, sys\n"
            "sys.version_info = (3, 8, 10, 'final', 0)\n"
            f"runpy.run_path({str(launcher)!r}, run_name='__main__')\n"
        )
        done = run_python(["-I", "-c", code], env)
        assert done.returncode == 2
        assert "needs Python 3.11 or newer, found 3.8.10" in done.stderr

    def test_a_missing_package_is_reported_without_a_traceback(
        self, launcher: Path, env: dict[str, str], tmp_path: Path
    ) -> None:
        bare = tmp_path / "bare-plugin" / "hooks"
        bare.mkdir(parents=True)
        shutil.copy(launcher, bare / "guard_main.py")
        done = run_python(["-I", str(bare / "guard_main.py")], env)
        assert done.returncode == 2
        assert "cannot load the plugin code" in done.stderr
        assert "Traceback" not in done.stderr

    @pytest.fixture
    def toy_plugin(self, launcher: Path, tmp_path: Path) -> Callable[[str], Path]:
        """A copy of the launcher whose dvrkit.guard_hook holds the given source."""

        def make(source: str) -> Path:
            root = tmp_path / "toy-plugin"
            package = root / "src" / "dvrkit"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("")
            (package / "guard_hook.py").write_text(source)
            (root / "hooks").mkdir()
            return Path(shutil.copy(launcher, root / "hooks" / "guard_main.py"))

        return make

    def test_what_main_returns_is_the_exit_status(
        self, toy_plugin: Callable[[str], Path], env: dict[str, str]
    ) -> None:
        done = run_python(["-I", str(toy_plugin("def main():\n    return 7\n"))], env)
        assert (done.returncode, done.stdout, done.stderr) == (7, "", "")

    # Exit 1 is not a block for Claude Code, so every fault must end in 2 with a reason.
    @pytest.mark.parametrize(
        ("source", "message"),
        [
            ("def main(:\n", "cannot load the plugin code in {src}: SyntaxError: "),
            (
                "raise RuntimeError('boom')\n",
                "cannot load the plugin code in {src}: RuntimeError: boom",
            ),
            (
                "def main():\n    raise RuntimeError('boom')\n",
                "DaVinci Resolve guard failed (RuntimeError: boom); the call is blocked",
            ),
        ],
        ids=["syntax error", "module raises", "main raises"],
    )
    def test_any_failure_to_load_or_run_the_guard_blocks_the_call(
        self, toy_plugin: Callable[[str], Path], env: dict[str, str], source: str, message: str
    ) -> None:
        launcher = toy_plugin(source)
        done = run_python(["-I", str(launcher)], env)
        assert (done.returncode, done.stdout) == (2, "")
        assert message.format(src=launcher.parents[1] / "src") in done.stderr
        assert "Traceback" not in done.stderr


class TestEndToEnd:
    """guard.sh with the real python3, started the way hooks.json starts it."""

    @pytest.fixture
    def run_real(
        self, hooks_dir: Path, tmp_path: Path
    ) -> Callable[[str], subprocess.CompletedProcess[str]]:
        home = tmp_path / "home"
        home.mkdir()

        def run(stdin: str) -> subprocess.CompletedProcess[str]:
            env = {
                "PATH": os.environ["PATH"],
                "HOME": str(home),
                "CLAUDE_PLUGIN_ROOT": str(hooks_dir.parent),
                "CLAUDE_PROJECT_DIR": str(tmp_path),
            }
            return subprocess.run(
                [BASH, str(hooks_dir / "guard.sh")],
                input=stdin,
                capture_output=True,
                text=True,
                env=env,
                cwd=tmp_path,
                timeout=60,
                check=False,
            )

        return run

    def test_a_harmless_command_passes_in_silence(
        self, run_real: Callable[[str], subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_real(bash_input("ls -la"))
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")

    def test_a_command_that_kills_resolve_is_denied(
        self, run_real: Callable[[str], subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_real(bash_input("pkill -f resolve"))
        answer = json.loads(done.stdout)["hookSpecificOutput"]
        assert (done.returncode, answer["permissionDecision"]) == (0, "deny")
        assert "G10" in answer["permissionDecisionReason"]

    def test_an_mcp_delete_is_denied(
        self, run_real: Callable[[str], subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_real(hook_input("mcp__davinci_resolve__delete_lut", path="x.cube"))
        assert "G13" in json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    @pytest.mark.parametrize(
        "stdin", ["{not json", bash_input("ls") + bash_input("ls")], ids=["broken", "two documents"]
    )
    def test_input_nobody_can_read_blocks_the_call(
        self, run_real: Callable[[str], subprocess.CompletedProcess[str]], stdin: str
    ) -> None:
        done = run_real(stdin)
        assert (done.returncode, done.stdout) == (2, "")
        assert "not valid JSON" in done.stderr
