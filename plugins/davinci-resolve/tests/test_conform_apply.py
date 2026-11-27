"""What `dvr-conform apply` settles before Resolve is touched: arguments, plan and files."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

import pytest
from conform_apply_docs import (
    FULL,
    PlanFiles,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
)
from conform_docs import RaisingHasher
from dvrkit.conform_apply import (
    ApplyRefused,
    ApplyRequest,
    ApplySources,
    ConformApplier,
    InputChecker,
    InputRefused,
    load_plan,
)
from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_model import PlanFormatError, PlanVersionError
from dvrkit.conform_report import PlanRef
from dvrkit.conform_run import PlanRefused
from dvrkit.dialogs import end_script
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from dvrkit.session import ResolveSession

BLOCKER = Finding("fail", "x_code", "/shots/0", "bad")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.fixture
def full(world: World) -> PlanFiles:
    return world.plan(FULL)


def request_for(plan_path: Path, work_dir: Path, run: str = "r1") -> ApplyRequest:
    return ApplyRequest(plan_path, "harbour", run, work_dir)


def deny_stat(monkeypatch: pytest.MonkeyPatch, target: Path, error: OSError) -> None:
    original = Path.stat

    def stat(self: Path, *args: object, **kwargs: object) -> object:
        if self == target:
            raise error
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "stat", stat)


class TestApplyRequest:
    def test_a_request_keeps_what_it_was_given(self, tmp_path: Path) -> None:
        request = request_for(tmp_path / "plan.json", tmp_path)
        assert (request.plan_path, request.project, request.run, request.work_dir) == (
            tmp_path / "plan.json",
            "harbour",
            "r1",
            tmp_path,
        )

    @pytest.mark.parametrize("name", ["plan_path", "work_dir"])
    def test_a_path_that_is_text_is_refused(self, tmp_path: Path, name: str) -> None:
        paths = {"plan_path": tmp_path, "work_dir": tmp_path, name: "plan.json"}
        with pytest.raises(ValueError, match=rf"{name} must be a Path, got 'plan\.json'"):
            ApplyRequest(paths["plan_path"], "harbour", "r1", paths["work_dir"])  # type: ignore[arg-type]

    @pytest.mark.parametrize("project", ["", "   "])
    def test_a_blank_project_is_refused(self, tmp_path: Path, project: str) -> None:
        with pytest.raises(ValueError, match=r"project must be a non-empty text"):
            ApplyRequest(tmp_path / "p.json", project, "r1", tmp_path)

    @pytest.mark.parametrize("run", ["", "Bad Run", "r" * 13, "r-1"])
    def test_a_run_name_the_bin_cannot_be_made_from_is_refused(
        self, tmp_path: Path, run: str
    ) -> None:
        with pytest.raises(ValueError, match=r"must be 1 to 12 lower-case letters or digits"):
            ApplyRequest(tmp_path / "p.json", "harbour", run, tmp_path)


class TestApplySources:
    @pytest.mark.parametrize("name", ["connect", "hasher", "clock", "on_stuck"])
    def test_a_part_that_cannot_be_called_is_refused(self, world: World, name: str) -> None:
        parts = {
            "connect": world.connect,
            "hasher": world.hasher,
            "clock": lambda: 1.0,
            "on_stuck": world.stuck.set,
            name: "not a function",
        }
        with pytest.raises(ValueError, match=rf"{name} must be callable, got 'not a function'"):
            ApplySources(watch_s=1.0, **parts)  # type: ignore[arg-type]

    @pytest.mark.parametrize("watch", [0, -1.0, "1", None, float("nan")])
    def test_a_poll_interval_that_is_no_positive_number_is_refused(
        self, world: World, watch: object
    ) -> None:
        sources = world.sources
        with pytest.raises(ValueError, match=r"watch_s must be a positive number"):
            ApplySources(
                sources.connect,
                sources.hasher,
                sources.clock,
                sources.on_stuck,
                watch,  # type: ignore[arg-type]
            )

    def test_the_system_sources_are_the_real_ones(self) -> None:
        sources = ApplySources.system()
        assert sources.connect == ResolveSession.connect
        assert (sources.hasher, sources.clock, sources.on_stuck) == (
            sha256_of_file,
            time.time,
            end_script,
        )
        assert sources.watch_s == 1.0

    def test_the_applier_wants_sources_and_a_request(self, world: World) -> None:
        with pytest.raises(ValueError, match=r"sources must be ApplySources, got 'x'"):
            ConformApplier("x")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"request must be an ApplyRequest, got 'x'"):
            ConformApplier(world.sources).apply("x")  # type: ignore[arg-type]


class TestLoadPlan:
    def test_the_plan_comes_back_with_the_hash_of_the_bytes_it_was_read_from(
        self, full: PlanFiles
    ) -> None:
        loaded = load_plan(full.path)
        digest = hashlib.sha256(full.path.read_bytes()).hexdigest()
        assert loaded.plan == full.plan
        assert loaded.ref == PlanRef(str(full.path), digest)

    def test_a_relative_path_is_made_absolute(
        self, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(full.path.parent)
        assert load_plan(Path(full.path.name)).ref.path == str(full.path)

    def test_a_path_that_is_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"path must be a Path, got 'plan.json'"):
            load_plan("plan.json")  # type: ignore[arg-type]

    def test_a_plan_that_is_not_there_is_named_as_the_plan(self, tmp_path: Path) -> None:
        with pytest.raises(PlanRefused, match=r"^the plan '.*plan\.json' does not exist"):
            load_plan(tmp_path / "plan.json")

    @pytest.mark.parametrize(
        ("text", "error"),
        [
            (None, PlanRefused),
            ("{not json", PlanRefused),
            ("{}", PlanFormatError),
            ('{"conform_plan_version": 3}', PlanVersionError),
        ],
        ids=["missing", "not-json", "not-a-plan", "other-version"],
    )
    def test_a_file_that_is_no_plan_this_version_reads_is_refused(
        self, tmp_path: Path, text: str | None, error: type[ResolveError]
    ) -> None:
        path = tmp_path / "plan.json"
        if text is not None:
            path.write_text(text)
        with pytest.raises(error):
            load_plan(path)


class TestPlanChecks:
    def test_a_plan_that_can_be_built_passes(self, full: PlanFiles) -> None:
        InputChecker.check_plan(full.plan)

    def test_a_warning_is_no_blocker(self, world: World) -> None:
        warning = Finding("warn", "w_code", "", "careful")
        InputChecker.check_plan(world.plan(PlanSpec(findings=(warning,))).plan)

    def test_a_blocker_stops_the_apply_and_is_named_with_its_place(self, world: World) -> None:
        plan = world.plan(PlanSpec(findings=(BLOCKER,))).plan
        with pytest.raises(InputRefused) as raised:
            InputChecker.check_plan(plan)
        assert str(raised.value) == (
            "the plan is blocked by 1 failure(s), so nothing was changed: x_code at /shots/0: bad"
        )

    def test_a_blocker_without_a_place_is_said_to_be_in_the_plan(self, world: World) -> None:
        plan = world.plan(PlanSpec(findings=(Finding("fail", "x_code", "", "bad"),))).plan
        with pytest.raises(InputRefused, match=r"x_code at <plan>: bad"):
            InputChecker.check_plan(plan)

    @pytest.mark.parametrize(
        ("count", "ending"),
        [(5, "m4"), (6, "m4; and 1 more"), (7, "m4; and 2 more")],
    )
    def test_only_the_first_five_blockers_are_listed_and_the_rest_counted(
        self, world: World, count: int, ending: str
    ) -> None:
        findings = tuple(Finding("fail", f"c{n}", "", f"m{n}") for n in range(count))
        plan = world.plan(PlanSpec(findings=findings)).plan
        with pytest.raises(InputRefused, match=rf"blocked by {count} failure\(s\)") as raised:
            InputChecker.check_plan(plan)
        assert str(raised.value).endswith(f"c4 at <plan>: {ending}")

    def test_a_blocked_plan_is_reported_as_blocked_even_when_it_is_also_empty(
        self, world: World
    ) -> None:
        spec = PlanSpec(shots=(ShotSpec("g", 24, missing=True),), findings=(BLOCKER,))
        with pytest.raises(InputRefused, match=r"is blocked by 1 failure"):
            InputChecker.check_plan(world.plan(spec).plan)

    def test_a_plan_that_places_no_picture_has_nothing_to_build(self, world: World) -> None:
        plan = world.plan(PlanSpec(shots=(ShotSpec("g", 24, missing=True),))).plan
        with pytest.raises(InputRefused, match=r"the plan places no picture, so there is nothing"):
            InputChecker.check_plan(plan)

    def test_a_plan_that_needs_more_audio_tracks_than_the_command_adds_is_refused(
        self, world: World
    ) -> None:
        spec = PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24, track=33),))
        with pytest.raises(InputRefused, match=r"the plan uses audio track 33, and this command"):
            InputChecker.check_plan(world.plan(spec).plan)

    def test_a_refusal_for_the_data_is_a_refusal_of_the_apply_and_a_resolve_error(self) -> None:
        assert issubclass(InputRefused, ApplyRefused)
        assert issubclass(ApplyRefused, ResolveError)


class TestTargets:
    def test_the_report_and_the_caption_file_are_named_for_the_plan_and_the_run(
        self, tmp_path: Path, full: PlanFiles
    ) -> None:
        targets = InputChecker.targets(request_for(full.path, tmp_path, "k7"), full.plan)
        assert targets.report == tmp_path / "plan.k7.conform_report.json"
        assert targets.srt == tmp_path / "plan.k7.srt"

    def test_a_relative_work_folder_is_taken_from_the_current_folder(
        self, tmp_path: Path, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        targets = InputChecker.targets(request_for(full.path, Path(".")), full.plan)
        assert targets.report.parent == Path.cwd()

    @pytest.mark.parametrize("name", ["missing", "plan.json"])
    def test_a_work_folder_that_is_not_a_folder_is_refused(
        self, tmp_path: Path, full: PlanFiles, name: str
    ) -> None:
        with pytest.raises(
            ApplyRefused, match=r"the work folder .* is not an existing folder"
        ) as e:
            InputChecker.targets(request_for(full.path, tmp_path / name), full.plan)
        assert type(e.value) is ApplyRefused

    def test_a_report_that_is_already_there_is_never_overwritten(
        self, tmp_path: Path, full: PlanFiles
    ) -> None:
        taken = tmp_path / "plan.r1.conform_report.json"
        taken.write_text("mine")
        with pytest.raises(
            ApplyRefused, match=r"^apply never overwrites, and '.*' already exists"
        ) as raised:
            InputChecker.targets(request_for(full.path, tmp_path), full.plan)
        assert type(raised.value) is ApplyRefused
        assert taken.read_text() == "mine"

    def test_the_message_says_what_to_do(self, tmp_path: Path, full: PlanFiles) -> None:
        (tmp_path / "plan.r1.conform_report.json").write_text("mine")
        with pytest.raises(ApplyRefused, match=r"move it, or use another --work-dir or run name$"):
            InputChecker.targets(request_for(full.path, tmp_path), full.plan)

    def test_a_dangling_link_is_a_path_that_is_taken(self, tmp_path: Path, full: PlanFiles) -> None:
        (tmp_path / "plan.r1.conform_report.json").symlink_to(tmp_path / "nowhere")
        with pytest.raises(ApplyRefused, match=r"already exists"):
            InputChecker.targets(request_for(full.path, tmp_path), full.plan)

    def test_a_caption_file_that_is_there_blocks_a_plan_with_captions_and_names_both(
        self, tmp_path: Path, full: PlanFiles
    ) -> None:
        (tmp_path / "plan.r1.conform_report.json").write_text("mine")
        (tmp_path / "plan.r1.srt").write_text("mine")
        with pytest.raises(ApplyRefused) as raised:
            InputChecker.targets(request_for(full.path, tmp_path), full.plan)
        assert re.search(
            r"conform_report\.json', '.*plan\.r1\.srt' already exists", str(raised.value)
        )

    def test_a_caption_file_is_no_obstacle_to_a_plan_without_captions(
        self, tmp_path: Path, world: World
    ) -> None:
        plain = world.plan()
        (tmp_path / "plan.r1.srt").write_text("mine")
        targets = InputChecker.targets(request_for(plain.path, tmp_path), plain.plan)
        assert targets.srt == tmp_path / "plan.r1.srt"

    def test_another_run_name_finds_the_folder_free(self, tmp_path: Path, full: PlanFiles) -> None:
        (tmp_path / "plan.r1.conform_report.json").write_text("mine")
        targets = InputChecker.targets(request_for(full.path, tmp_path, "r2"), full.plan)
        assert targets.report.name == "plan.r2.conform_report.json"


class TestMediaChecks:
    def test_files_as_planned_pass_and_each_is_hashed_once(
        self, world: World, full: PlanFiles
    ) -> None:
        InputChecker(world.hasher).check_media(full.plan)
        assert sorted(world.hasher.asked) == sorted(full.files.values())

    def test_a_file_two_shots_share_is_hashed_once(self, world: World) -> None:
        shots = (ShotSpec("a", 24), ShotSpec("b", 24, source_in=24, file="a.mov"))
        InputChecker(world.hasher).check_media(world.plan(PlanSpec(shots=shots)).plan)
        assert len(world.hasher.asked) == 1

    def test_a_file_that_is_gone_is_named(self, world: World, full: PlanFiles) -> None:
        full.files["shot:a"].unlink()
        with pytest.raises(InputRefused) as raised:
            InputChecker(world.hasher).check_media(full.plan)
        assert str(raised.value) == (
            f"1 file(s) of the plan are not as they were planned, so nothing was changed: "
            f"shot:a: '{full.files['shot:a']}' is gone; plan again"
        )

    def test_a_folder_in_the_place_of_a_file_is_no_file(
        self, world: World, full: PlanFiles
    ) -> None:
        full.files["stem:v"].unlink()
        full.files["stem:v"].mkdir()
        with pytest.raises(InputRefused, match=r"stem:v: '.*v\.wav' is not a file"):
            InputChecker(world.hasher).check_media(full.plan)

    @pytest.mark.parametrize("content", [b"longer than it was", b"x"], ids=["larger", "smaller"])
    def test_a_file_of_another_size_is_found_before_it_is_read(
        self, world: World, full: PlanFiles, content: bytes
    ) -> None:
        full.files["shot:a"].write_bytes(content)
        size = full.plan.media[0].bytes
        with pytest.raises(InputRefused, match=rf"has {len(content)} bytes, the plan says {size}"):
            InputChecker(world.hasher).check_media(full.plan)
        assert full.files["shot:a"] not in world.hasher.asked

    def test_a_file_of_the_same_size_with_other_content_is_found_by_its_hash(
        self, world: World, full: PlanFiles
    ) -> None:
        full.files["shot:a"].write_bytes(b"picture x.mov")
        with pytest.raises(InputRefused, match=r"shot:a: .* has other content than when planned"):
            InputChecker(world.hasher).check_media(full.plan)

    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (PermissionError(13, "Permission denied"), "Permission denied"),
            (OSError("input/output trouble"), "input/output trouble"),
        ],
    )
    def test_a_file_that_cannot_be_hashed_is_named_with_the_reason(
        self, full: PlanFiles, error: OSError, reason: str
    ) -> None:
        with pytest.raises(InputRefused, match=rf"shot:a: .* cannot be read \({reason}\)"):
            InputChecker(RaisingHasher(error)).check_media(full.plan)

    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (PermissionError(13, "Permission denied"), "Permission denied"),
            (OSError(5, "Input/output error"), "Input/output error"),
        ],
    )
    def test_a_file_that_cannot_be_examined_is_named_with_the_reason(
        self,
        world: World,
        full: PlanFiles,
        monkeypatch: pytest.MonkeyPatch,
        error: OSError,
        reason: str,
    ) -> None:
        deny_stat(monkeypatch, full.files["shot:b"], error)
        with pytest.raises(InputRefused, match=rf"shot:b: .* cannot be read \({reason}\)"):
            InputChecker(world.hasher).check_media(full.plan)

    def test_every_problem_is_listed_not_only_the_first(
        self, world: World, full: PlanFiles
    ) -> None:
        full.files["shot:a"].unlink()
        full.files["stem:m"].unlink()
        with pytest.raises(InputRefused) as raised:
            InputChecker(world.hasher).check_media(full.plan)
        assert str(raised.value).startswith("2 file(s) of the plan are not as they were planned")
        assert re.search(r"shot:a: .* is gone; stem:m: .* is gone; plan again$", str(raised.value))

    def test_more_than_five_problems_are_counted_and_cut_short(self, world: World) -> None:
        shots = tuple(ShotSpec(f"s{n}", 2) for n in range(7))
        files = world.plan(PlanSpec(shots=shots))
        for path in files.files.values():
            path.unlink()
        with pytest.raises(InputRefused) as raised:
            InputChecker(world.hasher).check_media(files.plan)
        assert str(raised.value).startswith("7 file(s) of the plan are not as they were planned")
        assert str(raised.value).endswith("s4.mov' is gone; and 2 more; plan again")
