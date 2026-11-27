"""dvr-doctor command line: what each command prints, how it exits and how it refuses."""

from __future__ import annotations

import io
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import ManualTime, Rig, ScriptedProbe
from dvrkit.checks_packages import ModelLook
from dvrkit.doctor import Doctor, Probes
from dvrkit.doctor_cli import build_parser, execute, main
from dvrkit.errors import ResolveError
from dvrkit.guard_engine import GuardEngine, ToolCall, Verdict
from dvrkit.host import Listener
from dvrkit.script_files import read_text_file
from dvrkit.session import UNTITLED
from dvrkit.traps import LedgerError, Trap
from dvrkit.weights import FileLook, Model, PinnedFile, WeightsError
from resolve_fakes import FakeManager, FakeResolve
from resolve_fakes.host import HEALTHY_PROCESSES, FakeHost, ScriptedHost

MakeProbes = Callable[..., Probes]
WRAPPER = Path(__file__).resolve().parents[1] / "bin" / "dvr-doctor"
ALL_CHECKS = [
    "process",
    "ports",
    "dialog",
    "scripting",
    "project",
    "build",
    "config",
    "render-roots",
    "backup",
    "disk",
    "tools",
    "packages",
    "weights",
]


class RecordingStream(io.StringIO):
    """Remembers the order of writes and flushes, which a plain StringIO cannot tell apart."""

    def __init__(self) -> None:
        super().__init__()
        self.operations: list[str] = []

    def write(self, text: str) -> int:
        self.operations.append("write")
        return super().write(text)

    def flush(self) -> None:
        self.operations.append("flush")
        super().flush()


def run(argv: list[str], probes: Probes) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), Doctor(probes), out, err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def stopped_host() -> FakeHost:
    return FakeHost(processes=[], listeners=[])


@pytest.mark.usefixtures("healthy")
class TestStatus:
    def test_a_healthy_machine_prints_every_check_and_exits_zero(
        self, make_probes: MakeProbes
    ) -> None:
        code, out, err = run(["status"], make_probes())

        lines = out.splitlines()
        assert code == 0
        assert err == ""
        assert lines[0] == "[ok  ] process: Resolve is running (pid 4242)"
        assert lines[-1] == "status: 13 ok, 0 warn, 0 fail, 0 skip"
        assert len(lines) == 14
        assert out.endswith("\n")

    def test_a_failed_check_exits_one_and_still_prints_the_whole_report(
        self, make_probes: MakeProbes, stopped_host: FakeHost
    ) -> None:
        code, out, _ = run(["status"], make_probes(host=stopped_host))

        assert code == 1
        assert "[FAIL] ports: nothing listens on port 1144" in out
        assert out.splitlines()[-1].startswith("status: ")

    def test_json_carries_the_same_report(self, make_probes: MakeProbes) -> None:
        code, out, _ = run(["status", "--json"], make_probes())

        report = json.loads(out)
        assert code == 0
        assert (report["title"], report["ok"]) == ("status", True)
        assert [check["name"] for check in report["checks"]] == ALL_CHECKS

    def test_json_of_a_failed_run_says_so_and_exits_one(
        self, make_probes: MakeProbes, stopped_host: FakeHost
    ) -> None:
        code, out, _ = run(["status", "--json"], make_probes(host=stopped_host))

        assert code == 1
        assert json.loads(out)["ok"] is False


@pytest.mark.usefixtures("healthy")
class TestPreflight:
    def test_it_prints_only_the_checks_that_need_no_project(self, make_probes: MakeProbes) -> None:
        code, out, _ = run(["preflight"], make_probes())

        assert code == 0
        assert out.splitlines()[-1] == "preflight: 8 ok, 0 warn, 0 fail, 0 skip"

    def test_json_is_titled_preflight(self, make_probes: MakeProbes) -> None:
        _, out, _ = run(["preflight", "--json"], make_probes())

        assert json.loads(out)["title"] == "preflight"

    def test_a_failure_exits_one(self, make_probes: MakeProbes, stopped_host: FakeHost) -> None:
        assert run(["preflight"], make_probes(host=stopped_host))[0] == 1


