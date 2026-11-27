"""The dvr-conform command line: its options, its pages, its exit codes and its entry point."""

from __future__ import annotations

import io
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NoReturn

import pytest
from conform_apply_docs import (
    FULL,
    PROJECT_NAME,
    ExampleFolder,
    PlanSpec,
    World,
    cut_one_frame,
    fail_instead,
)
from conform_docs import ScriptedProber
from conftest import ScriptedProbe
from dvrkit import conform_apply, conform_cli
from dvrkit.conform_apply import ApplySources
from dvrkit.conform_cli import (
    ConformSources,
    build_parser,
    execute,
    main,
)
from dvrkit.conform_files import Prober, sha256_of_file
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanOptions
from dvrkit.conform_values import Caption
from dvrkit.dialogs import STUCK_EXIT_CODE
from dvrkit.manifest_checks import Finding
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import ProbeRules
from dvrkit.session import ResolveSession
from manifest_docs import manifest, shot
from media_files import ClipSpec, make_clip, requires_ffmpeg
from resolve_fakes import FakeTimeline

SOURCE_FOLDER = Path(conform_cli.__file__).resolve().parents[1]
PLAN_MADE = "dvr-conform: plan written to "
BUILT_PAGE = (
    "dvr-conform apply: built\n"
    "timeline 'dvr r1 conform': 1920x1080 at 24 fps, starting at frame 86400\n"
    "placed: 2 pictures, 1 gaps, 2 stems, 2 captions, 2 markers (0 refused)\n"
)


@dataclass(frozen=True)
class Outcome:
    code: int
    out: str
    err: str


@dataclass
class PlannerSpy:
    """Stands in for the planner; notes what it was made of and what it was asked."""

    canned: ConformPlan
    made: list[tuple[object, ...]] = field(default_factory=list)
    asked: list[tuple[Path, PlanOptions]] = field(default_factory=list)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        spy = self

        class Planner:
            def __init__(self, *parts: object) -> None:
                spy.made.append(parts)

            def plan(self, manifest: Path, options: PlanOptions) -> ConformPlan:
                spy.asked.append((manifest, options))
                return spy.canned

        monkeypatch.setattr(conform_cli, "ConformPlanner", Planner)


