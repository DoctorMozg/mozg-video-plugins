"""dvr-project: the switch it makes, what it refuses, the read-back and the backup after it."""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedProbe
from dvrkit.backup_cli import BackupSources
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError, GuardConfig
from dvrkit.guard_engine import GuardEngine, ToolCall, Verdict
from dvrkit.project_cli import build_parser, execute, main
from dvrkit.script_files import read_text_file
from resolve_fakes import FakeClip, FakeResolve, as_api
from resolve_fakes.project import UNTITLED, FakeProject, untitled_resolve

FILM = "Film"
FRESH = f"project: {FILM} (the guard treats it as fresh for 30 min)"
WRAPPER = Path(__file__).resolve().parents[1] / "bin" / "dvr-project"
MakeSources = Callable[..., BackupSources]


@pytest.fixture
def connected() -> list[int]:
    """One entry for every time the command reached for Resolve."""
    return []


@pytest.fixture
def make_sources(
    scripted_probe: type[ScriptedProbe], config: GuardConfig, connected: list[int]
) -> MakeSources:
    """Sources over one fake Resolve; each test swaps the part it studies."""

    def make(
        resolve: FakeResolve,
        *,
        dialogs: ScriptedProbe | None = None,
        read_config: Callable[[], GuardConfig] | None = None,
    ) -> BackupSources:
        def reach() -> Any:  # noqa: ANN401
            connected.append(1)
            return as_api(resolve)

        return BackupSources(
            connect=reach,
            dialogs=dialogs or scripted_probe(),
            config=read_config or (lambda: config),
        )

    return make


def run(argv: list[str], sources: BackupSources) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), sources, out, err)
    return code, out.getvalue(), err.getvalue()


