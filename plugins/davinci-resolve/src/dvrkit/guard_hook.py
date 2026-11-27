"""Hook entry point: one PreToolUse input on stdin, at most one decision on stdout."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.api_classes import ApiClassTable
from dvrkit.backup_gate import Clock
from dvrkit.guard_config import ConfigError, load_config
from dvrkit.guard_engine import GuardEngine, Machine, ToolCall, Verdict
from dvrkit.guard_types import Decision
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.report import clipped
from dvrkit.scan_bash import BashScanner
from dvrkit.strict_json import loads_strict

logger = logging.getLogger(__name__)

MAX_INPUT_CHARS = 2_000_000
MAX_LOG_BYTES = 1_000_000
MAX_DEBUG_BYTES = 200_000
MAX_PLACES_LOGGED = 8
STATE_FOLDER = "davinci-resolve"
AUDIT_LOG = "guard.log"
DEBUG_LOG = "guard-debug.log"
# Exit code 2 blocks the call and Claude Code hands stderr to the agent as the reason.
BLOCK = 2
FIX_CONFIG = (
    "Fix that file, or delete it to use the defaults. Until then every Bash call is blocked."
)


class HookInputError(ValueError):
    """The input is not a PreToolUse payload the guard can judge."""


@dataclass(frozen=True)
class HookInput:
    call: ToolCall
    session: str | None = None
    mode: str | None = None


@dataclass(frozen=True)
class HookResult:
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""


def parse_input(raw: str) -> HookInput:
    """Read the JSON Claude Code sends; anything `loads_strict` refuses raises HookInputError."""
    if len(raw) > MAX_INPUT_CHARS:
        raise HookInputError(f"the hook input is longer than {MAX_INPUT_CHARS} characters")
    try:
        # Parsers differ on which repeated key wins, so such input blocks the call like bad JSON.
        data = loads_strict(raw)
    except ValueError as error:
        raise HookInputError(f"the hook input is not valid JSON: {clipped(str(error))}") from error
    if not isinstance(data, dict):
        raise HookInputError(f"the hook input must be a JSON object, not {type(data).__name__}")
    tool = data.get("tool_name")
    if not isinstance(tool, str) or not tool:
        raise HookInputError("the hook input has no tool_name")
    arguments = data.get("tool_input")
    fields = arguments if isinstance(arguments, dict) else {}
    call = ToolCall(
        tool=tool,
        command=_text(fields.get("command")),
        script=_text(fields.get("script")),
        cwd=_text(data.get("cwd")),
    )
    return HookInput(call, _text(data.get("session_id")), _text(data.get("permission_mode")))


def decision_json(decision: Decision, reason: str) -> str:
    """The stdout that makes Claude Code deny the call, or stop and ask the user."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    return json.dumps(output)


def audit_entry(now: float, hook: HookInput, verdict: Verdict) -> dict[str, object]:
    """One log line. The command itself is left out: it may hold keys, so only a digest is kept."""
    # Only a denial or a question is logged, so most runs never load these.
    import hashlib
    from datetime import UTC, datetime

    text = hook.call.command or hook.call.script or ""
    places = [f"{item.finding.rule} {item.where}".strip() for item in verdict.findings]
    return {
        "time": datetime.fromtimestamp(now, tz=UTC).isoformat(timespec="seconds"),
        "tool": hook.call.tool,
        "decision": verdict.decision,
        "rules": list(verdict.rules),
        "where": places[:MAX_PLACES_LOGGED],
        "digest": hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:12],
        "chars": len(text),
        "mode": hook.mode,
        "session": hook.session[:8] if hook.session else None,
    }


class AuditLog:
    """Appends one JSON line per denial or question, for tuning false positives later."""

    def __init__(self, path: Path, max_bytes: int = MAX_LOG_BYTES) -> None:
        if max_bytes <= 0:
            raise ValueError(f"max_bytes must be positive, got {max_bytes}")
        self._path = path
        self._max_bytes = max_bytes

    def append(self, entry: Mapping[str, object]) -> None:
        """Write the entry; a log that cannot be written never changes the decision."""
        line = json.dumps(entry, separators=(",", ":"), sort_keys=True) + "\n"
        try:
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._rotate()
            descriptor = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(descriptor, line.encode("utf-8"))
            finally:
                os.close(descriptor)
        except OSError as error:
            logger.warning("cannot write the audit log %s: %s", self._path, error)

    def _rotate(self) -> None:
        try:
            if self._path.stat().st_size >= self._max_bytes:
                self._path.replace(self._path.with_name(self._path.name + ".1"))
        except FileNotFoundError:
            pass


