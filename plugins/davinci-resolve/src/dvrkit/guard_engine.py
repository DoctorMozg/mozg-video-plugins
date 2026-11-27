"""The guard's decision step: runs the scanners over one tool call and adds rules G7 and G9-G14."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from dvrkit.backup_gate import BackupGate, BackupStatus, Clock, describe_age
from dvrkit.guard_config import GuardConfig
from dvrkit.guard_types import ClassOf, Decision, Finding, Rule, ScanError, ScanResult
from dvrkit.scan_bash import BashScanner, Language
from dvrkit.scan_lua import LuaScanner
from dvrkit.scan_python import PythonScanner
from dvrkit.script_files import ScriptLoader, TextReader, read_text_file

logger = logging.getLogger(__name__)

COMMAND = "the command"
SCRIPT = "the script"
CALL = "the call"
# Monitor runs its command in the Bash environment, so the same rules must see it.
SHELL_TOOLS = frozenset({"Bash", "Monitor"})
# The pattern the hook registers; a full match keeps a tool like run_script_later out of it.
# A server is Resolve's when its name says so, whoever registered it, the plugin or the user.
WATCHED_TOOLS = re.compile(
    r"mcp__.*(?:[Dd]a[Vv]inci|[Rr]esolve).*__"
    r"(run_script|run_script_unsafe|launch_resolve|delete_dctl|delete_lut|generate_lut|update_dctl)"
)
MAX_LISTED = 8
MAX_MESSAGE = 300
MAX_WRITES_NAMED = 5
_HEADERS: dict[Decision, str] = {
    "deny": "DaVinci Resolve guard: blocked.",
    "ask": "DaVinci Resolve guard: needs the user's approval.",
}


@dataclass(frozen=True)
class ToolCall:
    """The part of a hook input the guard reads."""

    tool: str
    command: str | None = None
    script: str | None = None
    cwd: str | None = None


@dataclass(frozen=True)
class Located:
    """A finding and the text it was found in."""

    finding: Finding
    origin: str

    @property
    def where(self) -> str:
        line, origin = self.finding.line, self.origin
        if origin == CALL:
            return ""
        if origin.startswith("the "):
            return f"line {line} of {origin}" if line else origin
        return f"{origin} line {line}" if line else origin


@dataclass(frozen=True)
class Verdict:
    """What the guard says about one call; no findings means it has nothing to add."""

    findings: tuple[Located, ...] = ()
    unknown: tuple[str, ...] = ()

    @property
    def decision(self) -> Decision | None:
        """Deny beats ask; None leaves the call to Claude Code's normal permission flow."""
        if any(item.finding.decision == "deny" for item in self.findings):
            return "deny"
        return "ask" if self.findings else None

    @property
    def rules(self) -> tuple[Rule, ...]:
        return tuple(sorted({item.finding.rule for item in self.findings}, key=_rule_number))

    @property
    def reason(self) -> str:
        """The text the agent (and for an ask, the user) reads."""
        decision = self.decision
        if decision is None:
            return ""
        lines = [_HEADERS[decision]]
        for item in self.findings[:MAX_LISTED]:
            where = f" ({item.where})" if item.where else ""
            lines.append(f"- {item.finding.rule}{where}: {_clip(item.finding.message)}")
        if len(self.findings) > MAX_LISTED:
            lines.append(f"- ... and {len(self.findings) - MAX_LISTED} more")
        return "\n".join(lines)


@dataclass(frozen=True)
class Machine:
    """What the guard looks at on this computer; tests swap the parts for fakes."""

    bash: BashScanner = field(default_factory=BashScanner)
    read: TextReader = read_text_file
    clock: Clock = time.time
    project_dir: Path | None = None
    import_roots: tuple[Path, ...] = ()
    trusted_roots: tuple[Path, ...] = ()


