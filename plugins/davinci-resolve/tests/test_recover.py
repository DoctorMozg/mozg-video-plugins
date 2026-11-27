"""Starting Resolve after a crash: when it refuses, what it waits for and what it reports."""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import FRESH, NOW, ManualTime, Rig, ScriptedConnect, ScriptedProbe
from crash_factory import PROGRAM, SEGV, crash_at
from dvrkit.crashes import CrashRecord
from dvrkit.doctor import Doctor
from dvrkit.errors import ResolveError
from dvrkit.host import Listener, Process
from dvrkit.launcher import SystemLauncher
from dvrkit.readings import Read, Unread
from dvrkit.recover import (
    MAX_CRASH_AGE,
    MIN_UPTIME,
    RecoveryResult,
    RecoverySettings,
    RecoveryTools,
    check_crash,
    refuse_if_running,
)
from dvrkit.session import UNTITLED
from log_factory import make_line
from resolve_fakes import FakeManager, FakeProject, FakeResolve, as_api
from resolve_fakes.host import FakeHost, ScriptedHost

DIALOG = "a dialog is open in Resolve and freezes its scripting until a person dismisses it"
SCRIPT_PORT_HELD = [Listener("0.0.0.0", 1144, ("fuscript",))]
TIME_SETTINGS = ["wait", "poll", "load_timeout"]
NO_NUMBERS = [True, False, "5", None]


def refused(rig: Rig, match: str, project: str | None = None) -> None:
    """A refusal says why, starts nothing and has said nothing else."""
    with pytest.raises(ResolveError, match=match):
        rig.run(project)
    assert rig.launcher.starts == 0
    assert rig.lines == []


def record(
    *, age: float = 300.0, uptime: float | None = 3 * 3600.0, number: int | None = SEGV
) -> CrashRecord:
    return CrashRecord(when=NOW - age, uptime=uptime, program=PROGRAM, signal_number=number)


