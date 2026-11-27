"""Machine judgements: each check turns what was read into ok, warn, fail or skip with a fix."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.checks_machine import (
    FAIL_FREE,
    WARN_FREE,
    judge_dialog,
    judge_disk,
    judge_ports,
    judge_process,
    judge_tools,
)
from dvrkit.host import Listener, Process, Tool
from dvrkit.readings import Read, Unread
from dvrkit.report import Level
from dvrkit.sizes import GIB

GUI = Process(2996976, "/opt/resolve/bin/resolve")


class TestProcess:
    def test_a_running_resolve_is_ok_and_named_by_pid(self) -> None:
        check = judge_process(Read([GUI, Process(7, "/x/bin/resolve")]), scripting_answers=True)

        assert (check.level, check.detail) == (Level.OK, "Resolve is running (pid 2996976, 7)")

    def test_no_process_and_no_answer_means_it_is_not_running(self) -> None:
        check = judge_process(Read([]), scripting_answers=False)

        assert check.level is Level.FAIL
        assert check.detail == "Resolve is not running"
        assert check.fix is not None
        assert "dvr-doctor recover" in check.fix

    def test_no_process_but_a_scripting_answer_is_only_a_warning(self) -> None:
        check = judge_process(Read([]), scripting_answers=True)

        assert check.level is Level.WARN
        assert "path with a space" in check.detail

    def test_a_process_list_that_could_not_be_read_is_a_warning(self) -> None:
        check = judge_process(Unread("ps failed (exit code 1)"), scripting_answers=False)

        assert (check.level, check.detail) == (
            Level.WARN,
            "cannot list processes: ps failed (exit code 1)",
        )


def socket(address: str, port: int, *owners: str) -> Listener:
    return Listener(address, port, owners)


class TestPorts:
    def test_a_script_server_on_loopback_only_is_ok(self) -> None:
        listeners = Read([socket("127.0.0.1", 1144, "fuscript")])

        assert judge_ports(listeners, resolve_running=True).level is Level.OK

    def test_the_wildcard_address_exposes_the_server_and_every_exposed_port_is_named(self) -> None:
        listeners = Read(
            [
                socket("0.0.0.0", 1144, "fuscript"),
                socket("[::]", 1144, "fuscript"),
                socket("0.0.0.0", 15000, "fuscript", "GUI Thread"),
                socket("0.0.0.0", 49152, "fuscript"),
                socket("127.0.0.1", 631, "cupsd"),
            ]
        )

        check = judge_ports(listeners, resolve_running=True)

        assert check.level is Level.WARN
        assert "(0.0.0.0:1144, 0.0.0.0:15000, 0.0.0.0:49152, [::]:1144)" in check.detail
        assert check.fix is not None
        assert "python-script-server-open-port" in check.fix

    def test_one_address_and_port_held_by_several_sockets_is_named_once(self) -> None:
        listeners = Read([socket("0.0.0.0", 1144, "fuscript"), socket("0.0.0.0", 1144, "fuscript")])

        detail = judge_ports(listeners, resolve_running=True).detail

        assert detail.count("0.0.0.0:1144") == 1

    def test_a_socket_whose_owner_is_not_resolve_is_not_resolves(self) -> None:
        listeners = Read([socket("127.0.0.1", 1144, "fuscript"), socket("0.0.0.0", 15000, "nginx")])

        assert judge_ports(listeners, resolve_running=True).level is Level.OK

    def test_a_socket_with_unknown_owners_is_given_the_benefit_of_the_doubt(self) -> None:
        listeners = Read([socket("0.0.0.0", 1144)])

        assert judge_ports(listeners, resolve_running=True).level is Level.WARN

    def test_other_exposed_ports_are_none_of_this_check(self) -> None:
        listeners = Read([socket("127.0.0.1", 1144, "fuscript"), socket("0.0.0.0", 8080)])

        assert judge_ports(listeners, resolve_running=True).level is Level.OK

    def test_a_running_resolve_with_nothing_on_the_script_port_fails(self) -> None:
        check = judge_ports(Read([socket("0.0.0.0", 8080)]), resolve_running=True)

        assert check.level is Level.FAIL
        assert "nothing listens on port 1144" in check.detail
        assert check.fix is not None
        assert "External scripting" in check.fix

    def test_the_script_port_held_by_another_program_counts_as_nothing(self) -> None:
        check = judge_ports(Read([socket("0.0.0.0", 1144, "python3")]), resolve_running=True)

        assert check.level is Level.FAIL

    def test_without_a_running_resolve_silence_is_expected(self) -> None:
        check = judge_ports(Read([]), resolve_running=False)

        assert (check.level, check.detail) == (Level.SKIP, "Resolve is not running")

    def test_a_socket_list_that_could_not_be_read_is_a_warning(self) -> None:
        check = judge_ports(Unread("ss could not run (missing)"), resolve_running=True)

        assert (check.level, check.detail) == (
            Level.WARN,
            "cannot list sockets: ss could not run (missing)",
        )


class TestDialog:
    def test_no_dialog_is_ok(self) -> None:
        assert judge_dialog(Read(False)).level is Level.OK

    def test_an_open_dialog_fails_and_the_fix_is_for_a_person(self) -> None:
        check = judge_dialog(Read(True))

        assert check.level is Level.FAIL
        assert check.fix is not None
        assert "ask the user to dismiss it" in check.fix

    def test_a_probe_that_cannot_look_is_never_reported_as_no_dialog(self) -> None:
        check = judge_dialog(Unread("cannot look for dialogs: xwininfo could not run (missing)"))

        assert check.level is Level.WARN
        assert check.detail.startswith("cannot look for dialogs: xwininfo could not run")
        assert "would look like a quiet one" in check.detail
        assert check.fix is not None
        assert "x11-utils" in check.fix


class TestDisk:
    @pytest.mark.parametrize(
        ("free", "level"),
        [
            (WARN_FREE, Level.OK),
            (WARN_FREE - 1, Level.WARN),
            (FAIL_FREE, Level.WARN),
            (FAIL_FREE - 1, Level.FAIL),
            (0, Level.FAIL),
        ],
        ids=["at warn limit", "below warn limit", "at fail limit", "below fail limit", "empty"],
    )
    def test_the_levels_change_exactly_at_the_limits(self, free: int, level: Level) -> None:
        assert judge_disk({Path("/data"): Read(free)}).level is level

    @pytest.mark.parametrize(
        ("gib", "level"),
        [(20, Level.OK), (19.9, Level.WARN), (5, Level.WARN), (4.9, Level.FAIL)],
    )
    def test_below_20_gib_warns_and_below_5_gib_fails(self, gib: float, level: Level) -> None:
        # The limits are what the user is told, so they are pinned in numbers here.
        assert judge_disk({Path("/data"): Read(int(gib * GIB))}).level is level

    def test_the_free_space_is_shown_in_gib_per_folder(self) -> None:
        check = judge_disk({Path("/a"): Read(51 * GIB + GIB // 5), Path("/b"): Read(30 * GIB)})

        assert check.detail == "/a: 51.2 GiB free; /b: 30.0 GiB free"
        assert check.fix is None

    def test_the_worst_folder_sets_the_level_and_all_are_listed(self) -> None:
        check = judge_disk({Path("/a"): Read(100 * GIB), Path("/b"): Read(GIB)})

        assert check.level is Level.FAIL
        assert check.detail == "/a: 100.0 GiB free; /b: 1.0 GiB free"
        assert check.fix is not None
        assert "user's job" in check.fix

    def test_a_folder_that_could_not_be_measured_is_a_warning_with_its_reason(self) -> None:
        check = judge_disk({Path("/a"): Unread("Permission denied"), Path("/b"): Read(100 * GIB)})

        assert check.level is Level.WARN
        assert check.detail == "/a: Permission denied; /b: 100.0 GiB free"

    def test_no_folders_means_nothing_to_measure(self) -> None:
        assert judge_disk({}).level is Level.SKIP


def tool(name: str, version: str | None) -> Tool:
    return Tool(name, Path("/usr/bin") / name, version)


@pytest.fixture
def tools() -> dict[str, Tool | None]:
    return {
        "ffmpeg": tool("ffmpeg", "ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023"),
        "ffprobe": tool("ffprobe", "ffprobe version 6.1.1-3ubuntu5 Copyright (c) 2007-2023"),
        "xwininfo": tool("xwininfo", None),
        "jq": tool("jq", "jq-1.7"),
        "claude": tool("claude", "2.1.303 (Claude Code)"),
    }


class TestTools:
    def test_everything_installed_is_ok_and_shows_the_media_tool_versions(
        self, tools: dict[str, Tool | None]
    ) -> None:
        check = judge_tools(tools)

        assert (check.level, check.detail) == (Level.OK, "ffmpeg 6.1.1, ffprobe 6.1.1")
        assert check.fix is None

    @pytest.mark.parametrize("name", ["ffmpeg", "ffprobe"])
    def test_a_missing_media_tool_fails_with_an_install_hint(
        self, tools: dict[str, Tool | None], name: str
    ) -> None:
        tools[name] = None

        check = judge_tools(tools)

        assert check.level is Level.FAIL
        assert f"{name} is not installed" in check.detail
        assert check.fix == "install ffmpeg, which provides ffmpeg and ffprobe"

    def test_a_tool_absent_from_the_mapping_counts_as_not_installed(self) -> None:
        check = judge_tools({})

        assert check.level is Level.FAIL
        assert "ffmpeg is not installed" in check.detail
        assert "ffprobe is not installed" in check.detail

    @pytest.mark.parametrize(
        ("name", "said"),
        [("xwininfo", "x11-utils"), ("jq", "every Bash call")],
    )
    def test_a_missing_helper_is_only_a_warning_that_says_what_is_lost(
        self, tools: dict[str, Tool | None], name: str, said: str
    ) -> None:
        tools[name] = None

        check = judge_tools(tools)

        assert check.level is Level.WARN
        assert said in check.detail
        assert check.fix is None

    def test_a_missing_claude_cannot_be_checked(self, tools: dict[str, Tool | None]) -> None:
        tools["claude"] = None

        check = judge_tools(tools)

        assert check.level is Level.WARN
        assert "claude is not on PATH" in check.detail

    def test_a_claude_that_prints_no_version_cannot_be_checked(
        self, tools: dict[str, Tool | None]
    ) -> None:
        tools["claude"] = tool("claude", None)

        assert "version of claude could not be read" in judge_tools(tools).detail

    @pytest.mark.parametrize(
        ("version", "level"),
        [
            ("2.1.294 (Claude Code)", Level.WARN),
            ("2.0.999", Level.WARN),
            ("2.1", Level.WARN),
            ("1.9.9", Level.WARN),
            ("2.1.295 (Claude Code)", Level.OK),
            ("2.2.0", Level.OK),
            ("3.0.1", Level.OK),
            # Compared as numbers: as text, "2.1.1000" and "10.0.0" would sort before "2.1.295".
            ("2.1.1000", Level.OK),
            ("10.0.0", Level.OK),
        ],
    )
    def test_claude_must_be_new_enough_for_hooks_that_block_on_failure(
        self, tools: dict[str, Tool | None], version: str, level: Level
    ) -> None:
        tools["claude"] = tool("claude", version)

        assert judge_tools(tools).level is level

    def test_an_old_claude_names_both_versions(self, tools: dict[str, Tool | None]) -> None:
        tools["claude"] = tool("claude", "2.1.294 (Claude Code)")

        detail = judge_tools(tools).detail

        assert "Claude Code 2.1.294 is older than 2.1.295" in detail

    def test_a_failure_outweighs_warnings_and_every_problem_is_listed(
        self, tools: dict[str, Tool | None]
    ) -> None:
        tools["ffprobe"] = None
        tools["jq"] = None

        check = judge_tools(tools)

        assert check.level is Level.FAIL
        assert check.detail.count(";") == 1
        assert "ffprobe is not installed" in check.detail
        assert "jq is missing" in check.detail

    def test_a_tool_without_a_version_number_is_shown_by_name(
        self, tools: dict[str, Tool | None]
    ) -> None:
        tools["ffmpeg"] = tool("ffmpeg", "n-snapshot")

        assert judge_tools(tools).detail == "ffmpeg, ffprobe 6.1.1"
