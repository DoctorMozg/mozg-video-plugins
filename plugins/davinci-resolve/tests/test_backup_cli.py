"""dvr-backup: what it writes, what it refuses to start on, and how it fails."""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedProbe
from dvrkit.backup_cli import BackupSources, build_parser, execute, main
from dvrkit.backup_gate import BackupGate
from dvrkit.dialogs import DialogProbe, X11DialogProbe
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError, GuardConfig, load_config
from dvrkit.session import UNTITLED, connect_resolve
from resolve_fakes import FakeManager, FakeResolve, as_api

MakeSources = Callable[..., BackupSources]
FRESH_NOTE = "(the guard treats it as fresh for 30 min)"


@pytest.fixture
def connected() -> list[int]:
    """One entry for every time the command reached for Resolve."""
    return []


@pytest.fixture
def make_sources(
    fake_manager: FakeManager,
    scripted_probe: type[ScriptedProbe],
    config: GuardConfig,
    connected: list[int],
) -> MakeSources:
    """Sources over the fake Resolve; each test swaps the one it studies."""

    def make(
        *,
        dialogs: DialogProbe | None = None,
        read_config: Callable[[], GuardConfig] | None = None,
        connect: Callable[[], Any] | None = None,
    ) -> BackupSources:
        def reach() -> Any:  # noqa: ANN401
            connected.append(1)
            return as_api(FakeResolve(fake_manager))

        return BackupSources(
            connect=connect or reach,
            dialogs=dialogs or scripted_probe(),
            config=read_config or (lambda: config),
        )

    return make


def run(argv: list[str], sources: BackupSources) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), sources, out, err)
    return code, out.getvalue(), err.getvalue()


