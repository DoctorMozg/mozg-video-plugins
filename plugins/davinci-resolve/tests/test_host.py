"""Machine facts: which process is Resolve, who listens where, free disk and helper tools."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import pytest
from dvrkit.commands import CommandError
from dvrkit.host import (
    Listener,
    Process,
    SystemHost,
    describe_pids,
    is_resolve_gui,
    parse_listeners,
    parse_processes,
)
from resolve_fakes.runner import ScriptedRunner

PS = """\
      1 /sbin/init
2164576 /usr/lib/systemd/systemd-resolved
2996976 /opt/resolve/bin/resolve
2997908 fuscript -s
3524373 /opt/resolve/bin/ResolvePython -u /opt/resolve/bin/ResolveMCP
1788748 /usr/bin/zsh -c grep /opt/resolve/bin/resolve notes.txt
"""

# Shaped like `ss -ltnpH` on the machine where Resolve was measured: "GUI Thread" holds a space.
SHARED_SOCKET = '("fuscript",pid=2997908,fd=104),("GUI Thread",pid=2996976,fd=104)'
SS = f"""\
LISTEN 0 128  0.0.0.0:1144  0.0.0.0:* users:(("fuscript",pid=2997908,fd=3))
LISTEN 0 128  0.0.0.0:15000 0.0.0.0:* users:({SHARED_SOCKET})
LISTEN 0 128  127.0.0.1:631 0.0.0.0:*
LISTEN 0 128  [::1]:631     [::]:*
LISTEN 0 4096 [::]:49152    [::]:*    users:(("cupsd",pid=812,fd=7))
"""


class TestParseProcesses:
    def test_each_line_gives_a_pid_and_its_command_line(self) -> None:
        processes = parse_processes(PS)

        mcp_runner = "/opt/resolve/bin/ResolvePython -u /opt/resolve/bin/ResolveMCP"
        assert Process(2996976, "/opt/resolve/bin/resolve") in processes
        assert Process(3524373, mcp_runner) in processes
        assert len(processes) == 6

    def test_padding_around_the_command_line_is_dropped(self) -> None:
        assert parse_processes("  12 /bin/y -x   \n") == [Process(12, "/bin/y -x")]

    def test_lines_without_a_numeric_pid_are_skipped(self) -> None:
        assert parse_processes("\nPID COMMAND\n  abc /bin/x\n 12\n 34 /bin/y\n") == [
            Process(34, "/bin/y")
        ]

    def test_nothing_in_gives_nothing_out(self) -> None:
        assert parse_processes("") == []


class TestDescribePids:
    def test_one_process_is_named_by_its_pid(self) -> None:
        assert describe_pids([Process(4242, "/opt/resolve/bin/resolve")]) == "pid 4242"

    def test_several_are_listed_in_the_order_given(self) -> None:
        processes = [Process(7, "a"), Process(300, "b"), Process(12, "c")]

        assert describe_pids(processes) == "pid 7, 300, 12"

    def test_no_processes_is_refused_rather_than_named_empty(self) -> None:
        with pytest.raises(ValueError, match="no processes"):
            describe_pids([])


class TestIsResolveGui:
    @pytest.mark.parametrize(
        "args",
        ["/opt/resolve/bin/resolve", "/opt/resolve/bin/resolve -nogui", "/home/me/dr/bin/resolve"],
    )
    def test_the_program_in_a_bin_folder_is_the_gui(self, args: str) -> None:
        assert is_resolve_gui(Process(1, args))

    @pytest.mark.parametrize(
        "args",
        [
            "/opt/resolve/bin/ResolveMCP",
            "/opt/resolve/bin/ResolvePython -u /opt/resolve/bin/ResolveMCP",
            "fuscript -s",
            "/usr/lib/systemd/systemd-resolved",
            "./resolve",
            "resolve",
            "/opt/resolve/libs/resolve",
            "/usr/bin/zsh -c grep /opt/resolve/bin/resolve notes.txt",
            "",
            "   ",
        ],
        ids=[
            "mcp",
            "mcp runner",
            "script server",
            "dns resolver",
            "relative",
            "bare",
            "not in a bin folder",
            "a shell",
            "no command",
            "blank command",
        ],
    )
    def test_look_alikes_are_not(self, args: str) -> None:
        assert not is_resolve_gui(Process(1, args))


class TestParseListeners:
    def test_address_port_and_owners_are_read_from_each_line(self) -> None:
        assert parse_listeners(SS) == [
            Listener("0.0.0.0", 1144, ("fuscript",)),
            Listener("0.0.0.0", 15000, ("fuscript", "GUI Thread")),
            Listener("127.0.0.1", 631),
            Listener("[::1]", 631),
            Listener("[::]", 49152, ("cupsd",)),
        ]

    def test_an_owner_named_twice_is_listed_once(self) -> None:
        owners = '("fuscript",pid=1,fd=3),("fuscript",pid=2,fd=3)'
        line = f"LISTEN 0 128 0.0.0.0:1144 0.0.0.0:* users:({owners})"

        assert parse_listeners(line) == [Listener("0.0.0.0", 1144, ("fuscript",))]

    def test_an_empty_users_column_names_no_owner(self) -> None:
        assert parse_listeners("LISTEN 0 128 0.0.0.0:1144 0.0.0.0:* users:()") == [
            Listener("0.0.0.0", 1144)
        ]

    @pytest.mark.parametrize(
        "line",
        [
            "State Recv-Q Send-Q Local Address:Port Peer Address:Port",
            "UNCONN 0 0 0.0.0.0:1144 0.0.0.0:*",
            "LISTEN 0 4096",
            "LISTEN 0 4096 nocolon 0.0.0.0:*",
            "LISTEN 0 4096 0.0.0.0:http 0.0.0.0:*",
            "LISTEN 0 4096 :80 0.0.0.0:*",
            "",
        ],
        ids=["header", "udp", "short", "no colon", "named port", "no address", "blank"],
    )
    def test_lines_that_are_not_a_listener_are_skipped(self, line: str) -> None:
        assert parse_listeners(line) == []

    @pytest.mark.parametrize(
        ("address", "exposed"),
        [
            ("0.0.0.0", True),
            ("*", True),
            ("[::]", True),
            ("192.168.1.5", True),
            ("127.0.0.1", False),
            ("127.0.0.53%lo", False),
            ("[::1]", False),
            ("[::1%lo]", False),
            ("[fe80::1%eth0]", True),
            ("[::ffff:127.0.0.1]", False),
        ],
    )
    def test_only_loopback_addresses_are_safe_from_the_network(
        self, address: str, exposed: bool
    ) -> None:
        assert Listener(address, 1144).exposed is exposed

    @pytest.mark.parametrize(
        ("owners", "maybe"),
        [
            ((), True),
            (("fuscript",), True),
            (("GUI Thread",), True),
            (("resolve",), True),
            (("cupsd", "fuscript"), True),
            (("cupsd",), False),
            (("ResolveMCP",), False),
        ],
        ids=["unknown", "script server", "gui", "gui name", "shared", "someone else", "mcp"],
    )
    def test_a_socket_is_resolves_unless_ss_names_other_owners(
        self, owners: tuple[str, ...], maybe: bool
    ) -> None:
        assert Listener("0.0.0.0", 15000, owners).maybe_resolves is maybe


class TestSystemHost:
    def test_only_the_gui_is_reported_as_resolve(self) -> None:
        runner = ScriptedRunner(by_program={"ps": PS})

        processes = SystemHost(run=runner).resolve_processes()

        assert processes == [Process(2996976, "/opt/resolve/bin/resolve")]
        assert runner.calls[0][0] == ("ps", "-eo", "pid=,args=")

    def test_listeners_come_from_ss(self) -> None:
        runner = ScriptedRunner(by_program={"ss": SS})

        listeners = SystemHost(run=runner).listeners()

        assert Listener("0.0.0.0", 1144, ("fuscript",)) in listeners
        # TCP only, numeric ports, no header line, owners shown: the parser relies on all four.
        assert runner.calls[0][0] == ("ss", "-ltnpH")

    def test_a_missing_ps_is_an_error_not_an_empty_list(self) -> None:
        host = SystemHost(run=ScriptedRunner(failure=FileNotFoundError("ps")))

        with pytest.raises(CommandError, match="ps could not run"):
            host.resolve_processes()

    def test_a_failing_ss_names_the_program(self) -> None:
        failure = subprocess.CalledProcessError(1, ["ss"], stderr="denied")
        host = SystemHost(run=ScriptedRunner(failure=failure))

        with pytest.raises(CommandError, match=r"ss failed \(denied\)"):
            host.listeners()


class TestFreeBytes:
    def test_the_volume_of_an_existing_folder_is_asked(self, tmp_path: Path) -> None:
        asked: list[Path] = []

        def usage(path: Path) -> tuple[int, int, int]:
            asked.append(path)
            return (100, 40, 60)

        assert SystemHost(disk_usage=usage).free_bytes(tmp_path) == 60
        assert asked == [tmp_path]

    def test_a_folder_that_does_not_exist_yet_uses_its_nearest_parent(self, tmp_path: Path) -> None:
        asked: list[Path] = []

        def usage(path: Path) -> tuple[int, int, int]:
            asked.append(path)
            return (1, 1, 7)

        host = SystemHost(disk_usage=usage)

        assert host.free_bytes(tmp_path / "renders" / "v1") == 7
        assert asked == [tmp_path]

    def test_a_path_with_no_existing_parent_but_the_root_still_answers(self) -> None:
        asked: list[Path] = []

        def usage(path: Path) -> tuple[int, int, int]:
            asked.append(path)
            return (1, 1, 5)

        assert SystemHost(disk_usage=usage).free_bytes(Path("/no/such/folder/at/all")) == 5
        assert asked == [Path("/")]


class TestTool:
    def test_a_program_that_is_not_installed_is_none(self) -> None:
        host = SystemHost(which=lambda name: None)

        assert host.tool("ffmpeg", "-version") is None

    def test_presence_alone_needs_no_version_flag(self) -> None:
        runner = ScriptedRunner("never asked")
        host = SystemHost(run=runner, which=lambda name: f"/usr/bin/{name}")

        tool = host.tool("xwininfo")

        assert tool is not None
        assert (tool.name, tool.path, tool.version) == ("xwininfo", Path("/usr/bin/xwininfo"), None)
        assert runner.calls == []

    def test_the_first_line_of_the_version_output_is_kept(self) -> None:
        runner = ScriptedRunner(
            by_program={"/usr/bin/ffmpeg": "ffmpeg version 6.1.1\nbuilt with gcc\n"}
        )
        host = SystemHost(run=runner, which=lambda name: f"/usr/bin/{name}")

        tool = host.tool("ffmpeg", "-version")

        assert tool is not None
        assert tool.version == "ffmpeg version 6.1.1"
        assert runner.calls[0][0] == ("/usr/bin/ffmpeg", "-version")

    @pytest.mark.parametrize("output", ["", "\n", "   \n"], ids=["empty", "newline", "blank"])
    def test_a_silent_version_flag_leaves_the_version_unknown(
        self, output: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        runner = ScriptedRunner(by_program={"/usr/bin/jq": output})
        host = SystemHost(run=runner, which=lambda name: f"/usr/bin/{name}")

        with caplog.at_level(logging.WARNING):
            tool = host.tool("jq", "--version")

        assert tool is not None
        assert tool.version is None

    def test_a_version_flag_that_fails_still_finds_the_tool(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        failure = subprocess.CalledProcessError(2, ["x"], stderr="bad flag")
        runner = ScriptedRunner(by_program={"/usr/bin/ffprobe": failure})
        host = SystemHost(run=runner, which=lambda name: f"/usr/bin/{name}")

        with caplog.at_level(logging.WARNING):
            tool = host.tool("ffprobe", "-version")

        assert tool is not None
        assert tool.version is None
        assert "cannot read the version of ffprobe" in caplog.text
