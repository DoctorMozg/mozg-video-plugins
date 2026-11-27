"""A stand-in for the claude binary: prints a canned stream and leaves canned files, no model."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
LAUNCHER = "#!{python}\nimport sys\nsys.path.insert(0, {tests!r})\n"
LAUNCHER += "from live_claude.fake_claude import main\nsys.exit(main({spec!r}))\n"
STUB_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class FakeSpec:
    """What the fake does, in this order: spawn a child, call the stub, leave files, print, hold."""

    lines: tuple[str, ...] = ()
    hold: float = 0.0
    exit_code: int = 0
    child_pid_file: str | None = None
    # (tool, JSON text of its arguments); the stub is started from the .mcp.json of --plugin-dir.
    stub_calls: tuple[tuple[str, str], ...] = ()
    ledger_lines: tuple[str, ...] = ()
    hook_log: str = ""
    # When set, one event shows where the session runs and what it was told, printed first.
    show_context: bool = False


def install(directory: Path, spec: FakeSpec) -> Path:
    """Writes the executable that plays the spec, and returns its path."""
    spec_path = directory / "fake_claude.json"
    spec_path.write_text(json.dumps(asdict(spec)), encoding="utf-8")
    launcher = directory / "fake_claude"
    launcher.write_text(
        LAUNCHER.format(python=sys.executable, tests=str(TESTS_DIR), spec=str(spec_path)),
        encoding="utf-8",
    )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    return launcher


def _plugin_dir(argv: Sequence[str]) -> Path:
    return Path(argv[argv.index("--plugin-dir") + 1])


def _call_stub(plugin: Path, calls: Sequence[tuple[str, str]]) -> None:
    """Talks to the stub like an MCP client would: handshake, then one tools/call per entry."""
    server = json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["fal"]
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    for number, (tool, arguments) in enumerate(calls, start=3):
        params = {"name": tool, "arguments": json.loads(arguments)}
        messages.append({"jsonrpc": "2.0", "id": number, "method": "tools/call", "params": params})
    subprocess.run(
        [server["command"], *server["args"]],
        input="".join(json.dumps(message) + "\n" for message in messages),
        capture_output=True,
        text=True,
        timeout=STUB_TIMEOUT_SECONDS,
        check=True,
    )


def main(spec_path: str) -> int:
    spec = FakeSpec(**json.loads(Path(spec_path).read_text(encoding="utf-8")))
    argv = sys.argv
    if spec.child_pid_file:
        child = subprocess.Popen(["sleep", "60"])
        Path(spec.child_pid_file).write_text(str(child.pid), encoding="utf-8")
    if spec.stub_calls:
        _call_stub(_plugin_dir(argv), [(tool, args) for tool, args in spec.stub_calls])
    home = Path(os.environ.get("FAL_MEDIA_HOME", "."))
    if spec.ledger_lines:
        home.mkdir(parents=True, exist_ok=True)
        with (home / "ledger.jsonl").open("a", encoding="utf-8") as ledger:
            ledger.writelines(line + "\n" for line in spec.ledger_lines)
    if spec.hook_log:
        home.mkdir(parents=True, exist_ok=True)
        (home / "hook.log").write_text(spec.hook_log, encoding="utf-8")
    if spec.show_context:
        names = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "FAL_MEDIA_HOME")
        seen = {name: os.environ.get(name, "") for name in names}
        print(json.dumps({"type": "context", "cwd": os.getcwd(), **seen}), flush=True)
    for line in spec.lines:
        print(line, flush=True)
    sys.stderr.write("fake stderr\n")
    time.sleep(spec.hold)
    return spec.exit_code