class TestProbeBuild:
    def test_a_given_build_lists_what_was_never_confirmed_on_it(
        self, make_probes: MakeProbes
    ) -> None:
        code, out, err = run(["probe-build", "--build", "21.3.0.1"], make_probes())

        assert (code, err) == (0, "")
        assert out.endswith("\n")
        assert out.splitlines()[0] == (
            "Resolve build 21.3.0.1: 0 confirmed, 0 gone, 1 checked only on other builds, "
            "1 unchecked"
        )
        assert "Never checked on any build" not in out

    def test_all_adds_the_entries_never_checked_anywhere(self, make_probes: MakeProbes) -> None:
        _, out, _ = run(["probe-build", "--build", "21.1.1.10", "--all"], make_probes())

        assert "Never checked on any build:" in out
        assert "  never: Symnever" in out

    def test_without_a_build_the_one_resolve_reports_is_used(
        self, make_probes: MakeProbes, fake_manager: FakeManager
    ) -> None:
        probes = make_probes(resolve=FakeResolve(fake_manager, build="21.2.0.4"))

        _, out, _ = run(["probe-build"], probes)

        assert out.startswith("Resolve build 21.2.0.4: ")

    def test_a_blocked_resolve_is_refused_on_stderr_with_exit_two(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        code, out, err = run(["probe-build"], make_probes(dialogs=scripted_probe(default=True)))

        assert (code, out) == (2, "")
        assert err == (
            "dvr-doctor: cannot learn the build from Resolve "
            "(not tried: a blocking dialog is open)\n"
        )

    def test_a_resolve_that_reports_an_odd_build_is_refused_with_exit_two(
        self, make_probes: MakeProbes, fake_manager: FakeManager
    ) -> None:
        odd = FakeResolve(fake_manager, build="21.1.1.10b")

        code, out, err = run(["probe-build"], make_probes(resolve=odd))

        assert (code, out) == (2, "")
        assert err == "dvr-doctor: '21.1.1.10b' is not a dotted build number such as 21.1.1.10\n"

    def test_an_unreadable_ledger_is_refused_with_exit_two(self, make_probes: MakeProbes) -> None:
        def broken() -> tuple[Trap, ...]:
            raise LedgerError("the ledger is not valid JSON")

        code, out, err = run(["probe-build", "--build", "21.1.1.10"], make_probes(ledger=broken))

        assert (code, out) == (2, "")
        assert err == "dvr-doctor: the ledger is not valid JSON\n"


class TestWatch:
    def test_each_event_is_a_line_and_the_run_ends_with_a_summary(
        self, make_probes: MakeProbes
    ) -> None:
        code, out, err = run(["watch", "--seconds", "2"], make_probes())

        assert (code, err) == (0, "")
        assert out.splitlines() == [
            "watch: up to 2 s, every 1 s",
            "+0s process: Resolve is running (pid 4242)",
            "watch: ended after 2 s, no trouble; dialogs seen: 0, log lines: 0",
        ]
        assert out.endswith("\n")

    def test_a_minute_every_second_is_the_default(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        _, out, _ = run(["watch"], make_probes())

        assert out.splitlines()[0] == "watch: up to 60 s, every 1 s"
        assert len(manual_time.sleeps) == 60

    def test_the_poll_is_chosen_with_poll(
        self, make_probes: MakeProbes, manual_time: ManualTime
    ) -> None:
        _, out, _ = run(["watch", "--seconds", "4", "--poll", "2"], make_probes())

        assert out.splitlines()[0] == "watch: up to 4 s, every 2 s"
        assert manual_time.sleeps == [2.0, 2.0]

    def test_until_trouble_ends_at_a_stuck_dialog_and_exits_one(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probes = make_probes(dialogs=scripted_probe(default=True))

        code, out, _ = run(["watch", "--until-trouble"], probes)

        assert code == 1
        assert out.splitlines()[0] == "watch: up to 60 s, every 1 s; stops at the first trouble"
        assert out.splitlines()[-1] == (
            "watch: ended after 2 s, TROUBLE (a dialog stayed open); dialogs seen: 1, log lines: 0"
        )

    def test_a_resolve_that_goes_away_exits_one(self, make_probes: MakeProbes) -> None:
        host = ScriptedHost([HEALTHY_PROCESSES, []])

        code, _, _ = run(["watch", "--seconds", "3"], make_probes(host=host))

        assert code == 1

    @pytest.mark.parametrize(
        ("option", "value", "message"),
        [
            ("--seconds", "0", "seconds must be between 1 and 3600, got 0.0"),
            ("--seconds", "7200", "seconds must be between 1 and 3600, got 7200.0"),
            ("--seconds", "nan", "seconds must be between 1 and 3600, got nan"),
            ("--poll", "0.1", "poll must be between 0.5 and 60 seconds, got 0.1"),
        ],
    )
    def test_a_length_or_poll_out_of_range_is_refused_with_exit_two(
        self, make_probes: MakeProbes, option: str, value: str, message: str
    ) -> None:
        code, out, err = run(["watch", option, value], make_probes())

        assert (code, out) == (2, "")
        assert err == f"dvr-doctor: {message}\n"

    def test_a_watch_that_cannot_see_is_refused_with_exit_two(
        self, make_probes: MakeProbes, scripted_probe: type[ScriptedProbe]
    ) -> None:
        probe = scripted_probe([ResolveError("cannot look for dialogs: no display")])

        code, out, err = run(["watch"], make_probes(dialogs=probe))

        assert (code, out) == (2, "")
        assert err == (
            "dvr-doctor: the watch did not start, because without the dialog check it would "
            "only look quiet: cannot look for dialogs: no display\n"
        )

    def test_every_line_is_flushed_as_soon_as_it_is_written(self, make_probes: MakeProbes) -> None:
        stream = RecordingStream()
        args = build_parser().parse_args(["watch", "--seconds", "1"])

        execute(args, Doctor(make_probes()), stream, io.StringIO())

        assert stream.operations == ["write", "flush"] * 3


class TestRecover:
    def test_a_crashed_resolve_is_started_and_its_progress_is_printed(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig()

        code, out, err = run(["recover"], rig.probes)

        lines = out.splitlines()
        assert (code, err) == (0, "")
        assert lines[0].startswith(
            "recover: Resolve is not running and crashed: signal 11 (SIGSEGV)"
        )
        assert lines[-1] == "recover: Resolve is back after 8 s (pid 4242)"
        assert out.endswith("\n")
        assert rig.launcher.starts == 1

    def test_the_project_option_opens_that_project(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        code, out, _ = run(["recover", "--project", "real"], make_rig().probes)

        assert code == 0
        assert "+8s project: 'real' is open, page edit" in out.splitlines()
        assert fake_manager.events == ["load real"]

    def test_a_resolve_started_but_not_usable_exits_one_and_says_why(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe(default=True), ready_after=0.0)

        code, out, err = run(["recover"], rig.probes)

        assert (code, err) == (1, "")
        assert out.splitlines()[-1] == (
            "recover: Resolve was started (pid 4242) but is not usable after 2 s: "
            "a dialog is open in Resolve and freezes its scripting until a person dismisses it"
        )

    def test_a_running_resolve_is_refused_on_stderr_with_exit_two(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(host=FakeHost())

        code, out, err = run(["recover"], rig.probes)

        assert (code, out) == (2, "")
        assert err == (
            "dvr-doctor: Resolve is running (pid 4242); a running Resolve is never restarted, "
            "frozen or not: if it does not answer, dvr-doctor status says why\n"
        )
        assert rig.launcher.starts == 0

    def test_a_missing_crash_record_is_refused(self, make_rig: Callable[..., Rig]) -> None:
        code, out, err = run(["recover"], make_rig(crash=None).probes)

        assert (code, out) == (2, "")
        assert err.startswith("dvr-doctor: no crash is on record in ")

    @pytest.mark.parametrize("name", ["", "  ", UNTITLED])
    def test_a_project_that_cannot_be_opened_is_refused_before_a_start(
        self, make_rig: Callable[..., Rig], name: str
    ) -> None:
        rig = make_rig()

        code, out, err = run(["recover", "--project", name], rig.probes)

        assert (code, out) == (2, "")
        assert err.startswith("dvr-doctor: the project to open must be the name of a saved project")
        assert rig.launcher.starts == 0

    def test_a_start_that_fails_is_refused_after_the_crash_was_shown(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        rig = make_rig(start_error=ResolveError("could not start /opt/resolve/bin/resolve: no"))

        code, out, err = run(["recover"], rig.probes)

        assert code == 2
        assert out.splitlines()[0].startswith("recover: Resolve is not running and crashed")
        assert err == "dvr-doctor: could not start /opt/resolve/bin/resolve: no\n"

    def test_every_line_is_flushed_as_soon_as_it_is_written(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        stream = RecordingStream()
        args = build_parser().parse_args(["recover"])

        execute(args, Doctor(make_rig().probes), stream, io.StringIO())

        assert stream.operations == ["write", "flush"] * 6


class TestLaunch:
    """A start the user asked for: no crash is needed, and nothing that runs is started twice."""

    def test_a_resolve_that_is_not_running_is_started_without_a_crash_on_record(
        self, make_rig: Callable[..., Rig], fake_manager: FakeManager
    ) -> None:
        rig = make_rig(crash=None)

        code, out, err = run(["launch"], rig.probes)

        lines = out.splitlines()
        assert (code, err) == (0, "")
        assert (
            lines[0] == "launch: started Resolve (pid 4242); waiting up to 90 s for its scripting"
        )
        assert lines[-1] == "launch: Resolve answers after 8 s (pid 4242)"
        assert rig.launcher.starts == 1
        assert fake_manager.events == []

    def test_a_running_resolve_is_named_and_left_alone_with_exit_zero(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        # Running is said first, even on a machine that could not start one.
        rig = make_rig(host=FakeHost(), cannot_start="DISPLAY is not set")

        code, out, err = run(["launch"], rig.probes)

        assert (code, err) == (0, "")
        assert out == "launch: already running, pid 4242; nothing was started\n"
        assert rig.launcher.starts == 0

    def test_a_held_script_port_counts_as_running_and_its_holder_is_named(
        self, make_rig: Callable[..., Rig]
    ) -> None:
        held = [Listener("0.0.0.0", 1144, ("fuscript",)), Listener("0.0.0.0", 22)]
        rig = make_rig(host=FakeHost(processes=[], listeners=held))

        code, out, err = run(["launch"], rig.probes)

        assert (code, err) == (0, "")
        assert out == (
            "launch: port 1144 is in use by fuscript, so a Resolve may already run; nothing was "
            "started, and dvr-doctor status says whether it answers\n"
        )
        assert rig.launcher.starts == 0

    @pytest.mark.parametrize(
        ("host", "says"),
        [
            (
                FakeHost(processes=OSError("ps is not installed")),
                "cannot tell whether Resolve is running (ps is not installed)",
            ),
            (
                FakeHost(processes=[], listeners=OSError("ss failed")),
                "cannot tell whether port 1144 is free (ss failed)",
            ),
        ],
        ids=["processes", "ports"],
    )
    def test_any_doubt_that_none_runs_starts_nothing(
        self, make_rig: Callable[..., Rig], host: FakeHost, says: str
    ) -> None:
        rig = make_rig(host=host)

        code, out, err = run(["launch"], rig.probes)

        assert (code, out) == (2, "")
        assert err == f"dvr-doctor: {says}; nothing was started\n"
        assert rig.launcher.starts == 0

    def test_a_machine_that_cannot_start_it_is_refused(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(cannot_start="DISPLAY is not set; Resolve needs the desktop session")

        code, out, err = run(["launch"], rig.probes)

        assert (code, out) == (2, "")
        assert err == (
            "dvr-doctor: cannot start Resolve here: DISPLAY is not set; "
            "Resolve needs the desktop session\n"
        )
        assert rig.launcher.starts == 0

    def test_a_start_that_fails_is_refused(self, make_rig: Callable[..., Rig]) -> None:
        rig = make_rig(start_error=ResolveError("could not start /opt/resolve/bin/resolve: no"))

        code, out, err = run(["launch"], rig.probes)

        assert (code, out) == (2, "")
        assert err == "dvr-doctor: could not start /opt/resolve/bin/resolve: no\n"

    def test_a_resolve_started_but_not_usable_exits_one_and_says_why(
        self, make_rig: Callable[..., Rig], scripted_probe: type[ScriptedProbe]
    ) -> None:
        rig = make_rig(dialogs=scripted_probe(default=True), ready_after=0.0)

        code, out, err = run(["launch"], rig.probes)

        assert (code, err) == (1, "")
        assert out.splitlines()[-1] == (
            "launch: Resolve was started (pid 4242) but is not usable after 2 s: "
            "a dialog is open in Resolve and freezes its scripting until a person dismisses it"
        )

    def test_the_command_passes_the_real_guard_while_a_direct_start_asks(
        self, make_engine: Callable[..., GuardEngine]
    ) -> None:
        engine = make_engine(read=read_text_file)

        launch = engine.check(ToolCall("Bash", command=f"{WRAPPER} launch", cwd="/work"))
        direct = engine.check(ToolCall("Bash", command="/opt/resolve/bin/resolve", cwd="/work"))

        assert launch == Verdict()
        assert (direct.decision, direct.rules) == ("ask", ("G11",))


class TestParser:
    def test_a_command_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args([])

        assert stop.value.code == 2
        assert "required: command" in capsys.readouterr().err

    def test_a_build_that_is_not_a_dotted_number_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["probe-build", "--build", "beta"])

        assert stop.value.code == 2
        assert "'beta' is not a dotted build number such as 21.1.1.10" in capsys.readouterr().err

    def test_json_belongs_to_the_reports_and_not_to_probe_build(self) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["probe-build", "--json"])

        assert stop.value.code == 2

    def test_the_help_names_every_command(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--help"])

        shown = capsys.readouterr().out
        assert stop.value.code == 0
        assert shown.startswith("usage: dvr-doctor ")
        names = ("status", "preflight", "probe-build", "watch", "recover", "launch")
        assert all(name in shown for name in names)

    def test_a_watch_is_a_minute_every_second_unless_told_otherwise(self) -> None:
        args = build_parser().parse_args(["watch"])

        assert (args.seconds, args.poll, args.until_trouble) == (60.0, 1.0, False)

    def test_a_watch_length_must_be_a_number(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["watch", "--seconds", "soon"])

        assert stop.value.code == 2
        assert "argument --seconds: invalid float value: 'soon'" in capsys.readouterr().err

    def test_json_is_not_a_watch_option(self) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["watch", "--json"])

        assert stop.value.code == 2

    def test_a_recovery_opens_no_project_unless_asked(self) -> None:
        assert build_parser().parse_args(["recover"]).project is None
        assert build_parser().parse_args(["recover", "--project", "real"]).project == "real"

    def test_json_is_not_a_recover_option(self) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["recover", "--json"])

        assert stop.value.code == 2

    def test_verbose_comes_before_the_command(self) -> None:
        args = build_parser().parse_args(["-v", "status"])

        assert (args.verbose, args.command, args.json) == (True, "status", False)


class TestMain:
    @pytest.fixture
    def system_probes(
        self, monkeypatch: pytest.MonkeyPatch, make_probes: MakeProbes, healthy: None
    ) -> Probes:
        probes = make_probes()
        monkeypatch.setattr(Probes, "system", classmethod(lambda cls: probes))
        return probes

    @pytest.fixture
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    def test_it_runs_the_real_sources_and_returns_the_exit_code(
        self,
        system_probes: Probes,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["status"])

        assert code == 0
        assert capsys.readouterr().out.splitlines()[-1].startswith("status: 13 ok")

    def test_a_watch_runs_through_main_and_ends_with_its_summary(
        self,
        system_probes: Probes,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["watch", "--seconds", "1"])

        assert code == 0
        assert (
            capsys.readouterr()
            .out.splitlines()[-1]
            .startswith("watch: ended after 1 s, no trouble")
        )

    def test_a_recovery_of_a_running_resolve_is_refused_through_main(
        self,
        system_probes: Probes,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["recover"])

        assert code == 2
        assert capsys.readouterr().err.startswith("dvr-doctor: Resolve is running (pid 4242)")

    def test_the_arguments_default_to_the_command_line(
        self,
        system_probes: Probes,
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", ["dvr-doctor", "preflight"])

        assert main() == 0
        assert capsys.readouterr().out.splitlines()[-1].startswith("preflight: ")

    def test_only_bugs_reach_stderr_unless_verbose_is_asked_for(
        self, system_probes: Probes, logging_calls: list[dict[str, Any]]
    ) -> None:
        main(["status"])
        main(["-v", "status"])

        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]

    def test_the_log_goes_to_stderr_and_not_into_the_report(
        self,
        system_probes: Probes,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        main(["status"])

        assert logging_calls[0]["stream"] is sys.stderr


def model_look(*states: str) -> ModelLook:
    files = tuple(
        PinnedFile(f"f{n}", f"https://hf.co/f{n}", "0" * 64, 1_000_000) for n in range(len(states))
    )
    model = Model("speech", "dvr-transcribe", "MIT", "https://example.org/mit", "2026-11-05", files)
    folder = Path("/cache/speech")
    return ModelLook(
        model,
        tuple(
            FileLook(pinned, folder / pinned.file, state, None)  # type: ignore[arg-type]
            for pinned, state in zip(files, states, strict=True)
        ),
    )


class TestWeights:
    def test_each_model_is_listed_with_its_state_size_folder_and_licence(
        self, make_probes: MakeProbes
    ) -> None:
        looks = (model_look("absent", "absent"),)

        code, out, err = run(["weights"], make_probes(weights=lambda: looks))

        assert (code, err) == (0, "")
        assert out == (
            "speech: absent, 0.00 GB in /cache/speech; MIT (https://example.org/mit); "
            "for dvr-transcribe\n"
        )

    def test_a_wrong_file_in_the_cache_exits_one(self, make_probes: MakeProbes) -> None:
        looks = (model_look("present", "wrong size"),)

        code, out, _ = run(["weights"], make_probes(weights=lambda: looks))

        assert code == 1
        assert out.startswith("speech: f1 wrong size, ")

    def test_a_fetch_names_the_folder_it_filled(
        self, make_probes: MakeProbes, tmp_path: Path
    ) -> None:
        asked: list[str] = []

        def fetch(name: str) -> Path:
            asked.append(name)
            return tmp_path / name

        code, out, _ = run(["weights", "--fetch", "speech"], make_probes(fetch=fetch))

        assert (code, out, asked) == (0, f"speech: present in {tmp_path / 'speech'}\n", ["speech"])

    def test_a_fetch_that_is_refused_exits_two_with_the_reason(
        self, make_probes: MakeProbes
    ) -> None:
        def refused(name: str) -> Path:
            raise WeightsError(f"no model named {name!r} is pinned")

        code, out, err = run(["weights", "--fetch", "other"], make_probes(fetch=refused))

        assert (code, out) == (2, "")
        assert err == "dvr-doctor: no model named 'other' is pinned\n"
