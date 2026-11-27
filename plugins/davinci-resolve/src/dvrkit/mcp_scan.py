"""Where Claude Code keeps MCP server registrations, and which of them start Resolve's server."""

from __future__ import annotations

import logging
import shlex
from dataclasses import dataclass
from pathlib import Path

from dvrkit.guard_engine import WATCHED_TOOLS
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict
from dvrkit.text_files import OptionalReader

logger = logging.getLogger(__name__)

CLAUDE_JSON = ".claude.json"
PROJECT_FILE = ".mcp.json"
# Matched by program name, because Blackmagic's server may be registered from any install path.
SERVER_PROGRAM = "ResolveMCP"


@dataclass(frozen=True)
class Registration:
    """One registration of Resolve's server; `scope` is user, local or project, as `claude mcp`."""

    scope: str
    name: str
    command: str
    source: Path

    @property
    def watched(self) -> bool:
        """True when the guard hook would see this server's tool calls, going by its name."""
        return WATCHED_TOOLS.fullmatch(f"mcp__{self.name}__run_script") is not None

    @property
    def removal(self) -> str:
        return shlex.join(["claude", "mcp", "remove", self.name, "-s", self.scope])


@dataclass(frozen=True)
class McpScan:
    """What was found, and what could not be looked at: an unread file hides registrations."""

    found: tuple[Registration, ...] = ()
    problems: tuple[str, ...] = ()


class McpScanner:
    """Reads the user's Claude file and the project's `.mcp.json` for Blackmagic's server."""

    def __init__(self, read: OptionalReader, *, home: Path, project_dir: Path) -> None:
        for label, folder in (("home", home), ("project_dir", project_dir)):
            if not folder.is_absolute():
                raise ValueError(f"{label} must be an absolute path, got {str(folder)!r}")
        self._read = read
        self._user_file = home / CLAUDE_JSON
        self._project_dir = project_dir

    def scan(self) -> McpScan:
        problems: list[str] = []
        found: list[Registration] = []
        user = self._load(self._user_file, problems)
        found += self._registrations(user.get("mcpServers"), "user", self._user_file)
        projects = user.get("projects")
        mine = projects.get(str(self._project_dir)) if isinstance(projects, dict) else None
        if isinstance(mine, dict):
            found += self._registrations(mine.get("mcpServers"), "local", self._user_file)
        shared = self._project_dir / PROJECT_FILE
        project = self._load(shared, problems)
        found += self._registrations(project.get("mcpServers"), "project", shared)
        logger.info("found %d registration(s) of Resolve's MCP server", len(found))
        return McpScan(tuple(found), tuple(problems))

    def _load(self, path: Path, problems: list[str]) -> dict[str, object]:
        try:
            text = self._read(path)
        except (OSError, UnicodeDecodeError) as error:
            problems.append(f"cannot read {path}: {error}")
            return {}
        if text is None:
            return {}
        try:
            # A repeated `mcpServers` would hide the registrations of the copy a stock parser drops.
            data = loads_strict(text)
        except ValueError as error:
            problems.append(f"{path} is not valid JSON: {clipped(str(error))}")
            return {}
        if not isinstance(data, dict):
            problems.append(f"{path} does not hold a JSON object")
            return {}
        return data

    def _registrations(self, servers: object, scope: str, source: Path) -> list[Registration]:
        if not isinstance(servers, dict):
            return []
        found = []
        for name, spec in servers.items():
            command = spec.get("command") if isinstance(spec, dict) else None
            if isinstance(command, str) and Path(command).name == SERVER_PROGRAM:
                found.append(Registration(scope, str(name), command, source))
        return found