def backups(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.drp"))


def open_name(resolve: FakeResolve) -> str | None:
    current = resolve.manager.current
    return None if current is None else current.name


def named_open(name: str, *, saved: bool = True) -> FakeResolve:
    """Resolve with a named project open that holds one timeline."""
    resolve = untitled_resolve()
    project = FakeProject(name)
    project.pool.CreateEmptyTimeline("cut")
    resolve.manager.current = project
    if saved:
        resolve.manager.projects[name] = project
    return resolve


class TestOpen:
    def test_a_listed_project_replaces_the_blank_untitled_and_is_backed_up_at_once(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve((FILM,))

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        (path,) = backups(backup_folder)
        assert (code, err) == (0, "")
        assert out == f"switch: loaded {FILM!r}\nbackup: {path}\n{FRESH}\n"
        assert path.name.startswith(f"{FILM}_after-open_")
        # The blank Untitled is never saved: a save there opens a dialog (traps ledger).
        assert resolve.manager.events == [f"load {FILM}", "save", "export"]
        assert open_name(resolve) == FILM

    def test_a_name_that_is_not_listed_is_refused_and_create_is_named(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve(("Other",))

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        assert (code, out) == (2, "")
        assert err == (
            f"dvr-project: {FILM!r} is not in the project list of the current folder; "
            f"`dvr-project create --project {FILM}` makes it\n"
        )
        assert resolve.manager.events == []
        assert backups(backup_folder) == []


class TestCreate:
    def test_a_new_name_is_created_saved_listed_and_backed_up(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve()

        code, out, err = run(["create", "--project", FILM], make_sources(resolve))

        (path,) = backups(backup_folder)
        assert (code, err) == (0, "")
        assert out == f"switch: created and saved {FILM!r}\nbackup: {path}\n{FRESH}\n"
        assert path.name.startswith(f"{FILM}_after-create_")
        assert resolve.manager.events == [f"create {FILM}", "save", "save", "export"]
        assert FILM in resolve.manager.GetProjectListInCurrentFolder()

    def test_a_listed_name_is_reopened_instead_of_created(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve((FILM,))

        code, out, _ = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 0
        assert out.startswith(f"switch: loaded {FILM!r}\n")
        assert resolve.manager.events[0] == f"load {FILM}"
        assert len(backups(backup_folder)) == 1


class TestAlreadyOpen:
    @pytest.mark.parametrize("action", ["open", "create"])
    @pytest.mark.parametrize("saved", [True, False], ids=["saved", "never saved"])
    def test_the_named_project_stays_and_is_backed_up(
        self, make_sources: MakeSources, backup_folder: Path, action: str, saved: bool
    ) -> None:
        resolve = named_open(FILM, saved=saved)

        code, out, _ = run([action, "--project", FILM], make_sources(resolve))

        assert code == 0
        assert out.startswith(f"switch: none, {FILM!r} is already open\n")
        assert resolve.manager.events == ["save", "export"]
        assert len(backups(backup_folder)) == 1


def holding_a_clip() -> FakeResolve:
    resolve = untitled_resolve((FILM,))
    current = resolve.manager.current
    assert current is not None
    current.pool.root.clips.append(FakeClip("a.mov", 24))
    return resolve


def holding_a_bin() -> FakeResolve:
    resolve = untitled_resolve((FILM,))
    current = resolve.manager.current
    assert current is not None
    current.pool.AddSubFolder(current.pool.root, "takes")
    return resolve


def a_saved_untitled() -> FakeResolve:
    resolve = untitled_resolve((FILM,))
    resolve.manager.SaveProject()
    resolve.manager.events.clear()
    return resolve


def a_saved_empty_project() -> FakeResolve:
    resolve = untitled_resolve((FILM, "New Project 9"))
    resolve.manager.current = resolve.manager.projects["New Project 9"]
    return resolve


def another_project() -> FakeResolve:
    resolve = named_open("Other")
    resolve.manager.projects[FILM] = FakeProject(FILM)
    return resolve


class TestOpenFromWork:
    """A project that holds work is backed up, which saves it, and only then replaced."""

    def test_the_open_project_is_backed_up_before_the_listed_one_is_loaded(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = another_project()

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        after, before = backups(backup_folder)
        assert (code, err) == (0, "")
        assert before.name.startswith("Other_before-switch_")
        assert after.name.startswith(f"{FILM}_after-open_")
        assert out == (
            f"backup: {before}\nproject: Other (the guard treats it as fresh for 30 min)\n"
            f"switch: loaded {FILM!r}\nbackup: {after}\n{FRESH}\n"
        )
        assert resolve.manager.events == ["save", "export", f"load {FILM}", "save", "export"]
        assert open_name(resolve) == FILM

    def test_a_failed_backup_leaves_the_open_project_in_place(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = another_project()
        resolve.manager.export_ok = False

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        assert (code, out) == (1, "")
        assert "ExportProject refused it" in err
        assert (resolve.manager.events, open_name(resolve)) == (["save", "export"], "Other")

    def test_a_refused_save_stops_before_the_load(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = another_project()
        resolve.manager.save_ok = False

        code, _, err = run(["open", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert "SaveProject failed" in err
        assert (resolve.manager.events, open_name(resolve)) == (["save"], "Other")
        assert backups(backup_folder) == []

    def test_a_listed_name_given_to_create_is_opened_the_same_way(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = another_project()

        code, out, _ = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 0
        assert "switch: loaded" in out
        assert resolve.manager.events == ["save", "export", f"load {FILM}", "save", "export"]
        assert len(backups(backup_folder)) == 2

    def test_a_project_that_is_not_listed_is_refused_before_anything_is_saved(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = named_open("Other")

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        assert (code, out) == (2, "")
        assert "is not in the project list" in err
        assert (resolve.manager.events, backups(backup_folder)) == ([], [])


class TestReplacesEmpty:
    @pytest.mark.parametrize("action", ["open", "create"])
    def test_an_empty_saved_project_is_replaced_without_a_backup_of_it(
        self, make_sources: MakeSources, backup_folder: Path, action: str
    ) -> None:
        resolve = a_saved_empty_project()

        code, _, _ = run([action, "--project", FILM], make_sources(resolve))

        (path,) = backups(backup_folder)
        assert code == 0
        assert path.name.startswith(f"{FILM}_after-")
        assert resolve.manager.events == [f"load {FILM}", "save", "export"]

    def test_create_makes_a_new_project_in_place_of_an_empty_saved_one(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = a_saved_empty_project()

        code, out, _ = run(["create", "--project", "Fresh"], make_sources(resolve))

        assert code == 0
        assert out.startswith("switch: created and saved 'Fresh'\n")
        assert open_name(resolve) == "Fresh"
        assert resolve.manager.events == ["create Fresh", "save", "save", "export"]
        # Nothing is deleted: the empty project stays in the list.
        assert "New Project 9" in resolve.manager.GetProjectListInCurrentFolder()


class TestRefusals:
    """Nothing is switched, saved or written; only reads reach Resolve."""

    @pytest.mark.parametrize(
        ("make", "objection"),
        [
            (holding_a_clip, "its media pool holds 1 item(s)"),
            (holding_a_bin, "its media pool holds 1 bin(s)"),
            (another_project, "it holds 1 timeline(s)"),
        ],
        ids=["clip", "bin", "another project"],
    )
    def test_a_new_project_does_not_replace_one_that_holds_work(
        self,
        make_sources: MakeSources,
        backup_folder: Path,
        make: Callable[[], FakeResolve],
        objection: str,
    ) -> None:
        resolve = make()
        resolve.manager.projects.pop(FILM)
        before = open_name(resolve)

        code, out, err = run(["create", "--project", FILM], make_sources(resolve))

        assert (code, out) == (2, "")
        assert err.startswith(f"dvr-project: the open project {before!r} is not empty, so a new ")
        assert objection in err
        assert (resolve.manager.events, open_name(resolve)) == ([], before)
        assert backups(backup_folder) == []

    def test_an_untitled_project_with_work_that_was_never_saved_is_not_saved_for_a_backup(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = holding_a_clip()

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        assert (code, out) == (2, "")
        assert f"the open {UNTITLED} was never saved and holds work" in err
        assert err.endswith(f"save it in Resolve, then open {FILM!r}\n")
        assert (resolve.manager.events, open_name(resolve)) == ([], UNTITLED)
        assert backups(backup_folder) == []

    @pytest.mark.parametrize(
        ("name", "says"),
        [
            ("", "the project name must be a non-empty text, got ''"),
            ("  ", "the project name must be a non-empty text, got '  '"),
            (UNTITLED, f"{UNTITLED!r} is the name Resolve gives a new project; pick another"),
        ],
        ids=["empty", "blank", "untitled"],
    )
    def test_a_name_that_cannot_be_a_project_is_refused_before_resolve_is_reached(
        self, make_sources: MakeSources, connected: list[int], name: str, says: str
    ) -> None:
        code, _, err = run(["create", "--project", name], make_sources(untitled_resolve()))

        assert (code, err) == (2, f"dvr-project: {says}\n")
        assert connected == []

    def test_a_dialog_in_the_way_is_refused_before_resolve_is_reached(
        self,
        make_sources: MakeSources,
        scripted_probe: type[ScriptedProbe],
        connected: list[int],
    ) -> None:
        sources = make_sources(untitled_resolve(), dialogs=scripted_probe(default=True))

        code, _, err = run(["create", "--project", FILM], sources)

        assert code == 2
        assert err == (
            "dvr-project: a dialog is open in Resolve and would freeze every call: "
            "dismiss it, then run again\n"
        )
        assert connected == []

    def test_a_dialog_check_that_cannot_look_only_warns(
        self,
        make_sources: MakeSources,
        scripted_probe: type[ScriptedProbe],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        blind = scripted_probe([ResolveError("cannot look for dialogs: is DISPLAY set?")])

        with caplog.at_level(logging.WARNING):
            code, _, _ = run(
                ["create", "--project", FILM], make_sources(untitled_resolve(), dialogs=blind)
            )

        assert code == 0
        assert "going on without the dialog check" in caplog.text

    def test_a_broken_config_is_refused_before_resolve_is_reached(
        self, make_sources: MakeSources, connected: list[int]
    ) -> None:
        def broken() -> GuardConfig:
            raise ConfigError("config.json is not valid JSON")

        sources = make_sources(untitled_resolve(), read_config=broken)

        code, _, err = run(["create", "--project", FILM], sources)

        assert (code, err) == (2, "dvr-project: config.json is not valid JSON\n")
        assert connected == []

    def test_a_resolve_that_does_not_answer_is_refused_with_its_own_words(
        self, make_sources: MakeSources
    ) -> None:
        sources = make_sources(untitled_resolve())

        def silent() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        code, _, err = run(
            ["create", "--project", FILM], BackupSources(silent, sources.dialogs, sources.config)
        )

        assert (code, err) == (2, "dvr-project: Resolve did not answer: is it running?\n")

    @pytest.mark.parametrize(
        ("answer", "says"),
        [
            (None, "Resolve gave None for the project list, not a list"),
            (
                TypeError("'NoneType' object is not callable"),
                "Resolve stopped answering at the project list (TypeError: ",
            ),
        ],
        ids=["wrong kind", "dead handle"],
    )
    def test_a_project_list_that_cannot_be_read_for_the_name_is_a_refusal(
        self,
        make_sources: MakeSources,
        monkeypatch: pytest.MonkeyPatch,
        answer: object,
        says: str,
    ) -> None:
        resolve = untitled_resolve()
        # The first read is the state's, which holds its own checks; the second looks for the name.
        answers: list[object] = [[], answer]

        def listing() -> object:
            given = answers.pop(0)
            if isinstance(given, Exception):
                raise given
            return given

        monkeypatch.setattr(resolve.manager, "GetProjectListInCurrentFolder", listing)

        code, _, err = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 2
        assert err.startswith(f"dvr-project: {says}")
        assert (answers, resolve.manager.events) == ([], [])


def keep_untitled(project_name: str) -> FakeProject:
    """A switch call that answers with a project but leaves the open one where it was."""
    return FakeProject(project_name)


class TestSwitchFailures:
    """Exit 1: Resolve was asked, and nothing is saved or backed up after the failure."""

    def assert_nothing_written(self, resolve: FakeResolve, backup_folder: Path) -> None:
        assert "save" not in resolve.manager.events
        assert "export" not in resolve.manager.events
        assert backups(backup_folder) == []

    @pytest.mark.parametrize(
        ("action", "saved", "call"),
        [("open", (FILM,), "LoadProject"), ("create", (), "CreateProject")],
        ids=["load", "create"],
    )
    def test_a_read_back_mismatch_stops_before_any_save(
        self,
        make_sources: MakeSources,
        backup_folder: Path,
        monkeypatch: pytest.MonkeyPatch,
        action: str,
        saved: tuple[str, ...],
        call: str,
    ) -> None:
        resolve = untitled_resolve(saved)
        monkeypatch.setattr(resolve.manager, call, keep_untitled)

        code, out, err = run([action, "--project", FILM], make_sources(resolve))

        assert (code, out) == (1, "")
        assert err == (
            f"dvr-project: after the switch the open project is {UNTITLED!r}, not {FILM!r}; "
            "nothing was saved or backed up\n"
        )
        self.assert_nothing_written(resolve, backup_folder)

    def test_no_open_project_after_the_switch_is_a_mismatch(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        resolve = untitled_resolve((FILM,))

        def load(project_name: str) -> FakeProject:
            resolve.manager.current = None
            return FakeProject(project_name)

        monkeypatch.setattr(resolve.manager, "LoadProject", load)

        code, _, err = run(["open", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert f"the open project is None, not {FILM!r}" in err
        self.assert_nothing_written(resolve, backup_folder)

    def test_a_create_that_gives_none_is_a_stop(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        resolve = untitled_resolve()
        monkeypatch.setattr(resolve.manager, "CreateProject", lambda project_name: None)

        code, _, err = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert err == (
            f"dvr-project: CreateProject({FILM!r}) gave None, so no project was made; "
            "the name may be taken\n"
        )
        self.assert_nothing_written(resolve, backup_folder)

    def test_a_load_that_gives_none_is_a_stop(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        resolve = untitled_resolve((FILM,))
        monkeypatch.setattr(resolve.manager, "LoadProject", lambda project_name: None)

        code, _, err = run(["open", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert err == f"dvr-project: LoadProject({FILM!r}) gave None, so the project did not open\n"
        self.assert_nothing_written(resolve, backup_folder)

    def test_a_handle_that_dies_in_the_switch_is_a_failure(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        resolve = untitled_resolve((FILM,))

        def dead(project_name: str) -> None:
            raise AttributeError("'NoneType' object has no attribute 'LoadProject'")

        monkeypatch.setattr(resolve.manager, "LoadProject", dead)

        code, _, err = run(["open", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert err.startswith(
            "dvr-project: Resolve stopped answering at LoadProject (AttributeError"
        )
        self.assert_nothing_written(resolve, backup_folder)

    def test_a_refused_save_of_the_new_project_stops_before_the_backup(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve()
        resolve.manager.save_ok = False

        code, _, err = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert err == f"dvr-project: SaveProject failed for the new project {FILM!r}\n"
        assert resolve.manager.events == [f"create {FILM}", "save"]
        assert backups(backup_folder) == []

    def test_a_save_the_project_list_does_not_show_is_a_failure(
        self, make_sources: MakeSources, backup_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        resolve = untitled_resolve()
        monkeypatch.setattr(resolve.manager, "SaveProject", lambda: True)

        code, _, err = run(["create", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert err == f"dvr-project: {FILM!r} was saved, but the project list does not show it\n"
        assert backups(backup_folder) == []

    def test_a_failed_backup_after_the_switch_says_both(
        self, make_sources: MakeSources, backup_folder: Path
    ) -> None:
        resolve = untitled_resolve((FILM,))
        resolve.manager.export_ok = False
        resolve.manager.export_writes = False

        code, out, err = run(["open", "--project", FILM], make_sources(resolve))

        assert code == 1
        assert out == f"switch: loaded {FILM!r}\n"
        assert re.match(r"dvr-project: the backup \S+ is not usable: ExportProject refused it", err)
        assert open_name(resolve) == FILM


class TestGuard:
    def test_the_command_passes_the_real_guard_without_a_verdict(
        self, make_engine: Callable[..., GuardEngine]
    ) -> None:
        engine = make_engine(read=read_text_file)
        call = ToolCall("Bash", command=f"{WRAPPER} create --project {FILM}", cwd="/work")

        assert engine.check(call) == Verdict()


class TestParser:
    @pytest.mark.parametrize(
        "argv",
        [["open"], ["create", "--project"], ["--project", FILM], ["delete", "--project", FILM]],
        ids=["no project", "no name", "no action", "unknown action"],
    )
    def test_an_incomplete_call_is_a_usage_error(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        assert stop.value.code == 2

    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["open", "--project", FILM], False),
            (["-v", "open", "--project", FILM], True),
            (["open", "--project", FILM, "-v"], True),
        ],
        ids=["quiet", "before", "after"],
    )
    def test_verbose_is_taken_before_or_after_the_action(
        self, argv: list[str], verbose: bool
    ) -> None:
        args = build_parser().parse_args(argv)

        assert (args.action, args.project, args.verbose) == ("open", FILM, verbose)


class TestMain:
    def test_it_runs_the_real_sources_and_returns_the_exit_status(
        self,
        make_sources: MakeSources,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        sources = make_sources(untitled_resolve((FILM,)))
        monkeypatch.setattr(BackupSources, "system", classmethod(lambda cls: sources))
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)

        code = main(["open", "--project", FILM])

        assert code == 0
        assert capsys.readouterr().out.startswith(f"switch: loaded {FILM!r}\n")
