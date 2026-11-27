"""A throwaway copy of the fal-media plugin whose only MCP server is the stub, and keyless."""

from __future__ import annotations

import io
import json
import logging
import os
import shutil
import subprocess
import tarfile
from collections.abc import Mapping
from pathlib import Path

from falkit.config import LOGIN_HOME_VARIABLE
from live_claude import stub_server
from live_claude.claude_process import FAL_SERVER, mcp_prefix

LOG = logging.getLogger(__name__)

# The plugin whose tests these are, and so the one the live runs copy.
THIS_PLUGIN = Path(__file__).resolve().parents[2]
# What the session needs of the plugin: skills, docs and tests stay out, so they cannot add noise.
PLUGIN_ENTRIES = (".claude-plugin", "bin", "data", "hooks", "src")
SERVER_KEY = "fal"
STUB_FOLDER = "stub"
GIT_TIMEOUT_SECONDS = 60
# Generous on purpose: the machine may be busy with other work, and a timeout is no verdict.
HOOK_TIMEOUT_SECONDS = 120
CRASHING_GUARD = 'import sys\n\nsys.stderr.write("guard crashed on purpose\\n")\nsys.exit(1)\n'


def build_plugin_copy(
    source: Path,
    destination: Path,
    stub_log: Path,
    failures: Mapping[str, str] | None = None,
    ref: str | None = None,
) -> Path:
    """Copies the plugin (working tree or git ref) so its only MCP server is the keyless stub.

    `failures` maps a tool name to a failure kind of the stub, e.g. {"submit_job": "policy"}."""
    wanted = dict(failures or {})
    _validate(source, destination, wanted)
    archive = None if ref is None else _archive(source, ref)
    destination.mkdir(parents=True)
    if archive is None:
        _copy_tree(source, destination)
    else:
        _extract(archive, destination)
    stub_path = destination / STUB_FOLDER / "stub_server.py"
    stub_path.parent.mkdir()
    shutil.copy2(Path(stub_server.__file__), stub_path)
    _write_mcp_config(destination, stub_path, stub_log, wanted)
    LOG.info("plugin copy built in %s from %s", destination, ref or "the working tree")
    return destination


def break_guard(copy: Path) -> None:
    """Makes the guard exit 1, a crash that is not the exit 2 which blocks by itself."""
    (copy / "hooks" / "guard.py").write_text(CRASHING_GUARD, encoding="utf-8")


def pre_tool_payload(
    tool: str, arguments: Mapping[str, object], use_id: str, work: Path
) -> dict[str, object]:
    """What Claude Code feeds a PreToolUse hook for a call of a stub tool, as the probes showed."""
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": mcp_prefix(FAL_SERVER) + tool,
        "tool_use_id": use_id,
        "tool_input": dict(arguments),
        "cwd": str(work),
        "session_id": "offline",
        "mcp_server": {"name": FAL_SERVER, "source": "plugin"},
    }


def set_budget(copy: Path, home: Path, total_usd: float, confirm_above_usd: float) -> None:
    """Sets the budget through the copy's own `falkit`, as a user of the plugin would."""
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "FAL_MEDIA_HOME": str(home)}
    command = [str(copy / "bin" / "falkit"), "budget", "set", "--total", f"{total_usd:g}"]
    command += ["--confirm-above", f"{confirm_above_usd:g}"]
    subprocess.run(
        command,
        env=environment,
        capture_output=True,
        text=True,
        timeout=HOOK_TIMEOUT_SECONDS,
        check=True,
    )


def run_guard(
    copy: Path, mode: str, payload: Mapping[str, object], home: Path
) -> subprocess.CompletedProcess[str]:
    """Runs the copy's guard as hooks.json does, with the data home of the run."""
    environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "FAL_MEDIA_HOME": str(home)}
    # Without it the guard records its data home in the account's real home folder.
    environment[LOGIN_HOME_VARIABLE] = str(home / "login")
    return subprocess.run(
        ["python3", "-I", str(copy / "hooks" / "guard.py"), mode],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=HOOK_TIMEOUT_SECONDS,
        env=environment,
        check=False,
    )


def mcp_config_problems(copy: Path) -> list[str]:
    """Why the copy's MCP config could reach the real fal server or carry a key; empty if safe."""
    text = (copy / ".mcp.json").read_text(encoding="utf-8")
    document = json.loads(text)
    servers = document.get("mcpServers", {})
    problems = []
    if list(servers) != [SERVER_KEY]:
        problems.append(f"servers are {list(servers)}, not just {SERVER_KEY!r}")
    for name, server in servers.items():
        if server.get("type") != "stdio" or "url" in server or "headers" in server:
            problems.append(f"server {name!r} is not a plain stdio one")
    for forbidden in ("Authorization", "user_config", "mcp.fal.ai"):
        if forbidden in text:
            problems.append(f"the config mentions {forbidden!r}")
    return problems


def _validate(source: Path, destination: Path, failures: Mapping[str, str]) -> None:
    if not (source / ".claude-plugin" / "plugin.json").is_file():
        raise ValueError(f"{source} is not a plugin folder: it has no .claude-plugin/plugin.json")
    if destination.exists():
        raise FileExistsError(f"{destination} exists; a run gets a folder of its own")
    unknown_tools = sorted(set(failures) - set(stub_server.TOOL_NAMES))
    if unknown_tools:
        raise ValueError(f"the stub offers no tool named {', '.join(unknown_tools)}")
    unknown_kinds = sorted(set(failures.values()) - set(stub_server.FAILURES))
    if unknown_kinds:
        raise ValueError(f"unknown failure kinds {', '.join(unknown_kinds)}")


def _copy_tree(source: Path, destination: Path) -> None:
    for entry in PLUGIN_ENTRIES:
        shutil.copytree(
            source / entry,
            destination / entry,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )


def _archive(source: Path, ref: str) -> bytes:
    """The files as the ref has them, so work in progress in the tree cannot get in."""
    done = subprocess.run(
        ["git", "-C", str(source), "archive", "--format=tar", ref, "--", *PLUGIN_ENTRIES],
        capture_output=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=True,
    )
    return done.stdout


def _extract(archive: bytes, destination: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(destination, filter="data")


def _write_mcp_config(
    destination: Path, stub_path: Path, stub_log: Path, failures: Mapping[str, str]
) -> None:
    arguments = ["-I", str(stub_path), "--log", str(stub_log)]
    for tool, kind in failures.items():
        arguments += ["--fail", f"{tool}={kind}"]
    server = {"type": "stdio", "command": "python3", "args": arguments}
    config = {"mcpServers": {SERVER_KEY: server}}
    (destination / ".mcp.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
