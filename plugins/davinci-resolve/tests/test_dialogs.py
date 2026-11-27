"""Dialog detection: the X11 probe, the streak counter and the watchdog thread."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest
from dvrkit import dialogs
from dvrkit.dialogs import DialogStreak, X11DialogProbe, dialog_watchdog
from dvrkit.errors import ResolveError
from resolve_fakes.runner import ScriptedRunner

if TYPE_CHECKING:
    from conftest import ScriptedProbe

    Probes = type[ScriptedProbe]

MESSAGE = '     0x4a00007 "Message": ("resolve" "resolve")'
MAIN_WINDOW = '0x1 "DaVinci Resolve": ("resolve" "resolve")'
NO_NUMBERS = [True, False, "5", None]


class TestX11DialogProbe:
    def test_the_message_window_class_means_a_dialog(self) -> None:
        assert X11DialogProbe(run=ScriptedRunner(MESSAGE)).is_open()

    def test_other_windows_do_not(self) -> None:
        assert not X11DialogProbe(run=ScriptedRunner(MAIN_WINDOW)).is_open()

    def test_an_empty_tree_is_no_dialog(self) -> None:
        assert not X11DialogProbe(run=ScriptedRunner("")).is_open()

    def test_the_listing_is_asked_for_with_a_time_limit_and_a_failure_check(self) -> None:
        runner = ScriptedRunner(MAIN_WINDOW)
        X11DialogProbe(listing=("xwininfo", "-root"), timeout=2.5, run=runner).is_open()

        ((command, kwargs),) = runner.calls
        assert command == ("xwininfo", "-root")
        assert kwargs["timeout"] == 2.5
        assert kwargs["check"] is True

    @pytest.mark.parametrize(
        ("windows", "expected"),
        [
            (b'0x1 "\xd0\x9f\xff\xfe": ("resolve" "resolve")\n', False),
            (
                b'0x1 "\xd0\x9f\xff\xfe": ("resolve" "resolve")\n'
                b'0x2 "Message": ("resolve" "resolve")\n',
                True,
            ),
        ],
        ids=["titles only", "dialog among them"],
    )
    def test_titles_that_are_not_text_do_not_break_the_check(
        self, windows: bytes, expected: bool
    ) -> None:
        # The first version of this check died on a Cyrillic title under the C locale.
        writer = f"import sys; sys.stdout.buffer.write({windows!r})"
        probe = X11DialogProbe(listing=(sys.executable, "-c", writer))

        assert probe.is_open() is expected

    def test_a_missing_xwininfo_is_an_error_and_not_an_answer(self) -> None:
        probe = X11DialogProbe(run=ScriptedRunner(failure=FileNotFoundError("xwininfo")))

        with pytest.raises(ResolveError, match="xwininfo could not run"):
            probe.is_open()

    @pytest.mark.parametrize(
        ("stderr", "said"),
        [
            ("xwininfo: error: unable to open display ''\n", "unable to open display ''"),
            ("", "exit code 1"),
            (None, "exit code 1"),
        ],
        ids=["no display", "silent failure", "no stderr at all"],
    )
    def test_a_listing_that_fails_is_an_error_that_says_why(
        self, stderr: str | None, said: str
    ) -> None:
        failure = subprocess.CalledProcessError(1, ["xwininfo"], stderr=stderr)
        probe = X11DialogProbe(run=ScriptedRunner(failure=failure))

        with pytest.raises(ResolveError, match=rf"cannot look for dialogs.*{said}"):
            probe.is_open()

    def test_a_listing_that_hangs_is_an_error(self) -> None:
        probe = X11DialogProbe(
            run=ScriptedRunner(failure=subprocess.TimeoutExpired(["xwininfo"], 5))
        )

        with pytest.raises(ResolveError, match="cannot look for dialogs"):
            probe.is_open()

    def test_the_error_names_the_program_that_was_asked(self) -> None:
        probe = X11DialogProbe(
            listing=("wininfo-x",), run=ScriptedRunner(failure=FileNotFoundError())
        )

        with pytest.raises(ResolveError, match="wininfo-x could not run"):
            probe.is_open()

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
    def test_a_timeout_that_is_not_a_positive_number_is_refused(self, timeout: float) -> None:
        with pytest.raises(ValueError, match="timeout"):
            X11DialogProbe(timeout=timeout)

    @pytest.mark.parametrize("timeout", NO_NUMBERS, ids=repr)
    def test_a_timeout_that_is_no_number_is_refused_and_named(self, timeout: object) -> None:
        with pytest.raises(ValueError, match=r"^timeout\b"):
            X11DialogProbe(timeout=timeout)  # type: ignore[arg-type]

    def test_an_empty_listing_command_is_refused(self) -> None:
        with pytest.raises(ValueError, match="listing"):
            X11DialogProbe(listing=())


class TestDialogStreak:
    def test_the_dialog_is_stuck_on_the_third_poll_in_a_row(self) -> None:
        streak = DialogStreak()

        assert [streak.update(True) for _ in range(3)] == [False, False, True]

    def test_a_poll_without_the_dialog_starts_the_count_over(self) -> None:
        streak = DialogStreak()
        answers = [True, True, False, True, True, False, True, True]

        assert not any(streak.update(answer) for answer in answers)
        assert streak.seen == 2

    def test_it_stays_stuck_while_the_dialog_stays(self) -> None:
        streak = DialogStreak(limit=2)

        assert [streak.update(True) for _ in range(4)] == [False, True, True, True]

    def test_the_limit_can_be_one(self) -> None:
        assert DialogStreak(limit=1).update(True)

    @pytest.mark.parametrize("limit", [0, -3])
    def test_a_limit_below_one_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match="limit"):
            DialogStreak(limit=limit)


class TestDialogWatchdog:
    def test_a_dialog_that_stays_open_ends_the_script(
        self, scripted_probe: Probes, caplog: pytest.LogCaptureFixture
    ) -> None:
        # The first answer is the look before the watch starts.
        probe = scripted_probe([False, *[True] * 10])
        stuck = threading.Event()

        with caplog.at_level("ERROR"), dialog_watchdog(probe, poll_s=0.01, on_stuck=stuck.set):
            assert stuck.wait(timeout=2)

        assert "dialog has been open" in caplog.text

    def test_a_dialog_that_flickers_does_not(self, scripted_probe: Probes) -> None:
        probe = scripted_probe([True, True, False] * 20)
        stuck = threading.Event()

        with dialog_watchdog(probe, poll_s=0.01, on_stuck=stuck.set):
            time.sleep(0.3)

        assert not stuck.is_set()

    def test_a_check_that_fails_once_does_not_end_the_watch(
        self, scripted_probe: Probes, caplog: pytest.LogCaptureFixture
    ) -> None:
        probe = scripted_probe([False, RuntimeError("boom")], default=True)
        stuck = threading.Event()

        with caplog.at_level("ERROR"), dialog_watchdog(probe, poll_s=0.01, on_stuck=stuck.set):
            assert stuck.wait(timeout=2)

        assert "dialog check failed" in caplog.text

    def test_a_check_that_keeps_failing_is_reported_once(
        self, scripted_probe: Probes, caplog: pytest.LogCaptureFixture
    ) -> None:
        probe = scripted_probe([False], default=RuntimeError("boom"))

        with caplog.at_level("ERROR"), dialog_watchdog(probe, poll_s=0.01):
            time.sleep(0.25)

        assert probe.looks > 3
        assert caplog.text.count("dialog check failed") == 1

    def test_a_watch_that_cannot_look_for_dialogs_does_not_start(
        self, scripted_probe: Probes
    ) -> None:
        probe = scripted_probe(default=ResolveError("cannot look for dialogs: no display"))
        before = threading.active_count()
        ran: list[str] = []

        with (
            pytest.raises(ResolveError, match="cannot look for dialogs"),
            dialog_watchdog(probe, poll_s=0.01),
        ):
            ran.append("the stage ran unwatched")

        assert ran == []
        assert threading.active_count() == before

    def test_leaving_the_block_stops_the_watch(self, scripted_probe: Probes) -> None:
        before = threading.active_count()

        with dialog_watchdog(scripted_probe(), poll_s=0.01):
            pass

        assert threading.active_count() == before

    @pytest.mark.parametrize("poll_s", [0, -1, float("nan"), float("inf")])
    def test_a_poll_interval_that_is_not_positive_is_refused_before_anything_starts(
        self, scripted_probe: Probes, poll_s: float
    ) -> None:
        probe = scripted_probe()

        with pytest.raises(ValueError, match="poll_s"), dialog_watchdog(probe, poll_s=poll_s):
            pass

        assert probe.looks == 0

    @pytest.mark.parametrize("poll_s", NO_NUMBERS, ids=repr)
    def test_a_poll_interval_that_is_no_number_is_refused_and_named(
        self, scripted_probe: Probes, poll_s: object
    ) -> None:
        probe = scripted_probe()

        with (
            pytest.raises(ValueError, match=r"^poll_s\b"),
            dialog_watchdog(probe, poll_s=poll_s),  # type: ignore[arg-type]
        ):
            pass

        assert probe.looks == 0

    def test_the_default_action_exits_with_the_documented_code(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        codes: list[int] = []
        monkeypatch.setattr(os, "_exit", codes.append)

        dialogs.end_script()

        assert codes == [dialogs.STUCK_EXIT_CODE] == [86]
