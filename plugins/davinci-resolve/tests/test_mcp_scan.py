"""MCP scan: where Claude Code keeps server registrations, and which of them start Resolve's."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from conftest import FakeFiles
from dvrkit.mcp_scan import McpScan, McpScanner, Registration

HOME = Path("/home/user")
PROJECT = Path("/work/reel")
USER_FILE = HOME / ".claude.json"
PROJECT_FILE = PROJECT / ".mcp.json"
COMMAND = "/opt/resolve/bin/ResolveMCP"
RESOLVE = {"type": "stdio", "command": COMMAND, "args": [], "env": {}}
ELSEWHERE = {"type": "stdio", "command": "/Applications/DaVinci Resolve/ResolveMCP"}
FAL = {"type": "stdio", "command": "npx", "args": ["fal-mcp"]}
REMOTE = {"type": "http", "url": "https://example.com/mcp"}

Scan = Callable[..., McpScan]
FilesFactory = Callable[[Mapping[str, str]], FakeFiles]


def document(**parts: object) -> str:
    return json.dumps(parts)


def local(servers: object, project: Path = PROJECT) -> str:
    """The user file with the local-scope servers of one project."""
    return document(projects={str(project): {"mcpServers": servers}})


@pytest.fixture
def scan_of(fake_files: FilesFactory) -> Scan:
    def scan(
        files: Mapping[Path, str], *, read: Callable[[Path], str | None] | None = None
    ) -> McpScan:
        reader = read or fake_files({str(path): text for path, text in files.items()})
        return McpScanner(reader, home=HOME, project_dir=PROJECT).scan()

    return scan


class TestConstruction:
    @pytest.mark.parametrize(
        ("home", "project_dir", "named"),
        [
            (Path("relative/home"), PROJECT, "home"),
            (HOME, Path("relative/project"), "project_dir"),
        ],
    )
    def test_the_folders_must_be_absolute(self, home: Path, project_dir: Path, named: str) -> None:
        with pytest.raises(ValueError, match=rf"^{named} must be an absolute path"):
            McpScanner(lambda path: None, home=home, project_dir=project_dir)


class TestFindingRegistrations:
    def test_nothing_registered_is_an_empty_scan(self, scan_of: Scan) -> None:
        assert scan_of({}) == McpScan()

    def test_a_user_scope_server(self, scan_of: Scan) -> None:
        files = {USER_FILE: document(mcpServers={"davinci_resolve": RESOLVE})}
        assert scan_of(files).found == (
            Registration("user", "davinci_resolve", COMMAND, USER_FILE),
        )

    def test_a_local_scope_server_of_this_project(self, scan_of: Scan) -> None:
        files = {USER_FILE: local({"resolve": RESOLVE})}
        assert scan_of(files).found == (Registration("local", "resolve", COMMAND, USER_FILE),)

    def test_a_project_scope_server(self, scan_of: Scan) -> None:
        files = {PROJECT_FILE: document(mcpServers={"davinci_resolve": RESOLVE})}
        assert scan_of(files).found == (
            Registration("project", "davinci_resolve", COMMAND, PROJECT_FILE),
        )

    def test_all_scopes_are_reported_widest_first(self, scan_of: Scan) -> None:
        files = {
            USER_FILE: document(
                mcpServers={"a": RESOLVE},
                projects={str(PROJECT): {"mcpServers": {"b": RESOLVE}}},
            ),
            PROJECT_FILE: document(mcpServers={"c": RESOLVE}),
        }
        found = scan_of(files).found
        assert [(item.scope, item.name) for item in found] == [
            ("user", "a"),
            ("local", "b"),
            ("project", "c"),
        ]

    def test_local_servers_of_another_project_are_not_this_ones(self, scan_of: Scan) -> None:
        files = {USER_FILE: local({"resolve": RESOLVE}, project=Path("/work/other"))}
        assert scan_of(files) == McpScan()

    def test_servers_that_do_not_start_resolve_are_left_out(self, scan_of: Scan) -> None:
        servers = {"fal": FAL, "remote": REMOTE}
        files = {
            USER_FILE: document(mcpServers=servers),
            PROJECT_FILE: document(mcpServers=servers),
        }
        assert scan_of(files) == McpScan()

    def test_the_program_counts_wherever_resolve_is_installed(self, scan_of: Scan) -> None:
        files = {PROJECT_FILE: document(mcpServers={"studio": ELSEWHERE})}
        (found,) = scan_of(files).found
        assert found.command == "/Applications/DaVinci Resolve/ResolveMCP"

    @pytest.mark.parametrize(
        "command",
        [
            "/usr/bin/ResolveMCP-proxy",
            "/opt/ResolveMCP.bak",
            "x/ResolveMCP2",
            "/usr/bin/resolvemcp",
        ],
    )
    def test_a_program_with_another_name_is_another_program(
        self, scan_of: Scan, command: str
    ) -> None:
        files = {PROJECT_FILE: document(mcpServers={"proxy": {"command": command}})}
        assert scan_of(files) == McpScan()

    @pytest.mark.parametrize(
        "servers",
        [["not", "a", "map"], "text", None, {"x": "text"}, {"x": {"command": 5}}, {"x": {}}],
    )
    def test_shapes_nobody_documents_are_skipped_without_a_complaint(
        self, scan_of: Scan, servers: object
    ) -> None:
        files = {
            USER_FILE: document(mcpServers=servers, projects=[1]),
            PROJECT_FILE: local(servers),
        }
        assert scan_of(files) == McpScan()


class TestWhatCannotBeRead:
    def test_a_broken_user_file_is_a_problem_and_the_project_file_is_still_read(
        self, scan_of: Scan
    ) -> None:
        files = {USER_FILE: "{not json", PROJECT_FILE: document(mcpServers={"r": RESOLVE})}
        scan = scan_of(files)
        assert [item.scope for item in scan.found] == ["project"]
        (problem,) = scan.problems
        assert problem.startswith(f"{USER_FILE} is not valid JSON")

    @pytest.mark.parametrize("text", ["[1, 2]", '"text"', "null"])
    def test_a_file_that_is_not_an_object_is_a_problem(self, scan_of: Scan, text: str) -> None:
        scan = scan_of({PROJECT_FILE: text})
        assert scan.found == ()
        assert scan.problems == (f"{PROJECT_FILE} does not hold a JSON object",)

    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            (
                '{"mcpServers": {}, "mcpServers": ' + json.dumps({"r": RESOLVE}) + "}",
                "the key 'mcpServers' appears twice in one object",
            ),
            ('{"numStartups": NaN}', "NaN is not a finite JSON number"),
            ('{"numStartups": 1e999}', "1e999 is not a finite JSON number"),
            (
                '{"numStartups": 1' + "0" * 400 + "}",
                "100000000000... (401 characters) is not a finite JSON number",
            ),
        ],
        ids=["servers-twice", "nan", "1e999", "huge-int"],
    )
    def test_loose_json_is_a_problem_and_hides_nothing_silently(
        self, scan_of: Scan, text: str, problem: str
    ) -> None:
        scan = scan_of({USER_FILE: text, PROJECT_FILE: document(mcpServers={"r": RESOLVE})})
        assert [item.scope for item in scan.found] == ["project"]
        assert scan.problems == (f"{USER_FILE} is not valid JSON: {problem}",)

    def test_a_long_repeated_key_is_clipped_in_the_problem(self, scan_of: Scan) -> None:
        key = "k" * 5000
        (problem,) = scan_of({PROJECT_FILE: f'{{"{key}": 1, "{key}": 2}}'}).problems
        assert problem.endswith("…")
        assert len(problem) < len(str(PROJECT_FILE)) + 300

    def test_text_nested_too_deep_is_a_problem_not_a_crash(self, scan_of: Scan) -> None:
        scan = scan_of({PROJECT_FILE: "[" * 100_000})
        assert len(scan.problems) == 1
        assert "not valid JSON" in scan.problems[0]

    @pytest.mark.parametrize(
        "failure",
        [
            PermissionError(13, "Permission denied"),
            UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"),
        ],
        ids=["permission", "encoding"],
    )
    def test_a_file_that_cannot_be_read_is_a_problem(
        self, scan_of: Scan, failure: Exception
    ) -> None:
        def read(path: Path) -> str | None:
            if path == USER_FILE:
                raise failure
            return None

        scan = scan_of({}, read=read)
        assert scan.found == ()
        assert len(scan.problems) == 1
        assert scan.problems[0].startswith(f"cannot read {USER_FILE}")


class TestRegistration:
    @pytest.mark.parametrize(
        ("name", "watched"),
        [
            ("davinci_resolve", True),
            ("resolve", True),
            ("DaVinci", True),
            ("Resolve-Studio", True),
            # Claude Code turns a space into an underscore when it names the tools.
            ("DaVinci Resolve", True),
            ("mymcp", False),
            ("dvr", False),
            ("studio", False),
        ],
    )
    def test_the_guard_watches_a_server_by_its_name(self, name: str, watched: bool) -> None:
        assert Registration("user", name, "x", USER_FILE).watched is watched

    @pytest.mark.parametrize("scope", ["user", "local", "project"])
    def test_the_removal_command_names_the_scope(self, scope: str) -> None:
        item = Registration(scope, "davinci_resolve", "x", USER_FILE)
        assert item.removal == f"claude mcp remove davinci_resolve -s {scope}"

    def test_a_name_with_a_space_is_quoted_in_the_removal_command(self) -> None:
        item = Registration("user", "DaVinci Resolve", "x", USER_FILE)
        assert item.removal == "claude mcp remove 'DaVinci Resolve' -s user"
