"""The doctor's visit: what is read, in what order, and what a failed source leaves intact."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import BUILD, HEALTHY_PACKAGES, LEDGER, ScriptedProbe
from dvrkit.backup_gate import Backup, BackupStatus
from dvrkit.checks_packages import ModelLook, PackageLook
from dvrkit.commands import CommandError
from dvrkit.crashes import default_crash_archive
from dvrkit.dialogs import X11DialogProbe
from dvrkit.doctor import TOOLS, Doctor, Probes, Visit, judge_visit
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError, GuardConfig, load_config
from dvrkit.host import SystemHost
from dvrkit.launcher import SystemLauncher
from dvrkit.readings import Read, ResolveFacts, Silent, Unread
from dvrkit.report import Check, Level, Report
from dvrkit.session import UNTITLED, connect_resolve
from dvrkit.sizes import GIB
from dvrkit.traps import LedgerError, Trap, load_traps
from dvrkit.weights import WeightsError
from resolve_fakes import FakeManager, FakeResolve, as_api
from resolve_fakes.host import HEALTHY_LISTENERS, HEALTHY_PROCESSES, HEALTHY_TOOLS, FakeHost

CHECK_ORDER = [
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


def by_name(report: Report) -> dict[str, Check]:
    return {check.name: check for check in report.checks}


class DeadResolve(FakeResolve):
    """What a Resolve handle does after a crash: every call raises a plain TypeError."""

    def GetProductName(self) -> str:
        raise TypeError("'NoneType' object is not callable")


class TestHealthyMachine:
    def test_every_check_passes_and_comes_in_report_order(
        self, make_probes: Callable[..., Probes], add_backup: Callable[..., Path]
    ) -> None:
        add_backup("real_20261019.drp", age=60.0)

        report = Doctor(make_probes()).status()

        assert report.title == "status"
        assert [(c.name, c.level) for c in report.checks] == [(n, Level.OK) for n in CHECK_ORDER]
        assert report.exit_code == 0

    def test_preflight_leaves_out_what_belongs_to_a_chosen_project(
        self, make_probes: Callable[..., Probes], add_backup: Callable[..., Path]
    ) -> None:
        add_backup("real_20261019.drp", age=60.0)

        report = Doctor(make_probes()).preflight()

        assert report.title == "preflight"
        assert [c.name for c in report.checks] == [
            "process",
            "ports",
            "dialog",
            "scripting",
            "config",
            "render-roots",
            "disk",
            "tools",
        ]

    def test_preflight_still_fails_when_a_check_in_it_fails(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        report = Doctor(make_probes(host=FakeHost(processes=[], listeners=[]))).preflight()

        assert report.failed
        assert by_name(report)["scripting"].level is Level.OK


class TestDialogFirst:
    def test_the_dialog_is_looked_for_before_resolve_is_called(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        events: list[str] = []

        class Recording(ScriptedProbe):
            def is_open(self) -> bool:
                events.append("dialog")
                return super().is_open()

        def connect() -> Any:  # noqa: ANN401
            events.append("connect")
            return as_api(FakeResolve(fake_manager))

        Doctor(make_probes(dialogs=Recording(), connect=connect)).status()

        assert events == ["dialog", "connect"]

    def test_an_open_dialog_keeps_resolve_from_being_called_at_all(
        self,
        make_probes: Callable[..., Probes],
        scripted_probe: type[ScriptedProbe],
        fake_manager: FakeManager,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        calls: list[str] = []

        def connect() -> Any:  # noqa: ANN401
            calls.append("connect")
            return as_api(FakeResolve(fake_manager))

        with caplog.at_level(logging.WARNING):
            doctor = Doctor(make_probes(dialogs=scripted_probe(default=True), connect=connect))
            report = doctor.status()
        checks = by_name(report)

        assert calls == []
        assert "a blocking dialog is open; Resolve's scripting is not called" in caplog.text
        assert checks["dialog"].level is Level.FAIL
        assert [checks[n].level for n in ("scripting", "project", "build")] == [Level.SKIP] * 3
        assert checks["process"].level is Level.OK
        assert report.failed

    def test_a_dialog_check_that_cannot_look_still_tries_resolve(
        self, make_probes: Callable[..., Probes], scripted_probe: type[ScriptedProbe]
    ) -> None:
        blind = scripted_probe(default=ResolveError("cannot look for dialogs: DISPLAY is not set"))

        checks = by_name(Doctor(make_probes(dialogs=blind)).status())

        assert checks["dialog"].level is Level.WARN
        assert "DISPLAY is not set" in checks["dialog"].detail
        assert checks["scripting"].level is Level.OK


class TestFrozenResolve:
    def test_a_call_that_never_returns_is_reported_and_the_rest_of_the_report_survives(
        self, make_probes: Callable[..., Probes], frozen_connect: Callable[[], Any]
    ) -> None:
        report = Doctor(make_probes(connect=frozen_connect, timeout=0.05)).status()
        checks = by_name(report)

        assert [c.name for c in report.checks] == CHECK_ORDER
        assert checks["scripting"].level is Level.FAIL
        assert checks["scripting"].detail == "no answer within 0.05 s"
        assert "dismiss it" in (checks["scripting"].fix or "")
        assert checks["project"].level is Level.SKIP
        assert [checks[n].level for n in ("process", "ports", "dialog", "disk", "tools")] == [
            Level.OK
        ] * 5


class TestResolveFailures:
    def test_a_refusal_is_a_failed_scripting_check_with_the_reason(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def refuse() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        checks = by_name(Doctor(make_probes(connect=refuse)).status())

        assert checks["scripting"].level is Level.FAIL
        assert checks["scripting"].detail == "Resolve did not answer: is it running?"
        assert "External scripting" in (checks["scripting"].fix or "")
        assert checks["project"].level is Level.SKIP

    def test_a_handle_that_died_after_a_crash_is_a_refusal_and_not_a_traceback(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        dead = DeadResolve(fake_manager)

        checks = by_name(Doctor(make_probes(resolve=dead)).status())

        assert checks["scripting"].level is Level.FAIL
        assert checks["scripting"].detail == (
            "Resolve stopped answering (TypeError: 'NoneType' object is not callable)"
        )

    def test_a_resolve_that_is_not_studio_is_a_warning(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        free = FakeResolve(fake_manager, product="DaVinci Resolve", studio=False)

        check = by_name(Doctor(make_probes(resolve=free)).status())["scripting"]

        assert check.level is Level.WARN
        assert check.detail.startswith("DaVinci Resolve 21.1.1.10 answers")

    def test_the_untitled_project_is_a_warning(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        fake_manager.current = fake_manager.projects[UNTITLED]

        check = by_name(Doctor(make_probes()).status())["project"]

        assert check.level is Level.WARN
        assert "sessions refuse it" in check.detail

    def test_no_open_project_is_a_warning(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        fake_manager.current = None

        assert by_name(Doctor(make_probes()).status())["project"].detail == "no project is open"


class TestFailureIsolation:
    def test_processes_that_cannot_be_listed_leave_the_other_checks_alone(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost(processes=CommandError("ps", "failed (exit code 1)", ran=True))

        checks = by_name(Doctor(make_probes(host=host)).status())

        assert checks["process"].level is Level.WARN
        assert "cannot list processes" in checks["process"].detail
        assert [checks[n].level for n in ("ports", "scripting")] == [Level.OK, Level.OK]

    def test_sockets_that_cannot_be_listed_leave_the_other_checks_alone(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost(listeners=CommandError("ss", "could not run (missing)", ran=False))

        checks = by_name(Doctor(make_probes(host=host)).status())

        assert checks["ports"].level is Level.WARN
        assert checks["process"].level is Level.OK

    def test_a_bug_in_one_probe_shows_in_the_report_and_ends_nothing(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        report = Doctor(make_probes(host=FakeHost(listeners=RuntimeError("boom")))).status()

        assert (
            by_name(report)["ports"].detail == "cannot list sockets: unexpected RuntimeError: boom"
        )
        assert len(report.checks) == len(CHECK_ORDER)

    def test_a_broken_config_skips_what_needs_it_and_fails_the_report(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def broken() -> GuardConfig:
            raise ConfigError("/h/config.json is not valid JSON: Expecting value")

        doctor = Doctor(make_probes(read_config=broken))
        checks = by_name(doctor.status())

        assert checks["config"].level is Level.FAIL
        assert [checks[n].level for n in ("render-roots", "backup", "disk")] == [Level.SKIP] * 3
        assert [checks[n].level for n in ("scripting", "project", "tools")] == [Level.OK] * 3

    def test_without_a_config_the_backups_and_the_disk_are_unread_and_not_empty(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def broken() -> GuardConfig:
            raise ConfigError("/h/config.json is not valid JSON: Expecting value")

        visit = Doctor(make_probes(read_config=broken)).visit()

        assert visit.backup == Unread("needs a readable config")
        assert visit.free == {}

    def test_a_broken_ledger_fails_the_build_check_only(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def broken() -> tuple[Trap, ...]:
            raise LedgerError("the ledger is not valid JSON")

        checks = by_name(Doctor(make_probes(ledger=broken)).status())

        assert checks["build"].level is Level.FAIL
        assert checks["scripting"].level is Level.OK

    def test_helper_tools_that_cannot_be_looked_up_are_a_warning(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost(tools=OSError("PATH is unreadable"))

        check = by_name(Doctor(make_probes(host=host)).status())["tools"]

        assert check.level is Level.WARN
        assert check.detail == "could not look for the helper tools: PATH is unreadable"


class TestDiskFolders:
    def test_the_backup_folder_and_every_render_root_are_measured_once_each(
        self, make_probes: Callable[..., Probes], config: GuardConfig
    ) -> None:
        host = FakeHost()

        Doctor(make_probes(host=host)).status()

        assert host.measured == [config.backup_dir, *config.render_roots]

    def test_a_root_that_is_also_the_backup_folder_is_measured_once(
        self, make_probes: Callable[..., Probes], config: GuardConfig
    ) -> None:
        same = replace(config, render_roots=(config.backup_dir, Path("/mnt/render")))
        host = FakeHost()

        Doctor(make_probes(host=host, read_config=lambda: same)).status()

        assert host.measured == [config.backup_dir, Path("/mnt/render")]

    def test_a_nearly_full_volume_fails_the_check_and_names_the_folder(
        self, make_probes: Callable[..., Probes], config: GuardConfig
    ) -> None:
        host = FakeHost(free={Path("/mnt/render"): 3 * GIB})

        check = by_name(Doctor(make_probes(host=host)).status())["disk"]

        assert check.level is Level.FAIL
        assert "/mnt/render: 3.0 GiB free" in check.detail

    def test_a_folder_that_cannot_be_measured_is_a_warning_and_the_others_are_still_read(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost(free={Path("/mnt/render"): OSError("stale file handle")})

        check = by_name(Doctor(make_probes(host=host)).status())["disk"]

        assert check.level is Level.WARN
        assert "/mnt/render: stale file handle" in check.detail
        assert "100.0 GiB free" in check.detail


class TestBackups:
    def test_a_backup_inside_the_age_limit_is_ok(
        self, make_probes: Callable[..., Probes], add_backup: Callable[..., Path]
    ) -> None:
        add_backup("real_a.drp", age=600.0)

        check = by_name(Doctor(make_probes()).status())["backup"]

        assert (check.level, check.detail) == (
            Level.OK,
            "newest backup real_a.drp is 10 min old (limit 30 min)",
        )

    def test_the_age_limit_comes_from_the_config(
        self,
        make_probes: Callable[..., Probes],
        add_backup: Callable[..., Path],
        config: GuardConfig,
    ) -> None:
        add_backup("real_a.drp", age=3600.0)
        patient = replace(config, backup_max_age=7200.0)

        check = by_name(Doctor(make_probes(read_config=lambda: patient)).status())["backup"]

        assert check.level is Level.OK

    def test_an_old_backup_is_a_warning(
        self, make_probes: Callable[..., Probes], add_backup: Callable[..., Path]
    ) -> None:
        add_backup("real_a.drp", age=7200.0)

        assert by_name(Doctor(make_probes()).status())["backup"].level is Level.WARN

    def test_no_backup_at_all_is_a_warning(self, make_probes: Callable[..., Probes]) -> None:
        check = by_name(Doctor(make_probes()).status())["backup"]

        assert check.level is Level.WARN
        assert "no .drp backup" in check.detail

    def test_a_backup_folder_that_does_not_exist_yet_is_the_same_warning(
        self, make_probes: Callable[..., Probes], config: GuardConfig, tmp_path: Path
    ) -> None:
        missing = replace(config, backup_dir=tmp_path / "never-made")

        check = by_name(Doctor(make_probes(read_config=lambda: missing)).status())["backup"]

        assert check.level is Level.WARN
        assert "no .drp backup" in check.detail


class TestHelperTools:
    def test_versions_are_asked_for_the_tools_whose_version_decides_something(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost()

        Doctor(make_probes(host=host)).status()

        assert host.looked_up == list(TOOLS)
        assert dict(TOOLS) == {
            "ffmpeg": "-version",
            "ffprobe": "-version",
            "claude": "--version",
            "xwininfo": None,
            "jq": None,
        }

    def test_a_missing_required_tool_fails_the_report(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        host = FakeHost(tools={**HEALTHY_TOOLS, "ffprobe": None})

        report = Doctor(make_probes(host=host)).status()

        assert by_name(report)["tools"].level is Level.FAIL
        assert report.failed


class TestBuildView:
    def test_a_given_build_is_sorted_without_calling_resolve(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def refuse() -> Any:  # noqa: ANN401
            raise AssertionError("Resolve must not be called when the build is given")

        view = Doctor(make_probes(connect=refuse)).build_view("21.1.1.10")

        assert (view.build, len(view.confirmed), len(view.unchecked)) == (BUILD, 1, 1)

    def test_without_a_build_the_one_resolve_reports_is_used(
        self, make_probes: Callable[..., Probes], fake_manager: FakeManager
    ) -> None:
        newer = FakeResolve(fake_manager, build="21.3.0.1")

        view = Doctor(make_probes(resolve=newer)).build_view()

        assert (view.build, len(view.confirmed), len(view.elsewhere)) == ("21.3.0.1", 0, 1)

    def test_an_open_dialog_stops_the_question_before_resolve_is_asked(
        self, make_probes: Callable[..., Probes], scripted_probe: type[ScriptedProbe]
    ) -> None:
        doctor = Doctor(make_probes(dialogs=scripted_probe(default=True)))

        with pytest.raises(ResolveError) as raised:
            doctor.build_view()

        assert str(raised.value) == (
            "cannot learn the build from Resolve (not tried: a blocking dialog is open)"
        )

    def test_a_frozen_resolve_is_named_as_silence(
        self, make_probes: Callable[..., Probes], frozen_connect: Callable[[], Any]
    ) -> None:
        doctor = Doctor(make_probes(connect=frozen_connect, timeout=0.05))

        with pytest.raises(ResolveError) as raised:
            doctor.build_view()

        assert str(raised.value) == "cannot learn the build from Resolve (no answer within 0.05 s)"

    def test_a_build_that_is_not_a_dotted_number_is_refused(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        with pytest.raises(ValueError, match="not a dotted build number"):
            Doctor(make_probes()).build_view("beta")

    def test_an_unreadable_ledger_is_not_hidden(self, make_probes: Callable[..., Probes]) -> None:
        def broken() -> tuple[Trap, ...]:
            raise LedgerError("the ledger is not valid JSON")

        with pytest.raises(LedgerError, match="not valid JSON"):
            Doctor(make_probes(ledger=broken)).build_view("21.1.1.10")


def healthy_visit(**changes: object) -> Visit:
    base = Visit(
        processes=Read(HEALTHY_PROCESSES),
        listeners=Read(HEALTHY_LISTENERS),
        dialog=Read(False),
        facts=Read(
            ResolveFacts("DaVinci Resolve Studio", BUILD, True, "real", "edit", ("/home/user",))
        ),
        config=Read(GuardConfig(backup_dir=Path("/b"), render_roots=(Path("/home/user/r"),))),
        ledger=Read(LEDGER),
        backup=Read(BackupStatus(Backup(Path("/b/real.drp"), 60.0), True)),
        free={Path("/b"): Read(100 * GIB)},
        tools=Read(HEALTHY_TOOLS),
        packages=Read(HEALTHY_PACKAGES),
        weights=Read(()),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


class TestJudgeVisit:
    def test_a_healthy_visit_passes_everything_in_report_order(self) -> None:
        checks = judge_visit(healthy_visit())

        assert [(c.name, c.level) for c in checks] == [(n, Level.OK) for n in CHECK_ORDER]

    def test_a_scripting_answer_without_a_process_is_the_install_path_warning(self) -> None:
        checks = {c.name: c for c in judge_visit(healthy_visit(processes=Read([])))}

        assert checks["process"].level is Level.WARN
        assert "yet scripting answers" in checks["process"].detail

    def test_no_process_and_no_answer_is_a_stopped_resolve_and_its_ports_are_not_judged(
        self,
    ) -> None:
        visit = healthy_visit(
            processes=Read([]), facts=Unread("did not answer"), listeners=Read([])
        )

        checks = {c.name: c for c in judge_visit(visit)}

        assert checks["process"].level is Level.FAIL
        assert checks["ports"].level is Level.SKIP

    def test_a_running_resolve_with_nothing_on_the_script_port_fails_the_ports_check(self) -> None:
        checks = {c.name: c for c in judge_visit(healthy_visit(listeners=Read([])))}

        assert checks["ports"].level is Level.FAIL

    def test_a_running_resolve_that_does_not_answer_and_has_no_script_port_fails_the_ports_check(
        self,
    ) -> None:
        visit = healthy_visit(facts=Silent("no answer within 15 s"), listeners=Read([]))

        checks = {c.name: c for c in judge_visit(visit)}

        assert checks["ports"].level is Level.FAIL

    def test_an_answering_resolve_counts_as_running_even_when_processes_cannot_be_listed(
        self,
    ) -> None:
        visit = healthy_visit(processes=Unread("ps failed"), listeners=Read([]))

        checks = {c.name: c for c in judge_visit(visit)}

        assert checks["ports"].level is Level.FAIL

    def test_a_dialog_reading_reaches_the_scripting_judge(self) -> None:
        checks = {c.name: c for c in judge_visit(healthy_visit(dialog=Read(True)))}

        assert checks["scripting"].level is Level.SKIP

    def test_a_dialog_that_could_not_be_checked_does_not_skip_scripting(self) -> None:
        checks = {c.name: c for c in judge_visit(healthy_visit(dialog=Unread("no DISPLAY")))}

        assert checks["scripting"].level is Level.OK

    def test_a_failed_backup_look_with_a_good_config_is_its_own_warning(self) -> None:
        checks = {c.name: c for c in judge_visit(healthy_visit(backup=Unread("bug")))}

        assert checks["backup"].level is Level.WARN
        assert checks["backup"].detail == "could not look at the backups: bug"

    def test_a_failed_backup_look_without_a_config_is_skipped_for_the_config(self) -> None:
        visit = healthy_visit(config=Unread("broken"), backup=Unread("needs a readable config"))

        checks = {c.name: c for c in judge_visit(visit)}

        assert checks["backup"].level is Level.SKIP


class TestSystemProbes:
    def test_the_real_sources_are_wired_to_the_right_slots(self) -> None:
        probes = Probes.system()

        assert isinstance(probes.host, SystemHost)
        assert isinstance(probes.dialogs, X11DialogProbe)
        assert probes.connect is connect_resolve
        assert probes.config is load_config
        assert probes.ledger is load_traps
        assert probes.scripting_timeout == 15.0
        assert isinstance(probes.recovery.launcher, SystemLauncher)
        assert probes.recovery.crash_archive == default_crash_archive()


class TestPackagesAndWeights:
    def test_a_missing_package_warns_in_status_and_leaves_the_exit_status_alone(
        self, make_probes: Callable[..., Probes], add_backup: Callable[..., Path]
    ) -> None:
        add_backup("real_20261019.drp", age=60.0)
        absent = (*HEALTHY_PACKAGES, PackageLook("faster-whisper", "faster_whisper", None))

        report = Doctor(make_probes(packages=lambda: absent)).status()

        packages = by_name(report)["packages"]
        assert packages.level is Level.WARN
        assert "faster-whisper" in packages.detail
        assert report.exit_code == 0

    def test_neither_check_is_part_of_preflight(self, make_probes: Callable[..., Probes]) -> None:
        def broken() -> tuple[ModelLook, ...]:
            raise WeightsError("the pins file is broken")

        absent = (PackageLook("torch", "torch", None),)
        report = Doctor(make_probes(packages=lambda: absent, weights=broken)).preflight()

        assert {"packages", "weights"}.isdisjoint(c.name for c in report.checks)

    def test_a_weights_cache_that_cannot_be_read_is_a_warning_not_a_crash(
        self, make_probes: Callable[..., Probes]
    ) -> None:
        def broken() -> tuple[ModelLook, ...]:
            raise WeightsError("the pins file is broken")

        weights = by_name(Doctor(make_probes(weights=broken)).status())["weights"]

        assert (weights.level, weights.detail) == (
            Level.WARN,
            "cannot look at the weights cache: the pins file is broken",
        )