class GuardHook:
    """Turns one hook input into one hook result."""

    def __init__(self, engine: GuardEngine, audit: AuditLog, clock: Clock = time.time) -> None:
        self._engine = engine
        self._audit = audit
        self._clock = clock

    def handle(self, raw: str) -> HookResult:
        try:
            hook = parse_input(raw)
        except HookInputError as error:
            logger.warning("%s", error)
            return HookResult(BLOCK, stderr=f"DaVinci Resolve guard: {error}")
        verdict = self._engine.check(hook.call)
        decision = verdict.decision
        if decision is None:
            return HookResult()
        self._audit.append(audit_entry(self._clock(), hook, verdict))
        return HookResult(stdout=decision_json(decision, verdict.reason))


def state_folder(env: Mapping[str, str]) -> Path:
    """`$XDG_STATE_HOME/davinci-resolve`, or under `~/.local/state` when the variable is unset."""
    configured = env.get("XDG_STATE_HOME", "")
    home = env.get("HOME", "")
    if os.path.isabs(configured):
        base = Path(configured)
    else:
        base = (Path(home) if os.path.isabs(home) else Path.home()) / ".local" / "state"
    return base / STATE_FOLDER


class _DebugLog(logging.Handler):
    """The rotating debug log, set up at its first record: most runs log nothing at all."""

    def __init__(self, path: Path, max_bytes: int) -> None:
        super().__init__()
        self._path = path
        self._max_bytes = max_bytes
        self._file: logging.Handler | None = None

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self._file is None:
                # logging.handlers loads socket, pickle and queue; an allowed call needs none.
                from logging.handlers import RotatingFileHandler

                self._file = RotatingFileHandler(
                    self._path, maxBytes=self._max_bytes, backupCount=1, delay=True
                )
                self._file.setFormatter(self.formatter)
            self._file.emit(record)
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
        super().close()


def configure_logging(folder: Path) -> None:
    """Send diagnostics to a file: stderr is what the agent reads when the hook blocks a call."""
    logging.raiseExceptions = False
    handler: logging.Handler
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handler = _DebugLog(folder / DEBUG_LOG, MAX_DEBUG_BYTES)
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    root.addHandler(handler)


def build_hook(env: Mapping[str, str]) -> GuardHook:
    """The hook as it runs for real; ConfigError means the config file is unusable."""
    config = load_config(env=env)
    project = env.get("CLAUDE_PROJECT_DIR", "")
    machine = Machine(
        bash=BashScanner(env=env, shell=env.get("SHELL") or "bash"),
        project_dir=Path(project) if os.path.isabs(project) else None,
        import_roots=_import_roots(env),
        trusted_roots=(PLUGIN_ROOT / "src",),
    )
    engine = GuardEngine(ApiClassTable.load().lookup, config, machine)
    return GuardHook(engine, AuditLog(state_folder(env) / AUDIT_LOG))


def main() -> int:
    os.umask(0o077)  # the logs hold paths and error text, so only the user may read them
    configure_logging(state_folder(os.environ))
    try:
        raw = sys.stdin.read(MAX_INPUT_CHARS + 1)
        result = build_hook(os.environ).handle(raw)
    except ConfigError as error:
        logger.error("%s", error)
        result = HookResult(BLOCK, stderr=f"DaVinci Resolve guard: {error}. {FIX_CONFIG}")
    except Exception as error:
        logger.exception("the guard failed")
        detail = f"{type(error).__name__}: {error}"
        result = HookResult(
            BLOCK, stderr=f"DaVinci Resolve guard failed ({detail}); the call is blocked"
        )
    if result.stdout:
        sys.stdout.write(result.stdout + "\n")
    if result.stderr:
        sys.stderr.write(result.stderr + "\n")
    return result.exit_code


def _import_roots(env: Mapping[str, str]) -> tuple[Path, ...]:
    """Where `import helper` is looked up besides the script's own folder."""
    entries = env.get("PYTHONPATH", "").split(os.pathsep)
    return tuple(Path(entry) for entry in entries if os.path.isabs(entry))


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


if __name__ == "__main__":
    sys.exit(main())
