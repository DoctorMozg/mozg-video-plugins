"""The checked session: project guard, switching, timelines, pages, saving, backups, waiting."""

from __future__ import annotations

import importlib
import json
import logging
import re
import stat
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from dvrkit import session as session_module
from dvrkit.backup_gate import BackupGate
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError
from dvrkit.session import ResolveSession, archive_problem, connect_resolve, load_scripting
from resolve_fakes import DRP, FakeManager, FakeResolve, as_api, make_drp

if TYPE_CHECKING:
    from conftest import ScriptedProbe, SessionFactory
    from DaVinciResolveScript import Resolve

    Probes = type[ScriptedProbe]

MODULE = "DaVinciResolveScript"
NO_NUMBERS = [True, False, "5", None]


class TestProjectGuard:
    def test_the_named_project_is_handed_out(self, make_session: SessionFactory) -> None:
        assert make_session().project.GetName() == "real"

    def test_another_open_project_is_refused_with_both_names(
        self, make_session: SessionFactory
    ) -> None:
        with pytest.raises(ResolveError, match=r"'real'.*'scratch'"):
            _ = make_session("scratch").project

    def test_no_open_project_is_refused(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.current = None

        with pytest.raises(ResolveError, match="None"):
            _ = make_session().project

    def test_the_check_runs_on_every_access_not_once(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        session = make_session()
        assert session.project is not None
        fake_manager.current = fake_manager.projects["scratch"]

        with pytest.raises(ResolveError, match="nothing was changed"):
            _ = session.project

    @pytest.mark.parametrize("name", ["", "   "])
    def test_a_session_needs_a_project_name(self, fake_manager: FakeManager, name: str) -> None:
        with pytest.raises(ValueError, match="name of the project"):
            ResolveSession(as_api(FakeResolve(fake_manager)), name)

    def test_a_session_is_never_bound_to_the_untitled_project(
        self, fake_manager: FakeManager
    ) -> None:
        with pytest.raises(ValueError, match="Untitled Project"):
            ResolveSession(as_api(FakeResolve(fake_manager)), session_module.UNTITLED)

    def test_the_pool_comes_from_the_checked_project(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        session = make_session()
        fake_manager.current = fake_manager.projects["scratch"]

        with pytest.raises(ResolveError, match="nothing was changed"):
            _ = session.pool


class TestOpenProject:
    def test_an_already_open_project_is_left_alone(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        make_session().open_project()

        assert fake_manager.events == []

    def test_the_open_project_is_saved_before_switching(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        make_session("scratch").open_project()

        assert fake_manager.events == ["save", "load scratch"]

    def test_an_untitled_project_is_not_worth_saving(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.current = fake_manager.projects[session_module.UNTITLED]

        make_session().open_project()

        assert fake_manager.events == ["load real"]

    def test_no_open_project_is_not_saved_either(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.current = None

        make_session().open_project()

        assert fake_manager.events == ["load real"]

    def test_a_failed_save_stops_the_switch(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.save_ok = False

        with pytest.raises(ResolveError, match="not switching"):
            make_session("scratch").open_project()

        assert fake_manager.events == ["save"]

    def test_an_unknown_project_is_reported(self, make_session: SessionFactory) -> None:
        with pytest.raises(ResolveError, match="could not open project 'ghost'"):
            make_session("ghost").open_project()


class TestTimelines:
    def test_a_timeline_is_found_by_name(self, make_session: SessionFactory) -> None:
        found = make_session().find_timeline("final")

        assert found is not None
        assert found.GetName() == "final"

    def test_a_missing_timeline_is_none_or_an_error(self, make_session: SessionFactory) -> None:
        session = make_session()

        assert session.find_timeline("ghost") is None
        with pytest.raises(ResolveError, match="'ghost' is not in project 'real'"):
            session.require_timeline("ghost")

    def test_names_that_exist_are_all_listed(self, make_session: SessionFactory) -> None:
        with pytest.raises(ResolveError, match="cut, final"):
            make_session().assert_timelines_free(["cut", "new", "final"])

    def test_free_names_pass(self, make_session: SessionFactory) -> None:
        make_session().assert_timelines_free(["new", "newer"])

    def test_activating_a_timeline_makes_it_current(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        session = make_session()

        session.activate(session.require_timeline("cut"))

        current = fake_manager.projects["real"].current
        assert current is not None
        assert current.GetName() == "cut"

    def test_a_refused_switch_is_an_error(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.projects["real"].accepts_timeline = False
        session = make_session()

        with pytest.raises(ResolveError, match="could not open timeline 'cut'"):
            session.activate(session.require_timeline("cut"))

    @pytest.mark.parametrize("opened", [None, "final"], ids=["nothing open", "another timeline"])
    def test_a_switch_answered_true_that_did_not_happen_is_an_error(
        self,
        fake_manager: FakeManager,
        make_session: SessionFactory,
        monkeypatch: pytest.MonkeyPatch,
        opened: str | None,
    ) -> None:
        project = fake_manager.projects["real"]
        project.current = project.timelines[1] if opened else None
        monkeypatch.setattr(project, "SetCurrentTimeline", lambda timeline: True)
        session = make_session()

        with pytest.raises(ResolveError, match="'cut' did not become the current one"):
            session.activate(session.require_timeline("cut"))


class TestOpenPage:
    def test_the_page_asked_for_is_shown_afterwards(self, make_session: SessionFactory) -> None:
        session = make_session()

        session.open_page("color")

        assert session.resolve.GetCurrentPage() == "color"

    def test_a_refused_page_is_named(
        self, make_session: SessionFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        session = make_session()
        monkeypatch.setattr(session.resolve, "OpenPage", lambda page: False)

        with pytest.raises(ResolveError, match="refused to open the color page"):
            session.open_page("color")

    def test_a_page_that_is_not_shown_is_an_error(
        self, make_session: SessionFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        session = make_session()
        monkeypatch.setattr(session.resolve, "OpenPage", lambda page: True)

        with pytest.raises(ResolveError, match="shows the 'edit' page, not 'color'"):
            session.open_page("color")

    @pytest.mark.parametrize("page", ["", "Edit", "timeline", "color "])
    def test_a_page_resolve_does_not_have_is_refused_before_any_call(
        self, make_session: SessionFactory, monkeypatch: pytest.MonkeyPatch, page: str
    ) -> None:
        session = make_session()
        calls: list[str] = []
        monkeypatch.setattr(session.resolve, "OpenPage", calls.append)

        with pytest.raises(ValueError, match="unknown page"):
            session.open_page(page)

        assert calls == []


class TestSave:
    def test_the_open_project_is_saved(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        make_session().save()

        assert fake_manager.events == ["save"]

    def test_another_open_project_is_never_saved(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.current = fake_manager.projects["scratch"]

        with pytest.raises(ResolveError, match="nothing was changed"):
            make_session().save()

        assert fake_manager.events == []

    def test_a_refused_save_names_the_project(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.save_ok = False

        with pytest.raises(ResolveError, match="SaveProject failed for 'real'"):
            make_session().save()


class TestBackup:
    def test_the_project_is_saved_then_exported_to_a_new_file(
        self, fake_manager: FakeManager, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        target = make_session().backup("before-v2")

        assert fake_manager.events == ["save", "export"]
        assert target.parent == backup_folder
        assert re.fullmatch(r"real_before-v2_\d{8}-\d{6}\.drp", target.name)
        assert target.read_bytes() == DRP

    def test_the_guard_counts_the_file_as_a_fresh_backup(
        self, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        gate = BackupGate(backup_folder, max_age=1800.0)
        assert not gate.status().fresh

        target = make_session().backup("before-edit")

        status = gate.status()
        assert status.fresh
        assert status.newest is not None
        assert status.newest.path == target

    def test_an_existing_file_is_never_overwritten(
        self, fake_manager: FakeManager, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        existing = backup_folder / "real_x_20260101-000000.drp"
        existing.write_bytes(b"mine")

        with pytest.raises(ResolveError, match="already exists"):
            make_session().backup("x", stamp="20260101-000000")

        assert existing.read_bytes() == b"mine"
        assert fake_manager.events == []

    def test_two_backups_in_one_second_do_not_overwrite_each_other(
        self, make_session: SessionFactory
    ) -> None:
        session = make_session()
        first = session.backup("x", stamp="20260101-000000")

        with pytest.raises(ResolveError, match="already exists"):
            session.backup("x", stamp="20260101-000000")

        assert first.read_bytes() == DRP

    def test_a_refused_export_is_an_error(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.export_ok = False

        with pytest.raises(ResolveError, match="ExportProject refused"):
            make_session().backup("x")

    def test_a_refused_export_that_left_a_file_leaves_no_backup_behind(
        self, fake_manager: FakeManager, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        fake_manager.export_ok = False
        fake_manager.export_leaves_partial = True

        with pytest.raises(ResolveError, match="ExportProject refused"):
            make_session().backup("x")

        assert BackupGate(backup_folder, max_age=1800.0).status().newest is None
        assert len(list(backup_folder.glob("*.failed-*"))) == 1

    def test_a_backup_that_left_no_file_is_not_believed(
        self, fake_manager: FakeManager, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        fake_manager.export_writes = False

        with pytest.raises(ResolveError, match="the file is missing"):
            make_session().backup("x")

        assert list(backup_folder.iterdir()) == []

    @pytest.mark.parametrize(
        ("written", "problem"),
        [
            pytest.param(b"", "the file is empty", id="empty"),
            pytest.param(
                b"plain text", r"not a readable zip archive \(File is not", id="not-a-zip"
            ),
            pytest.param(
                DRP[: len(DRP) // 2], r"not a readable zip archive \(File", id="cut-short"
            ),
            pytest.param(make_drp({"MediaPool/x.xml": b"x"}), "no project.xml", id="no-project"),
            pytest.param(make_drp({"sub/project.xml": b"x"}), "no project.xml", id="nested"),
        ],
    )
    def test_a_file_that_is_no_project_archive_is_set_aside_not_kept_as_a_backup(
        self,
        fake_manager: FakeManager,
        make_session: SessionFactory,
        backup_folder: Path,
        written: bytes,
        problem: str,
    ) -> None:
        fake_manager.export_bytes = written

        with pytest.raises(ResolveError, match=problem) as raised:
            make_session().backup("x")

        (aside,) = backup_folder.iterdir()
        assert ".failed-" in aside.name
        assert not aside.name.endswith(".drp")
        assert aside.read_bytes() == written
        message = str(raised.value)
        assert message.startswith(f"the backup {backup_folder}/real_x_")
        assert f"set aside as {aside}" in message
        assert BackupGate(backup_folder, max_age=1800.0).status().newest is None

    def test_two_failures_under_one_name_keep_both_files(
        self, fake_manager: FakeManager, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        fake_manager.export_bytes = b"junk"
        session = make_session()

        for _ in range(2):
            with pytest.raises(ResolveError, match="set aside"):
                session.backup("x", stamp="20260101-000000")

        assert len(list(backup_folder.iterdir())) == 2

    def test_a_refusal_that_left_no_file_has_nothing_to_set_aside(
        self,
        fake_manager: FakeManager,
        make_session: SessionFactory,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        fake_manager.export_ok = False

        with (
            caplog.at_level(logging.DEBUG, logger="dvrkit.session"),
            pytest.raises(ResolveError) as raised,
        ):
            make_session().backup("x")

        assert "set aside" not in str(raised.value)
        assert "set aside" not in caplog.text

    def test_a_failed_backup_that_cannot_be_set_aside_is_still_reported(
        self,
        fake_manager: FakeManager,
        make_session: SessionFactory,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        fake_manager.export_bytes = b"junk"

        def refuse(self: Path, target: Path) -> Path:
            raise PermissionError("read-only folder")

        monkeypatch.setattr(Path, "rename", refuse)

        with (
            caplog.at_level(logging.WARNING, logger="dvrkit.session"),
            pytest.raises(ResolveError, match="not a readable zip archive") as raised,
        ):
            make_session().backup("x")

        assert "set aside" not in str(raised.value)
        assert "could not set aside" in caplog.text

    def test_a_failed_save_stops_before_the_export(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.save_ok = False

        with pytest.raises(ResolveError, match="SaveProject failed"):
            make_session().backup("x")

        assert "export" not in fake_manager.events

    def test_a_label_cannot_point_out_of_the_backup_folder(
        self, make_session: SessionFactory, backup_folder: Path
    ) -> None:
        target = make_session().backup("../../evil")

        assert target.parent == backup_folder
        assert "/" not in target.name
        assert not (backup_folder.parent / "evil").exists()

    @pytest.mark.parametrize("label", ["", "   ", "..", "///", "./."])
    def test_a_label_with_nothing_usable_in_it_is_refused_before_any_call(
        self, fake_manager: FakeManager, make_session: SessionFactory, label: str
    ) -> None:
        with pytest.raises(ValueError, match="leaves nothing"):
            make_session().backup(label)

        assert fake_manager.events == []

    def test_a_project_name_with_spaces_becomes_a_clean_file_name(
        self, fake_manager: FakeManager, make_session: SessionFactory
    ) -> None:
        fake_manager.projects["Spring Reel/v2"] = fake_manager.projects["scratch"]
        fake_manager.projects["Spring Reel/v2"].name = "Spring Reel/v2"
        fake_manager.current = fake_manager.projects["Spring Reel/v2"]

        target = make_session("Spring Reel/v2").backup("x")

        assert target.name.startswith("Spring_Reel_v2_x_")

    def test_a_missing_backup_folder_is_created_private(
        self, fake_manager: FakeManager, tmp_path: Path
    ) -> None:
        folder = tmp_path / "new" / "backups"
        session = ResolveSession(
            as_api(FakeResolve(fake_manager)), "real", dialogs=None, backup_dir=folder
        )

        target = session.backup("x")

        assert target.parent == folder
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700

    def test_without_a_given_folder_the_config_decides(
        self, fake_manager: FakeManager, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        configured = tmp_path / "from-config"
        config_home = tmp_path / "xdg"
        (config_home / "davinci-resolve").mkdir(parents=True)
        (config_home / "davinci-resolve" / "config.json").write_text(
            json.dumps({"backup_dir": str(configured)}), encoding="utf-8"
        )
        monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
        session = ResolveSession(as_api(FakeResolve(fake_manager)), "real")

        target = session.backup("x")

        assert target.parent == configured

    def test_a_broken_config_is_reported_and_nothing_is_saved(
        self, fake_manager: FakeManager, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "davinci-resolve").mkdir()
        (tmp_path / "davinci-resolve" / "config.json").write_text("{not json", encoding="utf-8")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        session = ResolveSession(as_api(FakeResolve(fake_manager)), "real")

        with pytest.raises(ConfigError, match="not valid JSON"):
            session.backup("x")

        assert fake_manager.events == []


class TestArchiveProblem:
    def test_a_project_archive_has_no_problem(self, tmp_path: Path) -> None:
        path = tmp_path / "ok.drp"
        path.write_bytes(DRP)

        assert archive_problem(path) is None

    def test_a_folder_is_no_archive_and_the_cause_is_given(self, tmp_path: Path) -> None:
        problem = archive_problem(tmp_path)

        assert problem is not None
        assert problem.startswith("not a readable zip archive (")
        assert "Is a directory" in problem

    def test_a_file_that_is_not_there_is_missing(self, tmp_path: Path) -> None:
        assert archive_problem(tmp_path / "gone.drp") == "the file is missing"


class TestWaitUntil:
    def test_returns_at_once_when_already_done(self, make_session: SessionFactory) -> None:
        make_session().wait_until(lambda: True, timeout_s=1, what="x", poll_s=0)

    def test_polls_until_the_condition_holds(self, make_session: SessionFactory) -> None:
        calls: list[int] = []

        def done() -> bool:
            calls.append(1)
            return len(calls) >= 4

        make_session().wait_until(done, timeout_s=5, what="x", poll_s=0)

        assert len(calls) == 4

    def test_gives_up_after_the_timeout_and_says_what_it_waited_for(
        self, make_session: SessionFactory
    ) -> None:
        with pytest.raises(ResolveError, match=r"timed out.*the render"):
            make_session().wait_until(lambda: False, timeout_s=0.05, what="the render", poll_s=0.01)

    def test_a_dialog_that_stays_open_stops_the_wait(
        self, make_session: SessionFactory, scripted_probe: Probes
    ) -> None:
        session = make_session(dialogs=scripted_probe(default=True))

        with pytest.raises(ResolveError, match=r"dialog is open.*the render"):
            session.wait_until(lambda: False, timeout_s=5, what="the render", poll_s=0)

    def test_a_dialog_that_flickers_does_not(
        self, make_session: SessionFactory, scripted_probe: Probes
    ) -> None:
        session = make_session(dialogs=scripted_probe([True, True, False, True, True, False]))
        calls: list[int] = []

        def done() -> bool:
            calls.append(1)
            return len(calls) > 6

        session.wait_until(done, timeout_s=5, what="x", poll_s=0)

    def test_a_dialog_check_that_cannot_run_stops_the_wait(
        self, make_session: SessionFactory, scripted_probe: Probes
    ) -> None:
        blind = scripted_probe(default=ResolveError("cannot look for dialogs: no display"))

        with pytest.raises(ResolveError, match="cannot look for dialogs"):
            make_session(dialogs=blind).wait_until(
                lambda: False, timeout_s=5, what="the render", poll_s=0
            )

    def test_the_dialog_probe_is_not_asked_when_the_wait_is_over_at_once(
        self, make_session: SessionFactory, scripted_probe: Probes
    ) -> None:
        probe = scripted_probe()

        make_session(dialogs=probe).wait_until(lambda: True, timeout_s=1, what="x", poll_s=0)

        assert probe.looks == 0

    @pytest.mark.parametrize("timeout_s", [0, -1, float("nan"), float("inf")])
    def test_a_timeout_that_is_not_a_positive_number_is_refused(
        self, make_session: SessionFactory, timeout_s: float
    ) -> None:
        with pytest.raises(ValueError, match="timeout_s"):
            make_session().wait_until(lambda: True, timeout_s=timeout_s, what="x")

    @pytest.mark.parametrize("timeout_s", NO_NUMBERS, ids=repr)
    def test_a_timeout_that_is_no_number_is_refused_and_named(
        self, make_session: SessionFactory, timeout_s: object
    ) -> None:
        session = make_session()

        with pytest.raises(ValueError, match=r"^timeout_s\b"):
            session.wait_until(lambda: True, timeout_s=timeout_s, what="x")  # type: ignore[arg-type]

    @pytest.mark.parametrize("poll_s", [-1, float("nan"), float("inf")])
    def test_a_poll_interval_that_is_negative_or_not_a_number_is_refused(
        self, make_session: SessionFactory, poll_s: float
    ) -> None:
        with pytest.raises(ValueError, match="poll_s"):
            make_session().wait_until(lambda: True, timeout_s=1, what="x", poll_s=poll_s)

    @pytest.mark.parametrize("poll_s", NO_NUMBERS, ids=repr)
    def test_a_poll_interval_that_is_no_number_is_refused_and_named(
        self, make_session: SessionFactory, poll_s: object
    ) -> None:
        session = make_session()

        with pytest.raises(ValueError, match=r"^poll_s\b"):
            session.wait_until(lambda: True, timeout_s=1, what="x", poll_s=poll_s)  # type: ignore[arg-type]

    def test_the_probe_is_exposed_for_the_watchdog(
        self, make_session: SessionFactory, scripted_probe: Probes
    ) -> None:
        probe = scripted_probe()

        assert make_session(dialogs=probe).dialogs is probe


class FakeScripting:
    """The loader module: hands out the Resolve it was given, or nothing, or an error."""

    def __init__(self, resolve: Resolve | None = None, failure: Exception | None = None) -> None:
        self.resolve = resolve
        self.failure = failure
        self.asked: list[str] = []

    def scriptapp(self, app: str) -> Resolve | None:
        self.asked.append(app)
        if self.failure is not None:
            raise self.failure
        return self.resolve


class TestConnect:
    def test_the_resolve_object_comes_from_the_loader(self) -> None:
        resolve = as_api(object())
        scripting = FakeScripting(resolve=resolve)

        assert connect_resolve(loader=lambda _: scripting) is resolve
        assert scripting.asked == ["Resolve"]

    def test_the_modules_folder_is_passed_to_the_loader(self, tmp_path: Path) -> None:
        seen: list[Path | None] = []

        def loader(folder: Path | None) -> FakeScripting:
            seen.append(folder)
            return FakeScripting(resolve=as_api(object()))

        connect_resolve(tmp_path, loader)

        assert seen == [tmp_path]

    def test_no_answer_means_resolve_is_not_running(self) -> None:
        with pytest.raises(ResolveError, match=r"did not answer.*External scripting"):
            connect_resolve(loader=lambda _: FakeScripting(resolve=None))

    def test_an_error_from_the_script_server_is_wrapped_with_its_cause(self) -> None:
        scripting = FakeScripting(failure=ConnectionRefusedError("port 1144"))

        with pytest.raises(ResolveError, match=r"did not answer \(port 1144\)") as caught:
            connect_resolve(loader=lambda _: scripting)

        assert isinstance(caught.value.__cause__, ConnectionRefusedError)

    def test_a_session_attaches_without_switching_projects_by_default(
        self, fake_manager: FakeManager
    ) -> None:
        scripting = FakeScripting(resolve=as_api(FakeResolve(fake_manager)))

        session = ResolveSession.connect("real", loader=lambda _: scripting)

        assert session.project_name == "real"
        assert fake_manager.events == []

    def test_a_session_switches_only_when_asked(self, fake_manager: FakeManager) -> None:
        scripting = FakeScripting(resolve=as_api(FakeResolve(fake_manager)))

        ResolveSession.connect("scratch", open_if_needed=True, loader=lambda _: scripting)

        assert fake_manager.events == ["save", "load scratch"]


@pytest.fixture
def isolated_imports(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Hides any real DaVinciResolveScript, so the loader tests never reach a live Resolve."""
    hidden = [p for p in sys.path if (Path(p) / f"{MODULE}.py").exists()]
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p not in hidden])
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    monkeypatch.delenv("RESOLVE_SCRIPT_API", raising=False)
    importlib.invalidate_caches()
    yield
    sys.modules.pop(MODULE, None)


def write_loader(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{MODULE}.py").write_text(
        "def scriptapp(app):\n    return 'resolve via ' + app\n", encoding="utf-8"
    )
    importlib.invalidate_caches()
    return folder


@pytest.mark.usefixtures("isolated_imports")
class TestLoadScripting:
    def test_a_module_that_is_already_importable_is_used_as_it_is(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        write_loader(tmp_path / "first")
        monkeypatch.syspath_prepend(str(tmp_path / "first"))
        path_before = list(sys.path)

        module = load_scripting(tmp_path / "unused")

        assert str(module.scriptapp("Resolve")) == "resolve via Resolve"
        assert sys.path == path_before

    def test_the_given_modules_folder_is_added_when_the_import_fails(self, tmp_path: Path) -> None:
        folder = write_loader(tmp_path / "Modules")

        module = load_scripting(folder)

        assert str(module.scriptapp("Resolve")) == "resolve via Resolve"
        assert str(folder) in sys.path

    def test_resolve_script_api_names_the_folder_when_none_is_given(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_loader(tmp_path / "Scripting" / "Modules")
        monkeypatch.setenv("RESOLVE_SCRIPT_API", str(tmp_path / "Scripting"))

        module = load_scripting()

        assert str(module.scriptapp("Resolve")) == "resolve via Resolve"

    def test_without_the_variable_the_linux_install_folder_is_the_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("RESOLVE_SCRIPT_API", raising=False)

        assert session_module._modules_from_environment() == session_module.SCRIPTING_MODULES

    def test_a_folder_without_the_module_gives_a_hint_that_names_it(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()

        with pytest.raises(ResolveError, match=rf"not importable from {empty}.*PYTHONPATH"):
            load_scripting(empty)
