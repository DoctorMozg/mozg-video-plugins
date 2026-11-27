"""Configured hooks must consume event JSON as input, not as interpreter source."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ("davinci-resolve", "dramaturgy", "fal-media")


class Handler(TypedDict):
    command: str


class Group(TypedDict):
    hooks: list[Handler]


class Manifest(TypedDict):
    hooks: dict[str, list[Group]]


@dataclass(frozen=True)
class HookRuntime:
    root: Path
    cwd: Path
    env: dict[str, str]

    def run(self, command: str, event: str) -> subprocess.CompletedProcess[str]:
        payload = {
            "hook_event_name": event,
            "session_id": "hook-runtime-regression",
            "cwd": str(self.cwd),
            "transcript_path": None,
            "tool_name": "Bash",
            "tool_input": {"command": 'python3 -c "# ' + chr(96) + '"'},
            "tool_response": {"stdout": "", "stderr": "", "exit_code": 0},
            "interrupted": False,
            "success": True,
        }
        return subprocess.run(
            command,
            shell=True,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=self.cwd,
            env=self.env,
            timeout=15,
            check=False,
        )


def manifest(plugin: str) -> Manifest:
    path = ROOT / "plugins" / plugin / "hooks" / "hooks.json"
    return cast(Manifest, json.loads(path.read_text(encoding="utf-8")))


@pytest.fixture(params=PLUGINS)
def runtime(request: pytest.FixtureRequest, tmp_path: Path) -> HookRuntime:
    plugin = str(request.param)
    root = tmp_path / f"{plugin} plugin with spaces"
    root.symlink_to(ROOT / "plugins" / plugin, target_is_directory=True)
    cwd = tmp_path / "empty workspace"
    cwd.mkdir()
    env = dict(os.environ)
    env.update(
        CLAUDE_PLUGIN_ROOT=str(root),
        PLUGIN_ROOT=str(root),
        PYTHONDONTWRITEBYTECODE="1",
    )
    return HookRuntime(root, cwd, env)


@pytest.mark.parametrize("plugin", PLUGINS)
def test_every_handler_carries_its_launcher_in_the_command(plugin: str) -> None:
    for groups in manifest(plugin)["hooks"].values():
        for group in groups:
            for hook in group["hooks"]:
                assert "args" not in hook
                parts = shlex.split(hook["command"])
                launchers = [part for part in parts if part.startswith("${CLAUDE_PLUGIN_ROOT}/")]
                assert len(launchers) == 1, hook
                relative = launchers[0].removeprefix("${CLAUDE_PLUGIN_ROOT}/")
                assert (ROOT / "plugins" / plugin / relative).is_file()


def test_configured_refresh_reads_json_with_null_booleans_and_backticks(
    runtime: HookRuntime,
) -> None:
    plugin = runtime.root.resolve().name
    group = manifest(plugin)["hooks"]["PostToolUse"][-1]
    [refresh] = group["hooks"]
    result = runtime.run(refresh["command"], "PostToolUse")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


@pytest.mark.parametrize("runtime", ["davinci-resolve"], indirect=True)
def test_configured_resolve_guard_keeps_json_out_of_the_shell(runtime: HookRuntime) -> None:
    [group] = manifest("davinci-resolve")["hooks"]["PreToolUse"]
    [guard] = group["hooks"]
    result = runtime.run(guard["command"], "PreToolUse")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