class GuardEngine:
    """Combines the Bash, Python and Lua scanners and the backup gate into one verdict."""

    def __init__(
        self, classes: ClassOf, config: GuardConfig, machine: Machine | None = None
    ) -> None:
        if not isinstance(config, GuardConfig):
            raise TypeError(f"config must be a GuardConfig, got {type(config).__name__}")
        self._machine = machine if machine is not None else Machine()
        roots, project = config.render_roots, self._machine.project_dir
        self._python = PythonScanner(classes, roots, project)
        self._lua = LuaScanner(classes, roots, project)
        self._backups = BackupGate(config.backup_dir, config.backup_max_age, self._machine.clock)

    def check(self, call: ToolCall) -> Verdict:
        """Judge one tool call; whatever the guard cannot analyse is denied (rule G14)."""
        if not isinstance(call, ToolCall):
            raise TypeError(f"call must be a ToolCall, got {type(call).__name__}")
        try:
            return self._judge(call)
        except ScanError as error:
            logger.warning("cannot analyse a %s call: %s", call.tool, error)
            return _alone("G14", "deny", str(error))
        except Exception as error:
            logger.exception("the guard failed on a %s call", call.tool)
            detail = f"{type(error).__name__}: {error}"
            return _alone("G14", "deny", f"the guard failed on this call ({detail})")

    def _judge(self, call: ToolCall) -> Verdict:
        if call.tool in SHELL_TOOLS:
            return self._shell(call)
        watched = WATCHED_TOOLS.fullmatch(call.tool)
        if watched is None:
            return Verdict()
        action = watched.group(1)
        if action == "launch_resolve":
            return _alone("G11", "ask", _LAUNCH)
        if action in ("delete_dctl", "delete_lut"):
            return _alone(
                "G13", "deny", f"{action} deletes a file; deleting is the user's job here"
            )
        if action in _BEYOND_THE_SCAN:
            return _alone("G9", "ask", _BEYOND_THE_SCAN[action])
        return self._mcp_script(call, unsafe=action == "run_script_unsafe")

    def _shell(self, call: ToolCall) -> Verdict:
        if call.command is None and call.tool == "Monitor":
            return Verdict()  # a websocket watch has no command to read
        command = _required(call.command, f"the {call.tool} call has no command text")
        scan = self._machine.bash.scan(command, cwd=call.cwd)
        found = [Located(finding, COMMAND) for finding in scan.findings]
        cwd = Path(call.cwd) if call.cwd and Path(call.cwd).is_absolute() else None
        loader = ScriptLoader(
            self._machine.read,
            cwd=cwd,
            roots=self._machine.import_roots,
            trusted=self._machine.trusted_roots,
        )
        results = [
            (source.origin, self._scan(source.language, source.text, source.force, source.origin))
            for source in loader.sources(scan.scripts)
        ]
        return self._verdict(found, results)

    def _mcp_script(self, call: ToolCall, *, unsafe: bool) -> Verdict:
        script = _required(call.script, "the script call has no script text")
        # Text handed to run_script is a Resolve script whatever it mentions.
        result = self._scan("python", script, True, SCRIPT)
        found = [Located(Finding("G9", "ask", _UNSAFE), CALL)] if unsafe else []
        return self._verdict(found, [(SCRIPT, result)])

    def _scan(self, language: Language, text: str, force: bool, origin: str) -> ScanResult:
        scanner = self._python if language == "python" else self._lua
        try:
            return scanner.scan(text, force=force)
        except ScanError as error:
            raise ScanError(f"{origin}: {error}") from error

    def _verdict(self, found: list[Located], results: Iterable[tuple[str, ScanResult]]) -> Verdict:
        writes: set[str] = set()
        unknown: set[str] = set()
        for origin, result in results:
            found.extend(Located(finding, origin) for finding in result.findings)
            writes.update(result.writes)
            unknown.update(result.unknown)
        if writes:
            status = self._backups.status()
            if not status.fresh:
                found.append(Located(self._no_backup(writes, status), CALL))
        return Verdict(_ordered(found), tuple(sorted(unknown)))

    def _no_backup(self, writes: set[str], status: BackupStatus) -> Finding:
        named = sorted(writes)[:MAX_WRITES_NAMED]
        calls = ", ".join(named) + (", ..." if len(writes) > len(named) else "")
        folder = self._backups.directory
        have = (
            f"{folder} holds no backup"
            if status.newest is None
            else f"the newest backup in {folder} is {describe_age(status.newest.age)} old"
        )
        limit = describe_age(self._backups.max_age)
        message = (
            f"{calls} write to the project, but {have} (limit {limit}); run `dvr-backup` first"
        )
        return Finding("G7", "deny", message)


_UNSAFE = (
    "run_script_unsafe can read, write and run anything on this computer; "
    "run_script is enough unless the script needs files, the network or processes"
)
_LAUNCH = (
    "launch_resolve starts Resolve; after a crash `dvr-doctor recover` does it with the checks, "
    "otherwise Resolve is already running or was closed on purpose"
)
# Their text is code or a file body the scanners cannot read, so the user decides, as for G9.
_BEYOND_THE_SCAN = {
    "generate_lut": (
        "generate_lut runs its transform as Python that the guard cannot read, with every import "
        "allowed; the user decides whether it may run"
    ),
    "update_dctl": (
        "update_dctl writes or overwrites a file that Resolve compiles and runs; the user decides, "
        "and a new file name is safer than an overwrite"
    ),
}


def _alone(rule: Rule, decision: Decision, message: str) -> Verdict:
    return Verdict((Located(Finding(rule, decision, message), CALL),))


def _required(text: str | None, problem: str) -> str:
    if not isinstance(text, str):
        raise ScanError(problem)
    return text


def _rule_number(rule: Rule) -> int:
    return int(rule[1:])


def _ordered(found: Iterable[Located]) -> tuple[Located, ...]:
    """Deny before ask, then by rule number, so the most serious reason leads."""
    unique = {(item.finding, item.origin): item for item in found}
    return tuple(
        sorted(
            unique.values(),
            key=lambda item: (
                item.finding.decision != "deny",
                _rule_number(item.finding.rule),
                item.origin,
                item.finding.line or 0,
                item.finding.message,
            ),
        )
    )


def _clip(message: str) -> str:
    return message if len(message) <= MAX_MESSAGE else message[: MAX_MESSAGE - 3] + "..."
