"""The watch: what it reports about dialogs, the Resolve process and the log, and when it stops."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from conftest import ManualTime, ScriptedProbe
from dvrkit.doctor import Doctor, Probes
from dvrkit.errors import ResolveError
from dvrkit.host import Process
from dvrkit.logtail import default_log_path
from dvrkit.report import MAX_MESSAGE
from dvrkit.watch import MAX_LOG_LINES, Outcome, WatchSettings
from log_factory import append, make_line
from resolve_fakes.host import HEALTHY_PROCESSES, ScriptedHost

MakeProbes = Callable[..., Probes]
RESOLVE = HEALTHY_PROCESSES
PROCESS_LINE = "+0s process: Resolve is running (pid 4242)"
STUCK = "still open after 3 polls: scripting calls stay frozen until a person dismisses it"


def run_watch(
    probes: Probes, seconds: float = 3.0, poll: float = 1.0, *, until_trouble: bool = False
) -> tuple[Outcome, list[str]]:
    lines: list[str] = []
    settings = WatchSettings(seconds, poll, until_trouble)
    return Doctor(probes).watch(settings, lines.append), lines


def about(lines: list[str], source: str) -> list[str]:
    return [line for line in lines if f" {source}: " in line]


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    path = tmp_path / "ResolveDebug.txt"
    append(path, make_line("ERROR", "left over from yesterday"))
    return path


class TestSettings:
    def test_a_minute_every_second_is_the_default(self) -> None:
        assert WatchSettings() == WatchSettings(60.0, 1.0, False)

    @pytest.mark.parametrize("seconds", [1.0, 3600.0])
    @pytest.mark.parametrize("poll", [0.5, 60.0])
    def test_the_limits_themselves_are_allowed(self, seconds: float, poll: float) -> None:
        assert WatchSettings(seconds, poll).seconds == seconds

    @pytest.mark.parametrize("seconds", [0.0, 0.99, 3600.1, -5.0, math.nan, math.inf])
    def test_a_length_outside_one_second_to_an_hour_is_refused(self, seconds: float) -> None:
        with pytest.raises(ValueError, match=r"seconds must be between 1 and 3600, got"):
            WatchSettings(seconds=seconds)

    @pytest.mark.parametrize("poll", [0.0, 0.49, 60.1, -1.0, math.nan, math.inf])
    def test_a_poll_outside_half_a_second_to_a_minute_is_refused(self, poll: float) -> None:
        with pytest.raises(ValueError, match=r"poll must be between 0.5 and 60 seconds, got"):
            WatchSettings(poll=poll)


class TestQuietWatch:
    def test_a_quiet_resolve_gives_a_header_a_baseline_and_a_summary(
        self, make_probes: MakeProbes
    ) -> None:
        outcome, lines = run_watch(make_probes(), seconds=3)

        assert lines == [
            "watch: up to 3 s, every 1 s",
            PROCESS_LINE,
            "watch: ended after 3 s, no trouble; dialogs seen: 0, log lines: 0",
        ]
        assert outcome.exit_code == 0

    def test_it_looks_at_the_start_and_then_once_per_poll(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe()
        host = ScriptedHost([RESOLVE])

        run_watch(make_probes(dialogs=probe, host=host), seconds=3)

        assert (probe.looks, host.calls) == (4, 4)

    def test_the_last_sleep_is_cut_to_the_time_that_is_left(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        run_watch(make_probes(), seconds=2.5)

        assert manual_time.sleeps == [1.0, 1.0, 0.5]

    def test_the_poll_is_the_time_between_looks(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        outcome, _ = run_watch(make_probes(), seconds=6, poll=2)

        assert manual_time.sleeps == [2.0, 2.0, 2.0]
        assert outcome.elapsed == 6.0

    def test_the_header_says_when_it_stops_at_the_first_trouble(
        self, make_probes: MakeProbes
    ) -> None:
        _, lines = run_watch(make_probes(), until_trouble=True)

        assert lines[0] == "watch: up to 3 s, every 1 s; stops at the first trouble"

    def test_the_header_prints_lengths_that_are_not_whole_numbers_as_they_are(
        self, make_probes: MakeProbes
    ) -> None:
        _, lines = run_watch(make_probes(), seconds=2.5, poll=0.5)

        assert lines[0] == "watch: up to 2.5 s, every 0.5 s"

    def test_the_events_of_one_poll_come_dialog_first_then_process_then_log(
        self,
        make_probes: MakeProbes,
        scripted_probe: type[ScriptedProbe],
        manual_time: ManualTime,
        log_path: Path,
    ) -> None:
        manual_time.at(1, partial(append, log_path, make_line("ERROR", "boom", "IO")))
        probes = make_probes(
            dialogs=scripted_probe([False, True]),
            host=ScriptedHost([RESOLVE, []]),
            log_path=log_path,
        )

        _, lines = run_watch(probes, seconds=1)

        assert lines[2:5] == [
            "+1s dialog: a blocking dialog is open",
            "+1s process: Resolve is gone (was pid 4242); run dvr-doctor status, "
            "and recover if it crashed",
            "+1s log: ERROR IO: boom",
        ]

    def test_times_are_counted_from_the_start_of_the_watch(
        self, make_probes: MakeProbes, manual_time: ManualTime, scripted_probe: type[ScriptedProbe]
    ) -> None:
        manual_time.now = 5000.0
        probe = scripted_probe([False, True])

        _, lines = run_watch(make_probes(dialogs=probe), seconds=1)

        assert "+1s dialog: a blocking dialog is open" in lines


class TestDialogs:
    def test_a_dialog_that_opens_and_closes_is_reported_both_ways(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([False, True, False, False])

        outcome, lines = run_watch(make_probes(dialogs=probe))

        assert about(lines, "dialog") == [
            "+1s dialog: a blocking dialog is open",
            "+2s dialog: closed after 1 s",
        ]
        assert (outcome.dialogs, outcome.dialog_stuck, outcome.exit_code) == (1, False, 0)

    def test_a_dialog_already_open_at_the_start_is_reported_at_zero(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        _, lines = run_watch(make_probes(dialogs=scripted_probe([True, False])), seconds=1)

        assert about(lines, "dialog")[0] == "+0s dialog: a blocking dialog is open"

    def test_a_dialog_open_for_three_polls_in_a_row_is_stuck_and_said_once(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([False, True, True, True, True, True])

        outcome, lines = run_watch(make_probes(dialogs=probe), seconds=5)

        assert about(lines, "dialog") == [
            "+1s dialog: a blocking dialog is open",
            f"+3s dialog: {STUCK}",
        ]
        assert lines[-1] == (
            "watch: ended after 5 s, TROUBLE (a dialog stayed open); dialogs seen: 1, log lines: 0"
        )
        assert (outcome.dialog_stuck, outcome.exit_code) == (True, 1)

    def test_two_polls_with_a_dialog_are_a_flicker_and_not_trouble(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([True, True, False, False])

        outcome, lines = run_watch(make_probes(dialogs=probe))

        assert about(lines, "dialog")[-1] == "+2s dialog: closed after 2 s"
        assert (outcome.dialog_stuck, outcome.exit_code) == (False, 0)

    def test_a_second_dialog_that_sticks_is_reported_again(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([True, True, True, False, True, True, True])

        outcome, lines = run_watch(make_probes(dialogs=probe), seconds=6)

        assert [line for line in lines if "still open" in line] == [
            f"+2s dialog: {STUCK}",
            f"+6s dialog: {STUCK}",
        ]
        assert outcome.dialogs == 2

    def test_until_trouble_stops_right_after_the_poll_that_found_it(
        self,
        make_probes: MakeProbes,
        scripted_probe: type[ScriptedProbe],
        manual_time: ManualTime,
    ) -> None:
        probe = scripted_probe(default=True)

        outcome, lines = run_watch(make_probes(dialogs=probe), seconds=60, until_trouble=True)

        assert (probe.looks, manual_time.sleeps) == (3, [1.0, 1.0])
        assert lines[-1] == (
            "watch: ended after 2 s, TROUBLE (a dialog stayed open); dialogs seen: 1, log lines: 0"
        )
        assert outcome.exit_code == 1

    def test_without_until_trouble_the_watch_goes_on_after_a_stuck_dialog(
        self,
        make_probes: MakeProbes,
        scripted_probe: type[ScriptedProbe],
        manual_time: ManualTime,
    ) -> None:
        run_watch(make_probes(dialogs=scripted_probe(default=True)), seconds=5)

        assert len(manual_time.sleeps) == 5

    def test_a_failed_look_is_said_once_and_so_is_the_recovery(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        failing = ResolveError("cannot look for dialogs: no display")
        probe = scripted_probe([False, failing, failing, False])

        outcome, lines = run_watch(make_probes(dialogs=probe))

        assert about(lines, "dialog") == [
            "+1s dialog: cannot look (cannot look for dialogs: no display); the watch goes on",
            "+3s dialog: can be read again",
        ]
        assert outcome.exit_code == 0

    def test_a_blink_of_the_dialog_check_does_not_end_a_watch_for_trouble(
        self,
        make_probes: MakeProbes,
        scripted_probe: type[ScriptedProbe],
        manual_time: ManualTime,
    ) -> None:
        probe = scripted_probe([False, ResolveError("blip"), False, False])

        outcome, _ = run_watch(make_probes(dialogs=probe), until_trouble=True)

        assert (manual_time.sleeps, outcome.exit_code) == ([1.0, 1.0, 1.0], 0)

    def test_a_watch_that_ends_blind_is_trouble(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        failing = ResolveError("no display")
        probe = scripted_probe([False, False], default=failing)

        outcome, lines = run_watch(make_probes(dialogs=probe))

        assert outcome.exit_code == 1
        assert lines[-1] == (
            "watch: ended after 3 s, TROUBLE (the dialog check was failing at the end); "
            "dialogs seen: 0, log lines: 0"
        )

    def test_polls_that_could_not_look_neither_count_nor_end_a_streak(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([True, True, ResolveError("blip"), True])

        _, lines = run_watch(make_probes(dialogs=probe))

        assert f"+3s dialog: {STUCK}" in lines

    def test_the_watch_does_not_start_when_the_first_look_fails(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probes = make_probes(dialogs=scripted_probe([ResolveError("xwininfo could not run")]))
        lines: list[str] = []

        with pytest.raises(ResolveError) as stop:
            Doctor(probes).watch(WatchSettings(3), lines.append)

        assert str(stop.value) == (
            "the watch did not start, because without the dialog check it would only "
            "look quiet: xwininfo could not run"
        )
        assert lines == []


class TestProcess:
    def test_no_resolve_at_the_start_is_reported_but_is_not_trouble(
        self, make_probes: MakeProbes
    ) -> None:
        outcome, lines = run_watch(make_probes(host=ScriptedHost([[]])), seconds=1)

        assert about(lines, "process") == ["+0s process: Resolve is not running"]
        assert outcome.exit_code == 0

    def test_a_resolve_that_starts_during_the_watch_is_reported(
        self, make_probes: MakeProbes
    ) -> None:
        host = ScriptedHost([[], [], RESOLVE])

        outcome, lines = run_watch(make_probes(host=host))

        assert about(lines, "process")[-1] == "+2s process: Resolve started (pid 4242)"
        assert outcome.exit_code == 0

    def test_a_resolve_that_starts_is_no_reason_to_stop_a_watch_for_trouble(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        host = ScriptedHost([[], [], RESOLVE])

        outcome, _ = run_watch(make_probes(host=host), until_trouble=True)

        assert (manual_time.sleeps, outcome.exit_code) == ([1.0, 1.0, 1.0], 0)

    def test_a_resolve_that_goes_away_is_trouble_with_the_next_step_named(
        self, make_probes: MakeProbes
    ) -> None:
        host = ScriptedHost([RESOLVE, RESOLVE, []])

        outcome, lines = run_watch(make_probes(host=host))

        assert about(lines, "process")[-1] == (
            "+2s process: Resolve is gone (was pid 4242); run dvr-doctor status, "
            "and recover if it crashed"
        )
        assert lines[-1] == (
            "watch: ended after 3 s, TROUBLE (Resolve went away); dialogs seen: 0, log lines: 0"
        )
        assert (outcome.resolve_lost, outcome.exit_code) == (True, 1)

    def test_a_resolve_started_again_between_two_looks_is_trouble(
        self, make_probes: MakeProbes
    ) -> None:
        host = ScriptedHost([RESOLVE, [Process(5000, "/opt/resolve/bin/resolve")]])

        outcome, lines = run_watch(make_probes(host=host))

        assert about(lines, "process")[-1] == (
            "+1s process: Resolve was started again (pid 4242, now pid 5000)"
        )
        assert outcome.exit_code == 1

    def test_one_more_resolve_process_is_news_and_not_trouble(
        self, make_probes: MakeProbes
    ) -> None:
        host = ScriptedHost([RESOLVE, [*RESOLVE, Process(5000, "/opt/resolve/bin/resolve")]])

        outcome, lines = run_watch(make_probes(host=host))

        assert about(lines, "process")[-1] == "+1s process: Resolve started (pid 5000)"
        assert outcome.exit_code == 0

    def test_several_pids_are_listed_in_order(self, make_probes: MakeProbes) -> None:
        # A set of 9 and 2 iterates as 9, 2, so only an explicit sort gives the order below.
        host = ScriptedHost([[Process(9, "/r"), Process(2, "/r")]])

        _, lines = run_watch(make_probes(host=host), seconds=1)

        assert about(lines, "process") == ["+0s process: Resolve is running (pid 2, 9)"]

    def test_a_process_list_that_fails_is_not_mistaken_for_a_crash(
        self, make_probes: MakeProbes
    ) -> None:
        failing = ResolveError("ps failed")
        host = ScriptedHost([RESOLVE, failing, failing, RESOLVE])

        outcome, lines = run_watch(make_probes(host=host))

        assert about(lines, "process") == [
            PROCESS_LINE,
            "+1s process: cannot look (ps failed); the watch goes on",
            "+3s process: can be read again",
        ]
        assert outcome.exit_code == 0

    def test_until_trouble_stops_when_resolve_goes_away(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        host = ScriptedHost([RESOLVE, []])

        outcome, _ = run_watch(make_probes(host=host), seconds=60, until_trouble=True)

        assert (manual_time.sleeps, outcome.exit_code) == ([1.0], 1)


class TestLog:
    def test_news_written_during_the_watch_is_shown_and_routine_lines_and_old_ones_are_not(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        manual_time.at(
            1,
            lambda: append(
                log_path,
                make_line("INFO", "calm"),
                make_line("ERROR", "boom", module="IO"),
                make_line("WARN", "careful", module="UI.MenuBar"),
            ),
        )

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=2)

        assert about(lines, "log") == [
            "+1s log: ERROR IO: boom",
            "+1s log: WARN UI.MenuBar: careful",
        ]
        assert outcome.log_lines == 2
        assert lines[-1] == "watch: ended after 2 s, no trouble; dialogs seen: 0, log lines: 2"

    def test_repeats_within_a_poll_are_merged_with_a_count(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        stamps = ("2026-10-19 06:30:01,001", "2026-10-19 06:30:01,002", "2026-10-19 06:30:01,003")
        manual_time.at(
            1, lambda: append(log_path, *(make_line("ERROR", "boom", "IO", s) for s in stamps))
        )

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log") == ["+1s log: ERROR IO: boom (x3)"]
        assert outcome.log_lines == 3

    def test_text_without_a_header_is_ignored(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        manual_time.at(1, lambda: append(log_path, "libDeckLinkAPI.so: cannot open shared object"))

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log") == []
        assert outcome.log_lines == 0

    def test_a_new_log_is_announced_and_its_news_are_shown(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path, tmp_path: Path
    ) -> None:
        def start_again() -> None:
            log_path.rename(tmp_path / "ResolveDebug_C1.txt")
            append(log_path, make_line("ERROR", "first thing after the start", "IO"))

        manual_time.at(1, start_again)

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log") == [
            "+1s log: a new log file started: Resolve was started again",
            "+1s log: ERROR IO: first thing after the start",
        ]
        assert outcome.exit_code == 0

    def test_a_flood_is_cut_at_the_limit_and_the_rest_is_counted(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        flood = [make_line("ERROR", f"problem {number}") for number in range(45)]
        manual_time.at(1, lambda: append(log_path, *flood))

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        shown = about(lines, "log")
        assert MAX_LOG_LINES == 40
        assert len(shown) == 41
        assert shown[39] == "+1s log: ERROR Main: problem 39"
        assert shown[40] == "+1s log: 40 lines shown; the rest are only counted"
        assert (outcome.log_lines, outcome.log_hidden) == (45, 5)
        assert lines[-1].endswith("log lines: 45 (5 not shown)")

    def test_a_single_line_over_the_limit_still_gets_the_note(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        one_over = [make_line("ERROR", f"problem {number}") for number in range(41)]
        manual_time.at(1, partial(append, log_path, *one_over))

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log")[-1] == "+1s log: 40 lines shown; the rest are only counted"
        assert (outcome.log_lines, outcome.log_hidden) == (41, 1)

    def test_exactly_the_limit_of_lines_needs_no_note(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        exact = [make_line("ERROR", f"problem {number}") for number in range(40)]
        manual_time.at(1, partial(append, log_path, *exact))

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert len(about(lines, "log")) == 40
        assert (outcome.log_lines, outcome.log_hidden) == (40, 0)
        assert lines[-1].endswith("log lines: 40")

    def test_the_limit_holds_over_the_whole_watch_and_not_per_poll(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        for poll in (1, 2, 3):
            lines_for_poll = [make_line("ERROR", f"p{poll} n{n}") for n in range(20)]
            manual_time.at(poll, partial(append, log_path, *lines_for_poll))

        outcome, lines = run_watch(make_probes(log_path=log_path), seconds=3)

        assert len(about(lines, "log")) == 41
        assert about(lines, "log")[40] == "+3s log: 40 lines shown; the rest are only counted"
        assert (outcome.log_lines, outcome.log_hidden) == (60, 20)

    def test_a_long_message_is_clipped_with_an_ellipsis(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        manual_time.at(1, lambda: append(log_path, make_line("ERROR", "x" * 300)))

        _, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        message = about(lines, "log")[0].removeprefix("+1s log: ERROR Main: ")
        assert MAX_MESSAGE == 240
        assert len(message) == MAX_MESSAGE
        assert message == "x" * (MAX_MESSAGE - 1) + "…"

    def test_a_message_of_exactly_the_limit_is_not_clipped(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        manual_time.at(1, lambda: append(log_path, make_line("ERROR", "y" * MAX_MESSAGE)))

        _, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log")[0].endswith("y" * MAX_MESSAGE)

    def test_control_characters_in_a_message_cannot_reach_the_reader(
        self, make_probes: MakeProbes, manual_time: ManualTime, log_path: Path
    ) -> None:
        manual_time.at(1, lambda: append(log_path, make_line("ERROR", "red \x1b[31m text")))

        _, lines = run_watch(make_probes(log_path=log_path), seconds=1)

        assert about(lines, "log") == ["+1s log: ERROR Main: red ?[31m text"]

    def test_a_missing_log_is_quiet(self, make_probes: MakeProbes, tmp_path: Path) -> None:
        outcome, lines = run_watch(make_probes(log_path=tmp_path / "nothing.txt"), seconds=2)

        assert about(lines, "log") == []
        assert outcome.exit_code == 0

    def test_a_log_that_cannot_be_read_is_said_once_and_the_rest_goes_on(
        self, make_probes: MakeProbes, tmp_path: Path
    ) -> None:
        outcome, lines = run_watch(make_probes(log_path=tmp_path), seconds=3)

        said = about(lines, "log")
        assert len(said) == 1
        assert said[0].startswith("+0s log: cannot look (")
        assert said[0].endswith("); the watch goes on")
        assert outcome.exit_code == 0


class TestOutcome:
    def outcome(self, **changes: object) -> Outcome:
        fields: dict[str, object] = {
            "elapsed": 7.0,
            "dialogs": 2,
            "dialog_stuck": False,
            "resolve_lost": False,
            "dialog_check_failing": False,
            "log_lines": 9,
            "log_hidden": 0,
        }
        return Outcome(**{**fields, **changes})  # type: ignore[arg-type]

    def test_nothing_wrong_is_no_trouble_and_exit_zero(self) -> None:
        outcome = self.outcome()

        assert (outcome.troubles, outcome.exit_code) == ((), 0)
        assert outcome.summary() == (
            "watch: ended after 7 s, no trouble; dialogs seen: 2, log lines: 9"
        )

    def test_every_kind_of_trouble_is_named_and_they_are_listed_together(self) -> None:
        outcome = self.outcome(
            dialog_stuck=True, resolve_lost=True, dialog_check_failing=True, log_hidden=3
        )

        assert outcome.exit_code == 1
        assert outcome.summary() == (
            "watch: ended after 7 s, TROUBLE (a dialog stayed open; Resolve went away; "
            "the dialog check was failing at the end); dialogs seen: 2, log lines: 9 (3 not shown)"
        )

    def test_an_interrupted_watch_says_so(self) -> None:
        assert self.outcome(interrupted=True).summary().startswith("watch: interrupted after 7 s")


class TestInterruption:
    def test_ctrl_c_ends_the_watch_with_a_summary_and_not_a_traceback(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        def sleep(seconds: float) -> None:
            manual_time.sleep(seconds)
            if len(manual_time.sleeps) == 2:
                raise KeyboardInterrupt

        probes = make_probes()
        probes = Probes(**{**probes.__dict__, "sleep": sleep})

        outcome, lines = run_watch(probes, seconds=60)

        assert outcome.interrupted
        assert lines[-1] == (
            "watch: interrupted after 1 s, no trouble; dialogs seen: 0, log lines: 0"
        )


class TestSystemWiring:
    def test_the_real_watch_reads_resolves_log_and_the_monotonic_clock(self) -> None:
        probes = Probes.system()

        assert probes.log_path == default_log_path()
        assert probes.monotonic is time.monotonic
        assert probes.sleep is time.sleep
