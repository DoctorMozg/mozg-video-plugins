"""The throwaway plugin copy keeps the hooks and code of the real plugin and swaps in the stub."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

import pytest
from falkit.config import HOOK_LOG_NAME
from live_claude import stub_server
from live_claude.plugin_copy import (
    PLUGIN_ENTRIES,
    SERVER_KEY,
    THIS_PLUGIN,
    break_guard,
    build_plugin_copy,
    mcp_config_problems,
    run_guard,
)
from live_claude.stream_samples import PREFIX, SERVER

GUARD = "hooks/guard.py"
REAL_MCP = {"mcpServers": {"fal": {"type": "http", "url": "https://mcp.fal.ai/mcp-relay"}}}
# The entry as it stood before the sign-in; a copy that kept it would send a key to the real server.
KEYED_MCP = {
    "mcpServers": {
        "fal": {
            **REAL_MCP["mcpServers"]["fal"],
            "headers": {"Authorization": "Key ${user_config.fal_key}"},
        }
    }
}
FREE_CALL = {
    "hook_event_name": "PreToolUse",
    "tool_name": PREFIX + "search_models",
    "tool_use_id": "toolu_1",
    "tool_input": {"query": "video"},
    "cwd": "/tmp",
    "session_id": "s",
    "mcp_server": {"name": SERVER, "source": "plugin"},
}
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

Make = Callable[..., Path]
Json = dict[str, object]


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def lay_out_plugin(root: Path) -> Path:
    """A small plugin: the five entries a session needs, and three that it does not."""
    write(root, ".claude-plugin/plugin.json", '{"name": "fal-media"}')
    write(root, ".mcp.json", json.dumps(REAL_MCP))
    write(root, "bin/falkit", "#!/bin/sh\n")
    write(root, "data/tools.json", "{}")
    write(root, GUARD, "print('committed guard')\n")
    write(root, "hooks/hooks.json", "{}")
    write(root, "src/falkit/__init__.py", "")
    write(root, "src/falkit/__pycache__/x.cpython-311.pyc", "junk")
    write(root, "README.md", "readme")
    write(root, "skills/one/SKILL.md", "skill")
    write(root, "tests/test_x.py", "test")
    return root


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return lay_out_plugin(tmp_path / "source")


@pytest.fixture
def stub_log(tmp_path: Path) -> Path:
    return tmp_path / "stub.jsonl"


@pytest.fixture
def make(source: Path, tmp_path: Path, stub_log: Path) -> Make:
    counter = iter(range(100))

    def build(failures: Mapping[str, str] | None = None, ref: str | None = None) -> Path:
        destination = tmp_path / f"copy{next(counter)}"
        return build_plugin_copy(source, destination, stub_log, failures, ref)

    return build


def mcp_servers(copy: Path) -> dict[str, Json]:
    document = json.loads((copy / ".mcp.json").read_text(encoding="utf-8"))
    return cast("dict[str, Json]", document["mcpServers"])


def stub_args(copy: Path) -> list[str]:
    return cast("list[str]", mcp_servers(copy)[SERVER_KEY]["args"])


def git(repo: Path, *args: str) -> None:
    environment = {**os.environ, **GIT_ENV}
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, env=environment
    )


@pytest.fixture
def committed(tmp_path: Path) -> Path:
    """A plugin inside a git repo whose guard was edited after the commit."""
    repo = tmp_path / "repo"
    plugin = lay_out_plugin(repo / "plugins" / "fal-media")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    write(plugin, GUARD, "print('edited guard')\n")
    return plugin


class TestCopy:
    def test_the_code_a_session_needs_is_copied_and_the_rest_is_left_out(self, make: Make) -> None:
        copy = make()

        assert {entry.name for entry in copy.iterdir()} == {*PLUGIN_ENTRIES, ".mcp.json", "stub"}

    def test_bytecode_is_not_copied(self, make: Make) -> None:
        copy = make()

        assert not list(copy.rglob("*.pyc"))

    def test_the_hooks_are_those_of_the_source(self, make: Make, source: Path) -> None:
        copy = make()

        assert (copy / GUARD).read_text() == (source / GUARD).read_text()

    def test_the_source_mcp_config_is_left_alone(self, make: Make, source: Path) -> None:
        make()

        assert json.loads((source / ".mcp.json").read_text()) == REAL_MCP

    def test_the_only_server_is_the_stub_over_stdio_with_the_log_of_the_run(
        self, make: Make, stub_log: Path
    ) -> None:
        copy = make()

        server = mcp_servers(copy)[SERVER_KEY]
        assert list(mcp_servers(copy)) == [SERVER_KEY]
        assert (server["type"], server["command"]) == ("stdio", "python3")
        assert (stub_args(copy)[:1], stub_args(copy)[-2:]) == (["-I"], ["--log", str(stub_log)])

    def test_the_stub_of_the_copy_is_the_one_of_the_tests(self, make: Make) -> None:
        copy = make()

        assert (copy / "stub" / "stub_server.py").read_bytes() == Path(
            stub_server.__file__
        ).read_bytes()

    def test_the_copied_stub_answers_the_handshake(self, make: Make) -> None:
        copy = make()
        hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})

        done = subprocess.run(
            [
                "python3",
                "-I",
                str(copy / "stub" / "stub_server.py"),
                "--log",
                str(copy / "s.jsonl"),
            ],
            input=hello + "\n",
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )

        assert json.loads(done.stdout)["result"]["serverInfo"]["name"] == stub_server.SERVER_NAME

    def test_failures_become_flags_of_the_stub(self, make: Make) -> None:
        copy = make(failures={"submit_job": "policy", "run_model": "server"})

        assert stub_args(copy)[-4:] == [
            "--fail",
            "submit_job=policy",
            "--fail",
            "run_model=server",
        ]

    def test_a_copy_of_the_real_plugin_has_no_key_and_no_route_to_fal(self, make: Make) -> None:
        assert mcp_config_problems(make()) == []


class TestRefusals:
    def test_a_folder_that_is_not_a_plugin_is_refused(self, tmp_path: Path, stub_log: Path) -> None:
        with pytest.raises(ValueError, match=r"no \.claude-plugin/plugin\.json"):
            build_plugin_copy(tmp_path, tmp_path / "copy", stub_log)

    def test_a_run_never_reuses_a_folder(self, make: Make, source: Path, tmp_path: Path) -> None:
        taken = tmp_path / "taken"
        taken.mkdir()

        with pytest.raises(FileExistsError, match="a run gets a folder of its own"):
            build_plugin_copy(source, taken, tmp_path / "s.jsonl")

    def test_a_tool_the_stub_does_not_offer_cannot_be_made_to_fail(self, make: Make) -> None:
        with pytest.raises(ValueError, match="no tool named make_coffee"):
            make(failures={"make_coffee": "server"})

    def test_a_failure_kind_the_stub_does_not_know_is_refused(self, make: Make) -> None:
        with pytest.raises(ValueError, match="unknown failure kinds boom"):
            make(failures={"submit_job": "boom"})

    def test_a_refused_copy_leaves_no_folder_behind(self, source: Path, tmp_path: Path) -> None:
        copy = tmp_path / "copy"

        with pytest.raises(ValueError, match="no tool named"):
            build_plugin_copy(source, copy, tmp_path / "s.jsonl", {"make_coffee": "server"})

        assert not copy.exists()


class TestFromGit:
    def test_a_ref_gives_the_committed_files_and_not_the_edit_in_the_tree(
        self, committed: Path, tmp_path: Path
    ) -> None:
        copy = build_plugin_copy(committed, tmp_path / "c", tmp_path / "s.jsonl", ref="HEAD")

        assert (copy / GUARD).read_text() == "print('committed guard')\n"

    def test_without_a_ref_the_tree_as_it_is_now_is_copied(
        self, committed: Path, tmp_path: Path
    ) -> None:
        copy = build_plugin_copy(committed, tmp_path / "c", tmp_path / "s.jsonl")

        assert (copy / GUARD).read_text() == "print('edited guard')\n"

    def test_a_ref_copy_has_the_same_entries_as_a_tree_copy(
        self, committed: Path, tmp_path: Path
    ) -> None:
        from_ref = build_plugin_copy(committed, tmp_path / "a", tmp_path / "s.jsonl", ref="HEAD")
        from_tree = build_plugin_copy(committed, tmp_path / "b", tmp_path / "s.jsonl")

        names = {entry.name for entry in from_ref.iterdir()}
        assert names == {entry.name for entry in from_tree.iterdir()}

    def test_a_ref_that_does_not_exist_stops_the_copy(
        self, committed: Path, tmp_path: Path
    ) -> None:
        with pytest.raises(subprocess.CalledProcessError):
            build_plugin_copy(committed, tmp_path / "c", tmp_path / "s.jsonl", ref="no-such-ref")


class TestConfigProblems:
    @staticmethod
    def problems(tmp_path: Path, config: object) -> list[str]:
        write(tmp_path, ".mcp.json", json.dumps(config))
        return mcp_config_problems(tmp_path)

    def test_the_config_of_the_real_plugin_is_refused_as_a_remote_server(
        self, tmp_path: Path
    ) -> None:
        assert self.problems(tmp_path, REAL_MCP) == [
            "server 'fal' is not a plain stdio one",
            "the config mentions 'mcp.fal.ai'",
        ]

    def test_a_config_that_carries_a_key_header_is_refused_on_every_count(
        self, tmp_path: Path
    ) -> None:
        found = " ".join(self.problems(tmp_path, KEYED_MCP))

        assert "not a plain stdio one" in found
        assert "'Authorization'" in found
        assert "'user_config'" in found
        assert "'mcp.fal.ai'" in found

    def test_a_second_server_is_refused(self, tmp_path: Path) -> None:
        stdio = {"type": "stdio", "command": "python3", "args": []}

        found = self.problems(tmp_path, {"mcpServers": {"fal": stdio, "other": stdio}})

        assert found == ["servers are ['fal', 'other'], not just 'fal'"]

    def test_a_stdio_server_with_a_url_is_refused(self, tmp_path: Path) -> None:
        server = {"type": "stdio", "command": "x", "url": "http://localhost:1"}

        assert self.problems(tmp_path, {"mcpServers": {"fal": server}}) == [
            "server 'fal' is not a plain stdio one"
        ]

    def test_a_config_without_servers_is_refused(self, tmp_path: Path) -> None:
        assert self.problems(tmp_path, {}) == ["servers are [], not just 'fal'"]

    def test_a_plain_stdio_stub_is_accepted(self, tmp_path: Path) -> None:
        server = {"type": "stdio", "command": "python3", "args": ["-I", "stub.py"]}

        assert self.problems(tmp_path, {"mcpServers": {"fal": server}}) == []


class TestGuard:
    @pytest.fixture(scope="class")
    def real_copy(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        root = tmp_path_factory.mktemp("real")
        return build_plugin_copy(THIS_PLUGIN, root / "copy", root / "stub.jsonl")

    def test_the_guard_of_a_copy_leaves_a_free_call_to_claude_code_in_a_bare_environment(
        self, real_copy: Path, tmp_path: Path
    ) -> None:
        done = run_guard(real_copy, "pre", FREE_CALL, tmp_path / "home")

        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
        log = (tmp_path / "home" / HOOK_LOG_NAME).read_text(encoding="utf-8")
        assert "search_models: no decision by free" in log

    def test_a_broken_guard_exits_one_with_a_message_and_prints_no_decision(
        self, tmp_path: Path, source: Path
    ) -> None:
        copy = build_plugin_copy(source, tmp_path / "c", tmp_path / "s.jsonl")

        break_guard(copy)
        done = run_guard(copy, "pre", FREE_CALL, tmp_path / "home")

        assert (done.returncode, done.stdout) == (1, "")
        assert "guard crashed on purpose" in done.stderr

    def test_breaking_one_copy_leaves_the_source_whole(self, tmp_path: Path, source: Path) -> None:
        copy = build_plugin_copy(source, tmp_path / "c", tmp_path / "s.jsonl")

        break_guard(copy)

        assert (source / GUARD).read_text() == "print('committed guard')\n"