@pytest.fixture(autouse=True)
def no_real_resolve(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that reaches for the live application fails instead of touching it."""

    def reach(cls: type, /, *args: object, **kwargs: object) -> NoReturn:
        raise AssertionError("a test reached for the real Resolve")

    def end() -> NoReturn:
        raise AssertionError("a test reached the real handler for a stuck dialog")

    monkeypatch.setattr(ResolveSession, "connect", classmethod(reach))
    monkeypatch.setattr(conform_apply, "end_script", end)


@pytest.fixture
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    calls: list[bool] = []
    monkeypatch.setattr(conform_cli, "configure_logging", calls.append)
    return calls


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def sources_of(world: World, prober: Prober | None = None) -> ConformSources:
    return ConformSources(prober or ScriptedProber(), ProbeRules(), world.sources)


def run(sources: ConformSources, *argv: str) -> Outcome:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), sources, out, err)
    return Outcome(code, out.getvalue(), err.getvalue())


def apply_args(
    plan: Path, *extra: str, project: str = PROJECT_NAME, run_name: str = "r1"
) -> list[str]:
    return ["apply", "--plan", str(plan), "--project", project, "--run", run_name, *extra]


def occupy(target: Path, kind: str) -> None:
    """Puts a file, or a link that leads nowhere, where a plan is to be written."""
    if kind == "file":
        target.write_text("mine")
    else:
        target.symlink_to(target.parent / "nowhere")


def report_file(world: World) -> Path:
    return world.folder / "plan.r1.conform_report.json"


def said(text: str) -> str:
    return f"dvr-conform: {text}\n"


class TestParser:
    def test_a_command_is_required(self) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args([])
        assert stop.value.code == 2

    @pytest.mark.parametrize(
        "argv",
        [
            ["plan"],
            ["plan", "--out", "p.json"],
            ["show"],
            ["apply", "--plan", "p.json"],
            ["apply", "--plan", "p.json", "--project", "x"],
            ["apply", "--plan", "p.json", "--run", "r1"],
            ["apply", "--project", "x", "--run", "r1"],
            ["plan", "--manifest", "m.json", "--out", "p.json", "--stale", "maybe"],
        ],
    )
    def test_a_missing_or_wrong_option_is_a_usage_error(self, argv: list[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)
        assert stop.value.code == 2

    def test_plan_may_leave_the_out_to_the_film_folder_of_the_manifest(self) -> None:
        args = build_parser().parse_args(["plan", "--manifest", "m.json"])
        assert args.out is None

    def test_plan_has_defaults_that_ask_for_nothing_unusual(self) -> None:
        args = build_parser().parse_args(["plan", "--manifest", "m.json", "--out", "p.json"])
        assert (args.manifest, args.out, args.prepared) == (Path("m.json"), Path("p.json"), None)
        assert (args.stale, args.shot_markers, args.json, args.verbose) == (
            "gap",
            False,
            False,
            False,
        )

    def test_apply_takes_its_work_folder_as_a_path_and_defaults_to_none(self) -> None:
        argv = ["apply", "--plan", "p.json", "--project", "x", "--run", "r1"]
        assert build_parser().parse_args(argv).work_dir is None
        assert build_parser().parse_args([*argv, "--work-dir", "out"]).work_dir == Path("out")

    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["show", "--plan", "p"], False),
            (["-v", "show", "--plan", "p"], True),
            (["show", "--plan", "p", "-v"], True),
            (["-v", "show", "--plan", "p", "--verbose"], True),
        ],
    )
    def test_verbose_may_stand_on_either_side_of_the_command(
        self, argv: list[str], verbose: bool
    ) -> None:
        assert build_parser().parse_args(argv).verbose is verbose

    def test_the_help_names_the_exit_codes_and_that_no_backup_is_taken(self) -> None:
        text = " ".join(build_parser().format_help().split())
        assert f"{STUCK_EXIT_CODE} a dialog stayed open in Resolve" in text
        assert "130 interrupted" in text
        assert "apply takes no backup: run dvr-backup first" in text


class TestConformSources:
    @pytest.mark.parametrize(
        ("field", "message"),
        [
            ("rules", "rules must be ProbeRules, got 'x'"),
            ("apply", "apply must be ApplySources, got 'x'"),
        ],
    )
    def test_a_part_of_the_wrong_kind_is_refused(
        self, world: World, field: str, message: str
    ) -> None:
        parts = {"prober": ScriptedProber(), "rules": ProbeRules(), "apply": world.sources}
        with pytest.raises(ValueError, match=message):
            ConformSources(**{**parts, field: "x"})  # type: ignore[arg-type]

    def test_the_system_sources_are_the_real_programs(self) -> None:
        sources = ConformSources.system()
        assert isinstance(sources.prober, MediaProber)
        assert isinstance(sources.rules, ProbeRules)
        assert sources.apply == ApplySources.system()


class TestShow:
    def test_the_plan_is_shown_as_a_person_reads_it(self, world: World) -> None:
        files = world.plan(FULL)
        shown = run(sources_of(world), "show", "--plan", str(files.path))
        assert shown == Outcome(0, files.plan.describe(), "")

    def test_json_gives_the_plan_file_back_as_it_is(self, world: World) -> None:
        files = world.plan(FULL)
        shown = run(sources_of(world), "show", "--plan", str(files.path), "--json")
        assert shown == Outcome(0, files.path.read_text(), "")

    def test_a_blocked_plan_is_shown_and_ends_with_status_one(self, world: World) -> None:
        blocker = Finding("fail", "x_code", "", "bad")
        files = world.plan(PlanSpec(findings=(blocker,)))
        shown = run(sources_of(world), "show", "--plan", str(files.path))
        assert shown.code == 1
        assert shown.out == files.plan.describe()

    def test_a_plan_that_is_not_there_ends_with_status_two_and_the_reason(
        self, world: World
    ) -> None:
        gone = world.folder / "gone.json"
        shown = run(sources_of(world), "show", "--plan", str(gone))
        assert shown == Outcome(2, "", said(f"the plan '{gone}' does not exist"))

    def test_a_plan_of_another_version_ends_with_status_two(self, world: World) -> None:
        path = world.folder / "plan.json"
        path.write_text('{"conform_plan_version": 3}')
        shown = run(sources_of(world), "show", "--plan", str(path))
        assert shown == Outcome(
            2, "", said("the plan is version 3, this dvrkit reads versions 1 and 2")
        )


@pytest.fixture
def example(tmp_path: Path) -> ExampleFolder:
    return ExampleFolder(tmp_path)


@pytest.fixture
def planner_spy(world: World, monkeypatch: pytest.MonkeyPatch) -> PlannerSpy:
    spy = PlannerSpy(world.plan().plan)
    spy.install(monkeypatch)
    return spy


class TestPlan:
    def test_the_plan_is_written_announced_and_shown(
        self, world: World, example: ExampleFolder
    ) -> None:
        out = world.folder / "made plan.json"
        done = run(
            sources_of(world, example.prober),
            "plan",
            "--manifest",
            str(example.manifest),
            "--out",
            str(out),
        )
        assert done.code == 0
        assert done.err == said(f"plan written to {shlex.quote(str(out))}")
        assert done.out == ConformPlan.from_json(out.read_text()).describe()

    def test_json_prints_what_was_written(self, world: World, example: ExampleFolder) -> None:
        out = world.folder / "made.json"
        args = ["plan", "--manifest", str(example.manifest), "--out", str(out), "--json"]
        done = run(sources_of(world, example.prober), *args)
        assert (done.code, done.out) == (0, out.read_text())

    def test_a_blocked_plan_is_still_written_and_ends_with_status_one(
        self, world: World, tmp_path: Path
    ) -> None:
        blocked = ExampleFolder(tmp_path, "partial-with-gaps")
        out = world.folder / "made.json"
        args = ["plan", "--manifest", str(blocked.manifest), "--out", str(out)]
        done = run(sources_of(world, blocked.prober), *args)
        assert done.code == 1
        assert ConformPlan.from_json(out.read_text()).blocked
        assert done.err.startswith(PLAN_MADE)

    @pytest.mark.parametrize("kind", ["file", "dangling"])
    def test_an_out_that_exists_is_refused_before_anything_is_probed(
        self, world: World, example: ExampleFolder, kind: str
    ) -> None:
        out = world.folder / "made.json"
        occupy(out, kind)
        args = ["plan", "--manifest", str(example.manifest), "--out", str(out)]
        done = run(sources_of(world, example.prober), *args)
        assert done.code == 2
        assert done.err == said(
            f"'{out}' already exists and plan never overwrites: choose a new --out"
        )
        assert example.prober.asked == []

    def test_an_existing_out_keeps_its_content(self, world: World, example: ExampleFolder) -> None:
        out = world.folder / "made.json"
        out.write_text("mine")
        run(
            sources_of(world, example.prober),
            "plan",
            "--manifest",
            str(example.manifest),
            "--out",
            str(out),
        )
        assert out.read_text() == "mine"

    def test_an_out_in_a_folder_that_is_not_there_ends_with_status_two(
        self, world: World, example: ExampleFolder
    ) -> None:
        out = world.folder / "missing" / "made.json"
        args = ["plan", "--manifest", str(example.manifest), "--out", str(out)]
        done = run(sources_of(world, example.prober), *args)
        assert done.code == 2
        assert "No such file or directory" in done.err

    def test_a_manifest_that_is_not_there_ends_with_status_two_and_writes_no_plan(
        self, world: World
    ) -> None:
        out = world.folder / "made.json"
        args = ["plan", "--manifest", str(world.folder / "gone.json"), "--out", str(out)]
        done = run(sources_of(world), *args)
        assert done.code == 2
        assert not out.exists()

    @pytest.mark.parametrize(
        ("extra", "options"),
        [
            ([], PlanOptions(None, "gap", False)),
            (["--stale", "use"], PlanOptions(None, "use", False)),
            (["--shot-markers"], PlanOptions(None, "gap", True)),
            (["--prepared", "report.json"], PlanOptions(Path("report.json"), "gap", False)),
        ],
    )
    def test_the_options_reach_the_planner(
        self, world: World, planner_spy: PlannerSpy, extra: list[str], options: PlanOptions
    ) -> None:
        out = world.folder / "made.json"
        run(sources_of(world), "plan", "--manifest", "m.json", "--out", str(out), *extra)
        assert planner_spy.asked == [(Path("m.json"), options)]

    def test_the_planner_is_made_of_the_parts_the_sources_hold(
        self, world: World, planner_spy: PlannerSpy
    ) -> None:
        sources = sources_of(world)
        run(sources, "plan", "--manifest", "m.json", "--out", str(world.folder / "made.json"))
        apply = sources.apply
        assert planner_spy.made == [(sources.prober, apply.hasher, apply.clock, sources.rules)]

    def test_planning_does_not_touch_resolve(self, world: World, example: ExampleFolder) -> None:
        out = world.folder / "made.json"
        run(
            sources_of(world, example.prober),
            "plan",
            "--manifest",
            str(example.manifest),
            "--out",
            str(out),
        )
        assert (world.connections, world.log.calls) == ([], [])


class TestPlanInTheFilmFolder:
    """`--out` left out: the plan goes to a new name in the resolve/ folder of the film."""

    @pytest.fixture
    def film(self, tmp_path: Path) -> Path:
        folder = tmp_path / "MyFilm"
        (folder / "drama").mkdir(parents=True)
        return folder

    @pytest.fixture
    def drama(self, film: Path) -> ExampleFolder:
        """The example manifest in the drama/ folder of the film, which it names with `..`."""
        return self.naming(ExampleFolder(film / "drama"), "..")

    @staticmethod
    def naming(example: ExampleFolder, named: object) -> ExampleFolder:
        """Rewrites the manifest to name `named` as the film folder, or none when it is None."""
        document = {key: value for key, value in example.document.items() if key != "film_folder"}
        if named is not None:
            document["film_folder"] = named
        example.manifest.write_text(json.dumps(document), encoding="utf-8")
        return example

    def plan(self, world: World, example: ExampleFolder) -> Outcome:
        return run(sources_of(world, example.prober), "plan", "--manifest", str(example.manifest))

    def test_the_plan_is_written_into_a_resolve_folder_made_for_it(
        self, world: World, film: Path, drama: ExampleFolder
    ) -> None:
        target = film.resolve() / "resolve" / "conform_plan.json"
        done = self.plan(world, drama)
        assert done.code == 0
        assert done.err == said(f"plan written to {shlex.quote(str(target))}")
        assert done.out == ConformPlan.from_json(target.read_text()).describe()

    def test_a_plan_that_is_there_is_kept_and_the_next_version_is_written(
        self, world: World, film: Path, drama: ExampleFolder
    ) -> None:
        (film / "resolve").mkdir()
        (film / "resolve" / "conform_plan.json").write_text("mine")
        done = self.plan(world, drama)
        assert done.code == 0
        assert (film / "resolve" / "conform_plan.json").read_text() == "mine"
        assert (film / "resolve" / "conform_plan_v2.json").is_file()

    def test_an_out_that_is_given_wins_and_no_resolve_folder_is_made(
        self, world: World, film: Path, drama: ExampleFolder
    ) -> None:
        out = world.folder / "made.json"
        args = ["plan", "--manifest", str(drama.manifest), "--out", str(out)]
        done = run(sources_of(world, drama.prober), *args)
        assert done.code == 0
        assert out.is_file()
        assert not (film / "resolve").exists()

    def test_a_manifest_that_names_no_film_folder_needs_an_out(
        self, world: World, film: Path, drama: ExampleFolder
    ) -> None:
        done = self.plan(world, self.naming(drama, None))
        assert done.code == 2
        assert "names no film_folder" in done.err
        assert drama.prober.asked == []
        assert not (film / "resolve").exists()

    def test_a_film_folder_that_is_not_there_is_refused_before_anything_is_probed(
        self, world: World, drama: ExampleFolder
    ) -> None:
        done = self.plan(world, self.naming(drama, "Gone"))
        assert done.code == 2
        assert "does not exist or is not a folder" in done.err
        assert drama.prober.asked == []

    def test_a_resolve_folder_that_cannot_be_made_ends_with_status_two(
        self, world: World, film: Path, drama: ExampleFolder
    ) -> None:
        (film / "resolve").write_text("in the way")
        done = self.plan(world, drama)
        assert done.code == 2
        assert "cannot be made for the plan (File exists): choose a --out" in done.err
        assert drama.prober.asked == []


class TestApply:
    def test_a_built_plan_ends_with_status_zero_and_a_page_and_names_the_report(
        self, world: World
    ) -> None:
        files = world.plan(FULL)
        done = run(sources_of(world), *apply_args(files.path))
        assert done.code == 0
        assert done.out == BUILT_PAGE
        assert done.err == said(f"report written to {shlex.quote(str(report_file(world)))}")

    def test_json_gives_the_report_with_the_file_it_was_written_to(self, world: World) -> None:
        files = world.plan(FULL)
        done = run(sources_of(world), *apply_args(files.path, "--json"))
        payload = json.loads(done.out)
        extras = {"report_file": str(report_file(world)), "report_error": None}
        assert payload == {**json.loads(report_file(world).read_text()), **extras}
        assert list(payload)[-2:] == ["report_file", "report_error"]

    def test_a_failed_build_ends_with_status_one_and_still_shows_and_writes_its_report(
        self, world: World
    ) -> None:
        files = world.plan(FULL)
        world.on_items(cut_one_frame, "video", 1)
        done = run(sources_of(world), *apply_args(files.path))
        assert done.code == 1
        assert done.out.startswith("dvr-conform apply: failed\n")
        assert "fail picture_length /segments/0: shot a lasts 23 frames" in done.out
        assert report_file(world).is_file()

    def test_a_report_that_cannot_be_written_is_told_on_both_streams(self, world: World) -> None:
        files = world.plan(FULL)
        world.on_items(lambda item: report_file(world).write_text("else"), "video", 1)
        done = run(sources_of(world), *apply_args(files.path, "--json"))
        payload = json.loads(done.out)
        reason = f"the report could not be written to '{report_file(world)}': File exists"
        assert done.code == 1
        assert (payload["status"], payload["report_file"], payload["report_error"]) == (
            "built",
            None,
            reason,
        )
        assert done.err == said(reason)

    def test_files_the_plan_lists_having_changed_ends_with_status_one_and_names_them(
        self, world: World
    ) -> None:
        files = world.plan(FULL)
        files.files["shot:a"].write_bytes(b"picture x.mov")
        done = run(sources_of(world), *apply_args(files.path))
        assert done.code == 1
        assert done.out == ""
        assert done.err.startswith("dvr-conform: 1 file(s) of the plan are not as they were")
        assert "shot:a: " in done.err
        assert "has other content than when planned" in done.err
        assert world.connections == []

    def test_a_report_path_with_a_space_is_quoted_so_that_it_can_be_pasted_into_a_shell(
        self, world: World
    ) -> None:
        files = world.plan(PlanSpec(name="my plan.json"))
        done = run(sources_of(world), *apply_args(files.path))
        report = world.folder / "my plan.r1.conform_report.json"
        assert done.err == said(f"report written to {shlex.quote(str(report))}")

    def test_another_open_project_ends_with_status_two_and_nothing_changed(
        self, world: World
    ) -> None:
        files = world.plan(FULL)
        args = ["apply", "--plan", str(files.path), "--project", "other", "--run", "r1"]
        done = run(sources_of(world), *args)
        assert done == Outcome(
            2, "", said("the open project is 'harbour', not 'other'; nothing was changed")
        )

    @pytest.mark.parametrize(
        ("project", "run_name", "message"),
        [
            (PROJECT_NAME, "Bad Run", "run name 'Bad Run' must be 1 to 12 lower-case letters"),
            (" ", "r1", "project must be a non-empty text, got ' '"),
        ],
    )
    def test_a_name_that_cannot_be_used_ends_with_status_two(
        self, world: World, project: str, run_name: str, message: str
    ) -> None:
        files = world.plan(FULL)
        done = run(sources_of(world), *apply_args(files.path, project=project, run_name=run_name))
        assert done.code == 2
        assert message in done.err
        assert world.connections == []

    def test_the_report_goes_beside_the_plan_unless_a_work_folder_is_given(
        self, world: World
    ) -> None:
        files = world.plan(FULL)
        out = world.folder / "out"
        out.mkdir()
        run(sources_of(world), *apply_args(files.path, "--work-dir", str(out)))
        assert sorted(os.listdir(out)) == ["plan.r1.conform_report.json", "plan.r1.srt"]
        assert not report_file(world).exists()

    def test_a_work_folder_that_is_not_there_ends_with_status_two(self, world: World) -> None:
        files = world.plan(FULL)
        missing = world.folder / "missing"
        done = run(sources_of(world), *apply_args(files.path, "--work-dir", str(missing)))
        assert done.code == 2
        assert "is not an existing folder" in done.err

    def test_an_interrupt_ends_with_status_130_and_says_what_may_be_left_in_resolve(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = world.plan(FULL)
        fail_instead(monkeypatch, FakeTimeline, "AddMarker", KeyboardInterrupt())
        done = run(sources_of(world), *apply_args(files.path))
        assert done.code == 130
        assert done.out == ""
        assert done.err == said(
            "interrupted: if Resolve was already changed, the bin 'dvr r1' and its timeline "
            "are still there; no report was written"
        )

    def test_a_stuck_dialog_is_told_before_the_script_ends_and_the_handler_still_runs(
        self, tmp_path: Path
    ) -> None:
        watched = World(tmp_path, probe=ScriptedProbe(default=True))
        files = watched.plan(FULL)
        watched.on_items(lambda item: watched.stuck.wait(5), "video", 1)
        done = run(sources_of(watched), *apply_args(files.path))
        assert watched.stuck.is_set()
        assert done.err.startswith(
            said(
                "a dialog stays open in Resolve, so this script ends here. Run 'r1' may have left "
                "a half-built timeline in the bin 'dvr r1': dismiss the dialog, look there, and "
                "use a new run name. No report was written."
            )
        )


class Notes(io.StringIO):
    """A stream that notes its writes and flushes in the list it is given."""

    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self._events = events

    def write(self, text: str) -> int:
        self._events.append("write")
        return super().write(text)

    def flush(self) -> None:
        self._events.append("flush")
        super().flush()


class TestStuckDialog:
    def test_the_notice_leaves_the_buffer_before_the_handler_ends_the_script(
        self, tmp_path: Path
    ) -> None:
        events: list[str] = []
        watched = World(tmp_path, probe=ScriptedProbe(default=True))
        files = watched.plan(FULL)

        def handler() -> None:
            events.append("handler")
            watched.stuck.set()

        sources = replace(watched.sources, on_stuck=handler)
        watched.on_items(lambda item: watched.stuck.wait(5), "video", 1)
        args = build_parser().parse_args(apply_args(files.path))
        execute(
            args,
            ConformSources(ScriptedProber(), ProbeRules(), sources),
            io.StringIO(),
            Notes(events),
        )
        assert events[:3] == ["write", "flush", "handler"]


class TestMain:
    def test_it_runs_one_command_and_returns_its_status(
        self,
        world: World,
        recorded_logging: list[bool],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        files = world.plan(FULL)
        code = main(["show", "--plan", str(files.path)])
        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, files.plan.describe(), "")

    @pytest.mark.parametrize(("flag", "verbose"), [([], False), (["-v"], True)])
    def test_logging_is_chatty_only_when_asked_to(
        self, world: World, recorded_logging: list[bool], flag: list[str], verbose: bool
    ) -> None:
        main([*flag, "show", "--plan", str(world.plan(FULL).path)])
        assert recorded_logging == [verbose]

    def test_the_arguments_default_to_the_command_line(
        self,
        world: World,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        files = world.plan(FULL)
        monkeypatch.setattr(sys, "argv", ["dvr-conform", "show", "--plan", str(files.path)])
        assert main() == 0
        assert capsys.readouterr().out == files.plan.describe()

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, recorded_logging: list[bool]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["show"])
        assert (stop.value.code, recorded_logging) == (2, [])

    def test_a_stream_that_cannot_encode_a_character_gets_it_escaped_not_a_crash(
        self,
        world: World,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        spec = PlanSpec(captions=(Caption("c1", 2, 20, "Café"),))
        files = world.plan(spec)
        raw = io.BytesIO()
        monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="ascii"))
        assert main(["show", "--plan", str(files.path)]) == 0
        sys.stdout.flush()
        assert b"Caf\\xe9" in raw.getvalue()

    def test_a_message_the_error_stream_cannot_encode_gets_it_escaped_not_a_crash(
        self, world: World, recorded_logging: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        raw = io.BytesIO()
        monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(raw, encoding="ascii"))
        assert main(["show", "--plan", str(world.folder / "caf\u00e9.json")]) == 2
        sys.stderr.flush()
        assert b"caf\\xe9.json" in raw.getvalue()

    def test_a_stream_that_is_no_text_wrapper_gets_the_text_as_it_is(
        self, world: World, recorded_logging: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = world.plan(FULL)
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stdout", stream)
        assert main(["show", "--plan", str(files.path)]) == 0
        assert stream.getvalue() == files.plan.describe()


def run_program(
    *args: str, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    child_env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER), **(env or {})}
    return subprocess.run(
        [sys.executable, "-B", "-m", "dvrkit.conform_cli", *args],
        capture_output=True,
        text=True,
        env=child_env,
        timeout=60,
        check=False,
    )


class TestAsProgram:
    def test_the_module_shows_a_plan_the_way_the_shell_runs_it(self, world: World) -> None:
        files = world.plan(FULL)
        done = run_program("show", "--plan", str(files.path))
        assert (done.returncode, done.stdout, done.stderr) == (0, files.plan.describe(), "")

    def test_a_plan_that_is_not_there_ends_with_status_two_and_the_reason(
        self, world: World
    ) -> None:
        gone = world.folder / "gone.json"
        done = run_program("show", "--plan", str(gone))
        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr == said(f"the plan '{gone}' does not exist")

    def test_a_usage_mistake_ends_with_status_two_and_the_usage(self) -> None:
        done = run_program("apply")
        assert done.returncode == 2
        assert "usage: dvr-conform" in done.stderr


@requires_ffmpeg
class TestRealFiles:
    def test_a_real_clip_is_planned_through_the_system_sources(
        self, tmp_path: Path, recorded_logging: list[bool], capsys: pytest.CaptureFixture[str]
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=25))
        entry = shot("a", 1, status="ok", file=clip.name, sha256=sha256_of_file(clip), planned_s=1)
        document = manifest([entry], width=512, height=288)
        (tmp_path / "manifest.json").write_text(json.dumps(document), encoding="utf-8")
        out = tmp_path / "plan.json"
        code = main(["plan", "--manifest", str(tmp_path / "manifest.json"), "--out", str(out)])
        plan = ConformPlan.from_json(out.read_text())
        assert (code, plan.totals.placed, plan.blocked) == (0, 1, False)
        assert capsys.readouterr().out == plan.describe()