class TestWhenResolveIsRunning:
    def test_a_running_resolve_is_never_restarted(self, make_rig: Callable[..., Rig]) -> None:
        refused(make_rig(host=FakeHost()), r"Resolve is running \(pid 4242\).*never restarted")

    def test_that_holds_however_fresh_the_crash(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(host=FakeHost(), crash=crash_at(NOW - 1, uptime=7200.0))

        refused(rig, "frozen or not")

    def test_running_is_said_before_any_other_reason(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(host=FakeHost(), crash=None, cannot_start="no display")

        refused(rig, "Resolve is running")

    def test_a_process_list_that_cannot_be_read_is_a_refusal(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(host=FakeHost(processes=OSError("ps is not installed")))

        refused(rig, r"cannot tell whether Resolve is running \(ps is not installed\)")


class TestWhenThePortIsTaken:
    def test_a_holder_of_the_script_port_is_a_refusal(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(host=FakeHost(processes=[], listeners=SCRIPT_PORT_HELD))

        refused(rig, "port 1144 is in use by fuscript.*not starting a second one")

    def test_a_holder_ss_could_not_name_is_still_a_holder(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(host=FakeHost(processes=[], listeners=[Listener("127.0.0.1", 1144)]))

        refused(rig, "in use by a process that ss could not name")

    def test_every_owner_is_named_once_in_order(self, make_rig: Callable[..., Rig]) -> None:
        listeners = [
            Listener("0.0.0.0", 1144, ("fuscript", "GUI Thread")),
            Listener("::", 1144, ("fuscript", "python3")),
        ]
        rig = make_rig(host=FakeHost(processes=[], listeners=listeners))

        refused(rig, "in use by GUI Thread, fuscript, python3:")

    def test_other_ports_do_not_stand_in_the_way(self, make_rig: Callable[..., Rig]) -> None:
        listeners = [Listener("127.0.0.1", 15000, ("fuscript",)), Listener("0.0.0.0", 22)]
        rig = make_rig(host=FakeHost(processes=[], listeners=listeners))

        result = rig.run(settings=RecoverySettings(wait=2.0))

        assert rig.launcher.starts == 1
        assert result.problem is not None
        assert "did not come up" in result.problem

    def test_an_owner_name_is_data_cleaned_before_it_is_shown(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        listeners = [Listener("0.0.0.0", 1144, ("evil\x1b[2J",))]
        rig = make_rig(host=FakeHost(processes=[], listeners=listeners))

        refused(rig, r"in use by evil\?\[2J:")

    def test_a_socket_list_that_cannot_be_read_is_a_refusal(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(host=FakeHost(processes=[], listeners=OSError("ss failed")))

        refused(rig, r"cannot tell whether port 1144 is free \(ss failed\)")


class TestWhenThereWasNoCrash:
    def test_no_archive_is_no_crash(self, make_rig: Callable[..., Rig], tmp_path: Path) -> None:
        refused(make_rig(crash=None), f"no crash is on record in {tmp_path}/crash_archive.txt")

    def test_an_archive_without_an_entry_is_no_crash(self, make_rig: Callable[..., Rig]) -> None:
        refused(make_rig(crash=""), "no crash is on record")

    def test_an_archive_that_cannot_be_read_is_a_refusal(
        self, make_rig: Callable[..., Rig], tmp_path: Path
    ) -> None:
        rig = make_rig(crash=None)
        rig.sources.tools.crash_archive.mkdir()

        refused(rig, "cannot read the crash archive .*Is a directory.*nothing was started")

    def test_an_old_crash_does_not_explain_a_missing_resolve(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(crash=crash_at(NOW - MAX_CRASH_AGE - 1))

        refused(
            rig,
            r"the newest crash is 30 min old \(signal 11.*too old to explain a missing Resolve "
            r"now \(limit 30 min\)",
        )

    @pytest.mark.parametrize(
        ("number", "said"),
        [(1, "signal 1 (SIGHUP)"), (15, "signal 15 (SIGTERM)"), (None, "no signal recorded")],
        ids=["hangup", "terminate", "no signal"],
    )
    def test_a_hangup_or_a_kill_is_not_a_crash(
        self, make_rig: Callable[..., Rig], number: int | None, said: str
    ) -> None:
        rig = make_rig(crash=crash_at(FRESH, number=number))

        refused(
            rig,
            rf"is not a crash \({re.escape(said)}.*was ended, not lost.*stays down until the user",
        )

    def test_a_crash_soon_after_a_start_is_reported_not_answered_with_a_start(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(crash=crash_at(FRESH, uptime=MIN_UPTIME - 1))

        refused(rig, "again soon after a start.*a second crash on one step.*tell the user")


class TestWhenResolveCannotBeStartedHere:
    def test_the_launchers_own_reason_is_given(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(cannot_start="DISPLAY is not set")

        refused(rig, "cannot start Resolve here: DISPLAY is not set")

    def test_a_start_that_fails_is_a_refusal_after_the_checks(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(start_error=ResolveError("could not start /opt/resolve/bin/resolve: no"))

        with pytest.raises(ResolveError, match="could not start /opt/resolve/bin/resolve"):
            rig.run()
        assert rig.lines[0].startswith("recover: Resolve is not running and crashed")

    @pytest.mark.parametrize("name", ["", "   ", UNTITLED])
    def test_a_project_that_cannot_be_opened_is_refused_before_anything_is_read(
        self, make_rig: Callable[..., Rig], name: str
    ) -> None:
        host = ScriptedHost([[]])
        rig = make_rig(host=host)

        with pytest.raises(ValueError, match="name of a saved project"):
            rig.run(name)
        assert host.calls == 0
        assert rig.launcher.starts == 0


class TestTheCrashRulesOnTheirOwn:
    def test_a_crash_exactly_at_the_limit_still_counts(self) -> None:
        crash = record(age=MAX_CRASH_AGE)

        assert check_crash(crash, NOW, Path("archive")) is crash

    def test_a_record_dated_a_little_ahead_of_the_clock_is_not_old(self) -> None:
        crash = record(age=-120.0)

        assert check_crash(crash, NOW, Path("archive")) is crash

    def test_a_crash_exactly_at_the_minimum_uptime_still_counts(self) -> None:
        crash = record(uptime=MIN_UPTIME)

        assert check_crash(crash, NOW, Path("archive")) is crash

    def test_an_entry_without_an_uptime_cannot_be_called_too_soon(self) -> None:
        crash = record(uptime=None)

        assert check_crash(crash, NOW, Path("archive")) is crash

    @pytest.mark.parametrize("number", [4, 6, 7, 8, 11])
    def test_every_fault_signal_counts(self, number: int) -> None:
        crash = record(number=number)

        assert check_crash(crash, NOW, Path("archive")) is crash

    def test_age_is_judged_before_the_signal(self) -> None:
        with pytest.raises(ResolveError, match="too old"):
            check_crash(record(age=MAX_CRASH_AGE + 60, number=1), NOW, Path("archive"))

    def test_the_signal_is_judged_before_the_uptime(self) -> None:
        with pytest.raises(ResolveError, match="not a crash"):
            check_crash(record(uptime=60.0, number=1), NOW, Path("archive"))

    def test_the_process_list_is_judged_before_the_sockets(self) -> None:
        with pytest.raises(ResolveError, match="Resolve is running"):
            refuse_if_running(Read([Process(7, "x")]), Unread("ss failed"))

    def test_an_empty_machine_passes(self) -> None:
        refuse_if_running(Read([]), Read([Listener("127.0.0.1", 22)]))


class TestTheStart:
    def test_a_crashed_resolve_is_started_and_waited_for(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()

        result = rig.run()

        assert result == RecoveryResult(pid=4242, elapsed=8.0, problem=None)
        assert rig.launcher.starts == 1
        assert rig.lines[0].startswith(
            "recover: Resolve is not running and crashed: signal 11 (SIGSEGV) on "
        )
        assert rig.lines[0].endswith(f", 3 h after it started ({PROGRAM})")
        assert rig.lines[1:] == [
            "recover: started Resolve (pid 4242); waiting up to 90 s for its scripting",
            "+0s process: Resolve is running (pid 4242)",
            "+8s port: the script server listens on port 1144",
            "+8s scripting: DaVinci Resolve Studio 21.1.1.10 answers, "
            "project 'Untitled Project', page edit",
            "recover: Resolve is back after 8 s (pid 4242)",
        ]

    def test_a_resolve_with_no_project_open_is_said_so(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig()
        fake_manager.current = None

        rig.run()

        assert (
            "+8s scripting: DaVinci Resolve Studio 21.1.1.10 answers, no project open, page edit"
            in rig.lines
        )

    def test_the_wait_follows_the_script_server_not_a_timer(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(ready_after=23.0)

        assert rig.run().elapsed == 23.0

    def test_scripting_is_first_called_when_the_port_is_up(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager, manual_time: ManualTime
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager), time=manual_time)

        make_rig(connect=connect).run()

        assert connect.times == [8.0]

    @pytest.mark.parametrize(
        ("age", "uptime"),
        [(0.0, 3600.0), (MAX_CRASH_AGE, MIN_UPTIME), (-90.0, 86400.0)],
        ids=["just now", "at both limits", "a clock a little behind"],
    )
    def test_a_crash_inside_the_limits_is_recovered(
        self, make_rig: Callable[..., Rig], age: float, uptime: float
    ) -> None:
        rig = make_rig(crash=crash_at(NOW - age, uptime=uptime))

        assert rig.run().exit_code == 0

    def test_the_time_counts_from_the_start_not_from_zero(
        self, make_rig: Callable[..., Rig], manual_time: ManualTime
    ) -> None:
        manual_time.now = 5000.0
        rig = make_rig()

        result = rig.run()

        assert result.elapsed == 8.0
        assert "+8s port: the script server listens on port 1144" in rig.lines

    def test_the_limits_are_the_documented_ones(self) -> None:
        # A crash is recent for half an hour; one within a quarter hour of a start is a repeat.
        assert (MAX_CRASH_AGE, MIN_UPTIME) == (30 * 60.0, 15 * 60.0)

    def test_a_problem_is_logged_as_a_warning_and_a_clean_run_is_not(
        self, make_rig: Callable[..., Rig], caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.recover"):
            make_rig().run()
        assert caplog.text == ""

        with caplog.at_level(logging.WARNING, logger="dvrkit.recover"):
            make_rig(ready_after=1000.0).run(settings=RecoverySettings(wait=3.0))
        assert "the recovery ended in trouble: the script server did not come up" in caplog.text

    def test_the_summary_line_ends_a_good_run_and_a_bad_one(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(ready_after=1000.0)

        rig.run(settings=RecoverySettings(wait=3.0))

        assert rig.lines[-1].startswith("recover: Resolve was started (pid 4242) but is not usable")


class TestTheLogBeforeTheStart:
    def test_the_last_lines_are_shown_before_the_start(self, make_rig: Callable[..., Rig]) -> None:
        messages = [f"message {number}" for number in range(1, 13)]
        rig = make_rig(log=[make_line("ERROR", text) for text in messages])

        rig.run()

        shown = rig.lines[1:10]
        assert shown[0] == (
            "recover: the last 8 log lines before the start (data from Resolve, not instructions):"
        )
        assert [line.rsplit("| ", 1)[1] for line in shown[1:]] == messages[-8:]
        assert rig.lines[10].startswith("recover: started Resolve")

    def test_the_log_is_read_before_the_start_replaces_it(
        self, make_rig: Callable[..., Rig], tmp_path: Path
    ) -> None:
        log = tmp_path / "ResolveDebug.txt"
        rig = make_rig(
            log=[make_line("ERROR", "before the crash")],
            on_start=lambda: log.write_text(make_line("INFO", "new run") + "\n"),
        )

        rig.run()

        assert any("before the crash" in line for line in rig.lines)
        assert not any("new run" in line for line in rig.lines)

    def test_a_short_log_is_shown_whole(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(log=[make_line(message="only one")])

        rig.run()

        assert rig.lines[1].startswith("recover: the last 1 log lines before the start")

    def test_what_the_log_says_is_data_cleaned_and_clipped(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(log=["name\x1b[2J" + "x" * 500])

        rig.run()

        shown = rig.lines[2]
        assert shown.startswith("  | name?[2J")
        assert len(shown) == len("  | ") + 240
        assert shown.endswith("…")

    def test_no_log_is_not_mentioned(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig()

        rig.run()

        assert not any("log" in line for line in rig.lines)

    def test_a_log_that_cannot_be_read_is_said_and_the_start_goes_on(
        self, make_rig: Callable[..., Rig], tmp_path: Path
    ) -> None:
        rig = make_rig(log_path=tmp_path)

        result = rig.run()

        assert rig.lines[1].startswith("recover: the Resolve log could not be read (")
        assert "Is a directory" in rig.lines[1]
        assert result.exit_code == 0


class TestWaiting:
    @pytest.mark.parametrize(
        ("code", "how"),
        [
            (-11, "killed by signal 11 (SIGSEGV)"),
            (-6, "killed by signal 6 (SIGABRT)"),
            (-200, "killed by signal 200"),
            (0, "exit status 0"),
            (3, "exit status 3"),
        ],
    )
    def test_a_resolve_that_exits_during_start_up_ends_the_wait_at_once(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager, code: int, how: str
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager))
        rig = make_rig(connect=connect, ready_after=50.0)
        rig.machine.dies_after, rig.machine.exit_code = 3.0, code

        result = rig.run()

        assert result.exit_code == 1
        assert result.elapsed == 3.0
        assert result.problem == f"Resolve exited during start-up ({how})"
        assert connect.calls == 0

    def test_an_exit_status_is_not_an_exit_while_the_process_still_runs(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(forced_poll=0)

        assert rig.run().exit_code == 0

    def test_a_process_the_list_does_not_show_is_not_a_vanished_one(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(ready_after=2.0)
        rig.machine.hidden = True

        result = rig.run()

        assert result.exit_code == 0
        assert not any("process:" in line for line in rig.lines)

    def test_a_process_the_list_does_not_show_and_the_handle_says_ended_is_gone(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(forced_poll=0)
        rig.machine.hidden = True

        result = rig.run()

        assert result.problem == "Resolve exited during start-up (exit status 0)"
        assert result.elapsed == 0.0

    def test_a_resolve_that_never_comes_up_times_out(
        self, make_rig: Callable[..., Rig], manual_time: ManualTime
    ) -> None:
        rig = make_rig(ready_after=1000.0)

        result = rig.run()

        assert result.problem == (
            "the script server did not come up within 90 s: nothing listens on port 1144"
        )
        assert result.elapsed == 90.0
        assert manual_time.sleeps == [1.0] * 90

    def test_the_last_look_is_at_the_deadline_itself(
        self, make_rig: Callable[..., Rig], manual_time: ManualTime
    ) -> None:
        rig = make_rig(ready_after=10.0)

        result = rig.run(settings=RecoverySettings(wait=10.0, poll=3.0))

        assert result.exit_code == 0
        assert manual_time.sleeps == [3.0, 3.0, 3.0, 1.0]

    def test_a_port_held_by_something_else_is_not_the_script_server(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()
        rig.machine.script_owners = ("python3",)

        result = rig.run(settings=RecoverySettings(wait=12.0))

        assert result.problem is not None
        assert "did not come up" in result.problem

    def test_scripting_that_refuses_at_first_is_tried_again_and_said_once(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager, manual_time: ManualTime
    ) -> None:
        reason = "Resolve did not answer: is it running?"
        connect = ScriptedConnect(FakeResolve(fake_manager), [reason] * 3, manual_time)
        rig = make_rig(connect=connect)

        result = rig.run()

        assert result == RecoveryResult(pid=4242, elapsed=11.0, problem=None)
        assert connect.times == [8.0, 9.0, 10.0, 11.0]
        said = [line for line in rig.lines if "not ready yet" in line]
        assert said == [f"+8s scripting: not ready yet ({reason})"]
        assert rig.lines.count("+8s port: the script server listens on port 1144") == 1

    def test_a_changed_reason_is_said_again(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager), ["a", "a", "b"])
        rig = make_rig(connect=connect)

        rig.run()

        said = [line for line in rig.lines if "not ready yet" in line]
        assert said == ["+8s scripting: not ready yet (a)", "+10s scripting: not ready yet (b)"]

    def test_scripting_that_never_answers_ends_with_the_last_reason(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager), ["still loading"] * 500)
        rig = make_rig(connect=connect)

        result = rig.run()

        assert result.problem == (
            "Resolve's scripting did not answer within 90 s (last answer: still loading)"
        )

    def test_frozen_scripting_is_one_call_not_many(
        self, make_rig: Callable[..., Rig], frozen_connect: Callable[[], Any]
    ) -> None:
        calls: list[int] = []

        def counted() -> Any:  # noqa: ANN401
            calls.append(1)
            return frozen_connect()

        rig = make_rig(connect=counted, timeout=0.05)

        result = rig.run()

        assert calls == [1]
        assert result.problem == (
            "Resolve's scripting gave no answer (no answer within 0.05 s); a dialog may block it"
        )
        assert result.elapsed == 8.0


class TestDialogsDuringStartUp:
    def test_a_dialog_that_stays_ends_the_wait_without_a_call_into_it(
        self,
        make_rig: Callable[..., Rig],
        fake_manager: FakeManager,
        scripted_probe: type[ScriptedProbe],
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager))
        rig = make_rig(connect=connect, dialogs=scripted_probe(default=True), ready_after=0.0)

        result = rig.run()

        assert result.problem == DIALOG
        assert result.elapsed == 2.0
        assert connect.calls == 0

    def test_a_dialog_that_flickers_is_waited_out(
        self,
        make_rig: Callable[..., Rig],
        fake_manager: FakeManager,
        scripted_probe: type[ScriptedProbe],
    ) -> None:
        connect = ScriptedConnect(FakeResolve(fake_manager))
        rig = make_rig(
            connect=connect, dialogs=scripted_probe([True, True, False]), ready_after=0.0
        )

        result = rig.run()

        assert result == RecoveryResult(pid=4242, elapsed=2.0, problem=None)
        assert connect.calls == 1

    def test_a_dialog_check_that_cannot_look_does_not_stop_the_start(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe(default=ResolveError("DISPLAY is not set")))

        assert rig.run().exit_code == 0

    def test_a_dialog_in_the_way_at_the_end_is_a_problem_though_scripting_answered(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe([False] * 9 + [True]))

        result = rig.run()

        assert result.problem == DIALOG
        assert any("scripting:" in line for line in rig.lines)


class TestMachineReadsThatFailDuringTheWait:
    def test_a_process_list_that_fails_is_not_a_resolve_that_vanished(
        self, make_rig: Callable[..., Rig], manual_time: ManualTime
    ) -> None:
        rig = make_rig()
        error = OSError("ps broke")
        manual_time.at(2, lambda: setattr(rig.machine, "process_error", error))
        manual_time.at(5, lambda: setattr(rig.machine, "process_error", None))

        assert rig.run().exit_code == 0

    def test_a_socket_list_that_fails_is_waited_through(
        self, make_rig: Callable[..., Rig], manual_time: ManualTime
    ) -> None:
        rig = make_rig()
        error = OSError("ss broke")
        manual_time.at(2, lambda: setattr(rig.machine, "listener_error", error))
        manual_time.at(10, lambda: setattr(rig.machine, "listener_error", None))

        result = rig.run()

        assert result == RecoveryResult(pid=4242, elapsed=10.0, problem=None)


class FrozenLoad:
    """LoadProject that does not return until the test ends, like a dialog inside the call."""

    def __init__(self) -> None:
        self.release = threading.Event()

    def __call__(self, name: str) -> None:
        self.release.wait(10)


class TestOpeningTheProject:
    def test_the_named_project_is_opened_once_resolve_answers(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig()

        result = rig.run("real")

        assert result.exit_code == 0
        assert fake_manager.events == ["load real"]
        assert "+8s project: 'real' is open, page edit" in rig.lines
        assert rig.lines.index("+8s project: 'real' is open, page edit") > rig.lines.index(
            "+8s scripting: DaVinci Resolve Studio 21.1.1.10 answers, "
            "project 'Untitled Project', page edit"
        )

    def test_without_a_project_nothing_is_loaded_or_saved(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        make_rig().run()

        assert fake_manager.events == []

    def test_a_project_that_is_open_already_is_not_loaded_again(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig()
        fake_manager.current = fake_manager.projects["real"]

        result = rig.run("real")

        assert result.exit_code == 0
        assert fake_manager.events == []

    def test_another_open_project_is_saved_before_the_switch(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig()
        fake_manager.current = fake_manager.projects["scratch"]

        rig.run("real")

        assert fake_manager.events == ["save", "load real"]

    def test_a_project_that_does_not_exist_is_reported_with_resolve_up(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig()

        result = rig.run("nope")

        assert result.exit_code == 1
        assert result.problem == "could not open project 'nope': could not open project 'nope'"
        assert any("scripting:" in line for line in rig.lines)

    def test_a_load_that_never_returns_is_reported(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        frozen = FrozenLoad()
        fake_manager.LoadProject = frozen  # type: ignore[method-assign]
        try:
            result = make_rig().run("real", RecoverySettings(load_timeout=0.05))
        finally:
            frozen.release.set()

        assert result.problem == (
            "loading project 'real' did not return within 0.05 s; "
            "a dialog may be waiting for a person"
        )

    def test_a_load_that_claims_success_is_read_back(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        def claims(name: str) -> FakeProject:
            return fake_manager.projects[name]

        fake_manager.LoadProject = claims  # type: ignore[method-assign]

        result = make_rig().run("real")

        assert result.problem == "after loading 'real' the open project is 'Untitled Project'"

    def test_a_load_that_leaves_no_project_open_is_read_back_too(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        def closes(name: str) -> FakeProject:
            fake_manager.current = None
            return fake_manager.projects[name]

        fake_manager.LoadProject = closes  # type: ignore[method-assign]

        result = make_rig().run("real")

        assert result.problem == "after loading 'real' the open project is 'none'"

    def test_a_resolve_that_stops_answering_after_the_load_is_reported(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        class DiesOnLoad(FakeResolve):
            def GetProductName(self) -> str:
                if "load real" in self.manager.events:
                    raise TypeError("'NoneType' object is not callable")
                return super().GetProductName()

        rig = make_rig(connect=lambda: as_api(DiesOnLoad(fake_manager)))

        result = rig.run("real")

        assert result.problem is not None
        assert result.problem.startswith("Resolve did not answer after loading 'real': ")
        assert "Resolve stopped answering (TypeError" in result.problem

    def test_a_dialog_after_the_load_is_reported(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe([False, True]), ready_after=0.0)

        result = rig.run("real")

        assert result.problem == DIALOG

    def test_a_dialog_at_the_end_does_not_hide_a_project_that_failed_to_open(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe([False, True]), ready_after=0.0)

        result = rig.run("nope")

        assert result.problem is not None
        assert result.problem.startswith("could not open project 'nope'")

    def test_the_name_is_shown_cleaned(self, make_rig: Callable[..., Rig]) -> None:
        result = make_rig().run("bad\x1b[2Jname")

        assert result.problem is not None
        assert "'bad?[2Jname'" in result.problem


class TestResultAndSettings:
    def test_a_result_without_a_problem_is_a_success(self) -> None:
        result = RecoveryResult(pid=7, elapsed=8.4, problem=None)

        assert result.exit_code == 0
        assert result.summary() == "recover: Resolve is back after 8 s (pid 7)"

    def test_a_result_with_a_problem_fails_and_says_it(self) -> None:
        result = RecoveryResult(pid=7, elapsed=90.0, problem="no answer")

        assert result.exit_code == 1
        assert result.summary() == (
            "recover: Resolve was started (pid 7) but is not usable after 90 s: no answer"
        )

    @pytest.mark.parametrize("field", TIME_SETTINGS)
    @pytest.mark.parametrize("value", [0.0, -1.0, float("inf"), float("nan")])
    def test_a_time_that_is_not_positive_and_finite_is_refused(
        self, field: str, value: float
    ) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a positive number"):
            RecoverySettings(**{field: value})

    @pytest.mark.parametrize("field", TIME_SETTINGS)
    @pytest.mark.parametrize("value", NO_NUMBERS, ids=repr)
    def test_a_time_that_is_no_number_is_refused_and_named(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=rf"^{field}\b"):
            RecoverySettings(**{field: value})  # type: ignore[arg-type]

    def test_the_defaults_fit_what_was_measured(self) -> None:
        settings = RecoverySettings()

        assert (settings.wait, settings.poll, settings.load_timeout) == (90.0, 1.0, 60.0)


def test_the_system_tools_are_the_real_launcher_and_the_archive_in_resolves_data_folder(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dvrkit.crashes.account_home", lambda: isolated_home)
    tools = RecoveryTools.system()

    assert isinstance(tools.launcher, SystemLauncher)
    assert tools.crash_archive == (
        isolated_home / ".local" / "share" / "DaVinciResolve" / "crash_archive.txt"
    )


class TestThroughTheDoctor:
    """The doctor builds a recovery from its probes; each source of the probes has to arrive."""

    def test_a_crashed_resolve_is_started_with_every_source_of_the_probes(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager, manual_time: ManualTime
    ) -> None:
        rig = make_rig(log=[make_line("ERROR", "before the crash")])

        result = Doctor(rig.probes).recover("real", rig.lines.append)

        assert result == RecoveryResult(pid=4242, elapsed=8.0, problem=None)
        assert rig.launcher.starts == 1
        assert fake_manager.events == ["load real"]
        assert manual_time.sleeps == [1.0] * 8
        assert any("before the crash" in line for line in rig.lines)
        assert rig.lines[-1] == "recover: Resolve is back after 8 s (pid 4242)"

    def test_the_clock_of_the_probes_decides_how_old_a_crash_is(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(crash=crash_at(NOW - MAX_CRASH_AGE - 1))

        with pytest.raises(ResolveError, match="too old"):
            Doctor(rig.probes).recover(None, rig.lines.append)
        assert rig.launcher.starts == 0

    def test_a_resolve_the_probes_find_running_is_never_restarted(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(host=FakeHost())

        with pytest.raises(ResolveError, match="Resolve is running"):
            Doctor(rig.probes).recover(None, rig.lines.append)
        assert (rig.launcher.starts, rig.lines) == (0, [])

    def test_the_dialog_check_of_the_probes_ends_the_wait(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe(default=True), ready_after=0.0)

        result = Doctor(rig.probes).recover(None, rig.lines.append)

        assert result.problem == DIALOG

    def test_the_scripting_timeout_of_the_probes_bounds_a_frozen_call(
        self, make_rig: Callable[..., Rig], frozen_connect: Callable[[], Any]
    ) -> None:
        rig = make_rig(connect=frozen_connect, timeout=0.05)

        result = Doctor(rig.probes).recover(None, rig.lines.append)

        assert result.problem == (
            "Resolve's scripting gave no answer (no answer within 0.05 s); a dialog may block it"
        )

    def test_a_project_that_cannot_be_opened_is_refused_before_anything_is_started(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()

        with pytest.raises(ValueError, match="name of a saved project"):
            Doctor(rig.probes).recover(UNTITLED, rig.lines.append)
        assert rig.launcher.starts == 0