def written(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.drp"))


class TestBackup:
    def test_the_open_project_is_exported_to_a_new_file_and_the_place_is_said(
        self,
        make_sources: MakeSources,
        fake_manager: FakeManager,
        backup_folder: Path,
    ) -> None:
        code, out, err = run([], make_sources())

        (path,) = written(backup_folder)
        assert (code, err) == (0, "")
        assert re.fullmatch(r"real_snapshot_\d{8}-\d{6}\.drp", path.name)
        assert out == f"backup: {path}\nproject: real {FRESH_NOTE}\n"
        assert fake_manager.events == ["save", "export"]

    def test_the_label_goes_into_the_file_name(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        code, _, _ = run(["--label", "before-grade"], make_sources())

        (path,) = written(backup_folder)
        assert code == 0
        assert path.name.startswith("real_before-grade_")

    def test_the_project_that_is_open_is_the_one_saved_whatever_its_name(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.current = fake_manager.projects["scratch"]

        code, out, _ = run([], make_sources())

        (path,) = written(backup_folder)
        assert code == 0
        assert path.name.startswith("scratch_snapshot_")
        assert f"project: scratch {FRESH_NOTE}" in out

    def test_the_guard_counts_the_new_file_as_a_fresh_backup(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        gate = BackupGate(backup_folder, max_age=1800.0)
        assert not gate.status().fresh

        run([], make_sources())

        assert gate.status().fresh

    def test_the_folder_and_the_age_come_from_the_config(
        self, make_sources: MakeSources, config: GuardConfig, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere" / "backups"
        changed = replace(config, backup_dir=elsewhere, backup_max_age=7200.0)

        code, out, _ = run([], make_sources(read_config=lambda: changed))

        (path,) = written(elsewhere)
        assert code == 0
        assert out == f"backup: {path}\nproject: real (the guard treats it as fresh for 2 h)\n"

    def test_a_dialog_check_that_cannot_look_does_not_stop_the_backup(
        self,
        make_sources: MakeSources,
        scripted_probe: type[ScriptedProbe],
        backup_folder: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        blind = scripted_probe([ResolveError("cannot look for dialogs: is DISPLAY set?")])

        with caplog.at_level(logging.WARNING, logger="dvrkit.backup_cli"):
            code, _, _ = run([], make_sources(dialogs=blind))

        assert code == 0
        assert len(written(backup_folder)) == 1
        assert "going on without the dialog check: cannot look for dialogs" in caplog.text


class TestRefusals:
    """Nothing is tried, so nothing is saved, written or even asked of Resolve."""

    def assert_untouched(self, fake_manager: FakeManager, backup_folder: Path) -> None:
        assert fake_manager.events == []
        assert list(backup_folder.iterdir()) == []

    def test_a_dialog_in_the_way_is_refused_before_resolve_is_reached(
        self,
        make_sources: MakeSources,
        scripted_probe: type[ScriptedProbe],
        fake_manager: FakeManager,
        backup_folder: Path,
        connected: list[int],
    ) -> None:
        code, out, err = run([], make_sources(dialogs=scripted_probe(default=True)))

        assert (code, out) == (2, "")
        assert err == (
            "dvr-backup: a dialog is open in Resolve and would freeze every call: "
            "dismiss it, then run again\n"
        )
        assert connected == []
        self.assert_untouched(fake_manager, backup_folder)

    def test_a_resolve_that_does_not_answer_is_refused_with_its_own_words(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        def silent() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        code, out, err = run([], make_sources(connect=silent))

        assert (code, out) == (2, "")
        assert err == "dvr-backup: Resolve did not answer: is it running?\n"
        self.assert_untouched(fake_manager, backup_folder)

    def test_no_open_project_is_refused(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.current = None

        code, out, err = run([], make_sources())

        assert (code, out) == (2, "")
        assert (
            err == "dvr-backup: no project is open in Resolve; open the project to back up first\n"
        )
        self.assert_untouched(fake_manager, backup_folder)

    def test_the_untitled_project_is_refused_before_anything_is_saved(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.current = fake_manager.projects[UNTITLED]

        code, out, err = run([], make_sources())

        assert (code, out) == (2, "")
        assert err.startswith(f"dvr-backup: a session cannot be bound to {UNTITLED!r}")
        self.assert_untouched(fake_manager, backup_folder)

    def test_a_broken_config_is_refused_before_resolve_is_reached(
        self,
        make_sources: MakeSources,
        fake_manager: FakeManager,
        backup_folder: Path,
        connected: list[int],
    ) -> None:
        def broken() -> GuardConfig:
            raise ConfigError("/home/user/.config/davinci-resolve/config.json is not valid JSON")

        code, out, err = run([], make_sources(read_config=broken))

        assert (code, out) == (2, "")
        assert (
            err == "dvr-backup: /home/user/.config/davinci-resolve/config.json is not valid JSON\n"
        )
        assert connected == []
        self.assert_untouched(fake_manager, backup_folder)

    @pytest.mark.parametrize("label", ["///", "..", "   "])
    def test_a_label_with_nothing_usable_in_it_is_refused_before_any_save(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path, label: str
    ) -> None:
        code, out, err = run(["--label", label], make_sources())

        assert (code, out) == (2, "")
        assert "leaves nothing for a file name" in err
        self.assert_untouched(fake_manager, backup_folder)


class TestFailures:
    """Resolve was asked and no usable backup came out: exit one, with the reason."""

    def test_a_refused_export_leaves_no_backup_behind(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.export_ok = False

        code, out, err = run([], make_sources())

        assert (code, out) == (1, "")
        assert re.fullmatch(
            rf"dvr-backup: the backup {backup_folder}/real_snapshot_\S+\.drp "
            r"is not usable: ExportProject refused it\n",
            err,
        )
        assert written(backup_folder) == []

    def test_a_refused_save_stops_before_the_export(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.save_ok = False

        code, out, err = run([], make_sources())

        assert (code, out) == (1, "")
        assert err == "dvr-backup: SaveProject failed for 'real'\n"
        assert fake_manager.events == ["save"]
        assert list(backup_folder.iterdir()) == []

    def test_a_file_that_is_no_project_archive_is_set_aside_and_not_counted(
        self, make_sources: MakeSources, fake_manager: FakeManager, backup_folder: Path
    ) -> None:
        fake_manager.export_bytes = b"not an archive"

        code, out, err = run([], make_sources())

        assert (code, out) == (1, "")
        assert "not a readable zip archive" in err
        assert "set aside as" in err
        assert not BackupGate(backup_folder, max_age=1800.0).status().fresh

    def test_two_runs_in_one_second_do_not_overwrite_each_other(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("time.strftime", lambda _format: "20261019-120000")
        sources = make_sources()
        first = run([], sources)

        code, out, err = run([], sources)

        assert first[0] == 0
        assert (code, out) == (1, "")
        assert "backup target already exists" in err
        assert len(written(backup_folder)) == 1


class TestParser:
    def test_the_defaults(self) -> None:
        args = build_parser().parse_args([])

        assert (args.label, args.verbose) == ("snapshot", False)

    def test_label_and_verbose_are_taken(self) -> None:
        args = build_parser().parse_args(["-v", "--label", "before-cut"])

        assert (args.label, args.verbose) == ("before-cut", True)

    def test_an_option_it_does_not_have_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--json"])

        assert stop.value.code == 2
        assert "unrecognized arguments: --json" in capsys.readouterr().err


class TestMain:
    @pytest.fixture
    def system_sources(
        self, monkeypatch: pytest.MonkeyPatch, make_sources: MakeSources
    ) -> BackupSources:
        sources = make_sources()
        monkeypatch.setattr(BackupSources, "system", classmethod(lambda cls: sources))
        return sources

    @pytest.fixture
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    def test_the_real_sources_are_the_real_connection_dialog_probe_and_config(self) -> None:
        sources = BackupSources.system()

        assert sources.connect is connect_resolve
        assert sources.config is load_config
        assert isinstance(sources.dialogs, X11DialogProbe)

    def test_it_runs_the_real_sources_and_returns_the_exit_status(
        self,
        system_sources: BackupSources,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["--label", "wired"])

        printed = capsys.readouterr().out.splitlines()
        assert code == 0
        assert printed[0].startswith("backup: ")
        assert "real_wired_" in printed[0]

    def test_the_arguments_default_to_the_command_line(
        self,
        system_sources: BackupSources,
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", ["dvr-backup", "--label", "from-argv"])

        assert main() == 0
        assert "real_from-argv_" in capsys.readouterr().out

    def test_only_bugs_reach_stderr_unless_verbose_is_asked_for(
        self,
        system_sources: BackupSources,
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("time.strftime", lambda _format: "20261019-120001")
        main([])
        monkeypatch.setattr("time.strftime", lambda _format: "20261019-120002")
        main(["-v"])

        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]
