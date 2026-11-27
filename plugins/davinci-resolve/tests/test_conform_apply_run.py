"""`dvr-conform apply` run against a fake Resolve: the report, the refusals and the failures."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from conform_apply_docs import (
    FPS,
    FULL,
    PROJECT_NAME,
    ExampleFolder,
    PlanFiles,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
    answer_instead,
    change_answer,
    cut_one_frame,
    fail_instead,
    far_zone,  # noqa: F401
)
from conftest import ScriptedProbe
from dvrkit.conform_apply import (
    ApplyRefused,
    ApplyRequest,
    ApplyResult,
    ConformApplier,
    InputRefused,
)
from dvrkit.conform_model import PlanVersionError
from dvrkit.conform_report import Counts, PlanRef, TimelineRef
from dvrkit.conform_run import PlanRefused
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from resolve_fakes import FakeItem, FakeManager, FakePool, FakeTimeline
from resolve_fakes.timeline import VideoFile

ORIGIN = 3600 * FPS
PARKED = "dvr r1 conform (failed 080000)"
BLOCKER = Finding("fail", "x_code", "", "bad")
ALLOWED = frozenset(
    [
        "GetProjectManager",
        "GetCurrentProject",
        "GetName",
        "GetMediaPool",
        "GetRootFolder",
        "GetSubFolderList",
        "AddSubFolder",
        "GetCurrentFolder",
        "SetCurrentFolder",
        "OpenPage",
        "GetCurrentPage",
        "GetTimelineCount",
        "GetTimelineByIndex",
        "CreateEmptyTimeline",
        "SetCurrentTimeline",
        "GetCurrentTimeline",
        "SetName",
        "ImportMedia",
        "GetClipProperty",
        "GetMediaPoolItem",
        "SetSetting",
        "GetSetting",
        "GetStartFrame",
        "GetEndFrame",
        "GetTrackCount",
        "AddTrack",
        "GetTrackSubType",
        "AppendToTimeline",
        "AddMarker",
        "SetProperties",
        "GetProperties",
        "GetItemListInTrack",
        "GetStart",
        "GetDuration",
        "GetClipEnabled",
        "GetSourceStartFrame",
        "GetType",
        "GetMarkers",
        "GetUniqueId",
        "SaveProject",
    ]
)
EVERY_ITEM = ["A1@0:a", "A1@36:b", "A2@5:v", "A3@0:m", "V1@0:a", "V1@36:b"]
Damage = Callable[[World, pytest.MonkeyPatch], None]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.fixture
def full(world: World) -> PlanFiles:
    return world.plan(FULL)


@dataclass(frozen=True)
class Run:
    world: World
    files: PlanFiles
    result: ApplyResult


@pytest.fixture
def built(world: World, full: PlanFiles) -> Run:
    return Run(world, full, world.apply(full))


def report_file(world: World) -> Path:
    return world.folder / "plan.r1.conform_report.json"


def findings_of(result: ApplyResult, level: str = "fail") -> list[tuple[str, str, str]]:
    return [(f.code, f.path, f.message) for f in result.report.findings if f.level == level]


def labels_of(result: ApplyResult) -> list[str]:
    return [item.key.label for item in result.report.items]


class TestBuiltRun:
    def test_a_plan_without_trouble_is_built_and_succeeds(self, built: Run) -> None:
        assert built.result.report.status == "built"
        assert built.result.report.findings == ()
        assert built.result.succeeded

    def test_the_report_says_which_bin_and_timeline_it_made_and_where_that_starts(
        self, built: Run
    ) -> None:
        report = built.result.report
        assert (report.project, report.run, report.bin) == (PROJECT_NAME, "r1", "dvr r1")
        assert report.timeline == TimelineRef("dvr r1 conform", None, ORIGIN, FPS, 1920, 1080)

    def test_the_report_counts_what_was_placed(self, built: Run) -> None:
        assert built.result.report.counts == Counts(2, 1, 0, 0, 2, 2, 2, 0)

    def test_the_report_keys_each_clip_by_its_place_and_keeps_its_resolve_id_as_a_hint(
        self, built: Run
    ) -> None:
        timeline = built.world.project.timelines[0]
        origin = timeline.GetStartFrame()
        ids = {
            (clip.kind, clip.track, clip.start - origin): clip.unique_id for clip in timeline.items
        }

        found = [
            (item.role, item.resolve_id == ids[item.key.kind, item.key.track, item.key.start_frame])
            for item in built.result.report.items
        ]

        assert labels_of(built.result) == EVERY_ITEM
        assert found == [("sound", True)] * 2 + [("stem", True)] * 2 + [("picture", True)] * 2

    def test_the_report_is_stamped_by_the_clock_and_tied_to_the_plan_by_its_hash(
        self, built: Run
    ) -> None:
        report = built.result.report
        assert report.created_at == "2027-01-15T08:00:00Z"
        assert report.plan == PlanRef(str(built.files.path), report.plan.sha256)
        assert len(report.plan.sha256) == 64

    def test_the_report_is_written_beside_the_plan_and_holds_the_json_of_the_report(
        self, built: Run
    ) -> None:
        assert built.result.report_path == report_file(built.world)
        assert report_file(built.world).read_text() == built.result.report.to_json()

    def test_the_caption_file_is_left_beside_the_report(self, built: Run) -> None:
        assert (built.world.folder / "plan.r1.srt").is_file()

    def test_both_files_go_to_the_work_folder_when_one_is_given(
        self, world: World, full: PlanFiles
    ) -> None:
        out = world.folder / "out"
        out.mkdir()
        world.apply(full, work_dir=out)
        assert sorted(os.listdir(out)) == ["plan.r1.conform_report.json", "plan.r1.srt"]
        assert not report_file(world).exists()

    def test_the_project_is_saved_once_and_never_switched_or_exported(self, built: Run) -> None:
        assert built.world.manager.events == ["save"]

    def test_the_connection_switches_no_project(self, built: Run) -> None:
        assert built.world.connections == [(PROJECT_NAME, False)]

    def test_the_timeline_sits_in_the_run_bin_and_the_open_bin_is_as_it_was(
        self, built: Run
    ) -> None:
        world = built.world
        names = [clip.name for clip in world.bin().clips]
        assert names == ["a.mov", "b.mov", "v.wav", "m.wav", "dvr r1 conform", "plan.r1"]
        assert world.project.pool.current is world.project.pool.root

    def test_the_edit_page_is_opened(self, built: Run) -> None:
        assert ("OpenPage", ("edit",)) in built.world.log.calls
        assert built.world.resolve.ui.page == "edit"

    def test_only_calls_that_build_a_timeline_are_made(self, built: Run) -> None:
        assert set(built.world.log.names) <= ALLOWED

    def test_the_timeline_is_read_back_before_and_after_the_save(self, built: Run) -> None:
        log = built.world.log
        reads = [n for n, name in enumerate(log.names) if name == "GetMarkers"]
        saved = log.names.index("SaveProject")
        assert len(reads) == 2
        assert reads[0] < saved < reads[1]

    def test_the_example_manifest_is_built(self, tmp_path: Path) -> None:
        files = ExampleFolder(tmp_path).files()
        world = World(tmp_path)
        world.register(files.plan)
        report = world.apply(files).report
        assert (report.status, report.counts) == ("built", Counts(4, 0, 0, 0, 2, 1, 1, 0))


def refuse_the_first_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    answer_instead(monkeypatch, FakeTimeline, "AddMarker", False, when=lambda frame, *_: frame == 0)


class TestWarnings:
    @pytest.mark.parametrize("answer", ["", " ", None, 7])
    def test_an_id_that_is_no_text_is_kept_as_null(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch, answer: object
    ) -> None:
        answer_instead(monkeypatch, FakeItem, "GetUniqueId", answer)

        result = world.apply(full)

        assert (labels_of(result), {item.resolve_id for item in result.report.items}) == (
            EVERY_ITEM,
            {None},
        )

    def test_items_that_cannot_be_read_leave_the_map_empty_and_the_run_built(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fail_instead(monkeypatch, FakeItem, "GetUniqueId", RuntimeError("gone"))

        result = world.apply(full)

        assert (result.succeeded, result.report.items) == (True, ())
        message = "the report lists no items: reading the timeline failed: gone"
        assert findings_of(result, "warn") == [("items_unread", "", message)]

    def test_a_refused_marker_leaves_the_run_built(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        refuse_the_first_marker(monkeypatch)
        result = world.apply(full)
        assert result.succeeded
        assert findings_of(result, "warn") == [
            ("marker_refused", "/markers/0", "Resolve refused the marker at frame 0")
        ]
        assert (result.report.counts.markers_placed, result.report.counts.markers_refused) == (1, 1)

    def test_a_rate_resolve_reads_differently_is_a_warning_of_the_report(
        self, world: World, full: PlanFiles
    ) -> None:
        world.project.pool.files[full.plan.media[0].path] = VideoFile(24, 25.0, True)
        result = world.apply(full)
        assert result.succeeded
        assert findings_of(result, "warn") == [
            ("clip_rate_differs", "/media/0", "Resolve reads 25 fps for shot:a, the plan says 24")
        ]

    def test_captions_that_moved_are_a_warning_of_the_report(
        self, world: World, full: PlanFiles
    ) -> None:
        world.on_items(lambda item: setattr(item, "start", item.start + 5), "subtitle")
        result = world.apply(full)
        assert result.succeeded
        assert [code for code, _, _ in findings_of(result, "warn")] == ["caption_start"] * 2

    def test_captions_resolve_does_not_take_are_a_warning_and_none_are_counted(
        self, world: World, full: PlanFiles
    ) -> None:
        world.project.pool.unreadable.add(str(world.folder / "plan.r1.srt"))
        result = world.apply(full)
        assert result.succeeded
        assert [code for code, _, _ in findings_of(result, "warn")] == ["captions_not_placed"]
        assert result.report.counts.captions == 0


def blocked(world: World) -> ApplyRequest:
    return world.request(world.plan(PlanSpec(findings=(BLOCKER,))))


def empty(world: World) -> ApplyRequest:
    return world.request(world.plan(PlanSpec(shots=(ShotSpec("g", 24, missing=True),))))


def too_many_tracks(world: World) -> ApplyRequest:
    spec = PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24, track=33),))
    return world.request(world.plan(spec))


def no_plan_file(world: World) -> ApplyRequest:
    return ApplyRequest(world.folder / "none.json", PROJECT_NAME, "r1", world.folder)


def other_version(world: World) -> ApplyRequest:
    files = world.plan()
    files.path.write_text('{"conform_plan_version": 3}')
    return world.request(files)


def changed_file(world: World) -> ApplyRequest:
    files = world.plan()
    files.files["shot:a"].write_bytes(b"picture x.mov")
    return world.request(files)


def no_work_folder(world: World) -> ApplyRequest:
    return world.request(world.plan(), work_dir=world.folder / "missing")


def report_in_the_way(world: World) -> ApplyRequest:
    report_file(world).write_text("mine")
    return world.request(world.plan())


class TestRefusals:
    @pytest.mark.parametrize(
        ("prepare", "error", "message"),
        [
            pytest.param(blocked, InputRefused, "blocked by 1 failure", id="blocked"),
            pytest.param(empty, InputRefused, "places no picture", id="empty"),
            pytest.param(too_many_tracks, InputRefused, "audio track 33", id="tracks"),
            pytest.param(no_plan_file, PlanRefused, "does not exist", id="no-plan"),
            pytest.param(other_version, PlanVersionError, "is version 3", id="version"),
            pytest.param(changed_file, InputRefused, "other content", id="changed-file"),
            pytest.param(no_work_folder, ApplyRefused, "not an existing folder", id="no-folder"),
            pytest.param(report_in_the_way, ApplyRefused, "never overwrites", id="report"),
        ],
    )
    def test_a_refusal_leaves_resolve_and_the_folder_as_they_were(
        self,
        world: World,
        prepare: Callable[[World], ApplyRequest],
        error: type[ResolveError],
        message: str,
    ) -> None:
        request = prepare(world)
        before = sorted(os.listdir(world.folder))
        with pytest.raises(error, match=message):
            ConformApplier(world.sources).apply(request)
        assert world.connections == []
        assert world.log.calls == []
        assert sorted(os.listdir(world.folder)) == before

    def test_a_blocked_example_manifest_names_what_blocks_it(self, tmp_path: Path) -> None:
        files = ExampleFolder(tmp_path, "partial-with-gaps").files()
        with pytest.raises(InputRefused, match="must_unavailable at "):
            World(tmp_path).apply(files)

    def test_another_open_project_ends_the_run_before_anything_is_changed(
        self, world: World, full: PlanFiles
    ) -> None:
        message = "the open project is 'harbour', not 'other'; nothing was changed"
        with pytest.raises(ResolveError, match=message):
            world.apply(full, project="other")
        assert world.manager.events == []
        assert world.project.pool.root.children == []
        assert "OpenPage" not in world.log.names

    def test_a_timeline_name_that_is_taken_ends_the_run_before_the_bin_is_made(
        self, world: World, full: PlanFiles
    ) -> None:
        world.project.pool.CreateEmptyTimeline("dvr r1 conform")
        with pytest.raises(ResolveError, match=r"timeline name\(s\) already exist: dvr r1 conform"):
            world.apply(full)
        assert world.project.pool.root.children == []
        assert not report_file(world).exists()

    def test_a_bin_name_that_is_taken_ends_the_run_before_the_timeline_is_made(
        self, world: World, full: PlanFiles
    ) -> None:
        world.project.pool.AddSubFolder(world.project.pool.root, "dvr r1")
        with pytest.raises(ResolveError, match="bin 'dvr r1' already exists: pick a new run name"):
            world.apply(full)
        assert world.project.timelines == []
        assert not report_file(world).exists()

    def test_a_probe_that_cannot_look_stops_the_run_before_anything_is_changed(
        self, tmp_path: Path
    ) -> None:
        blind = World(tmp_path, probe=ScriptedProbe([ResolveError("cannot look for dialogs: x")]))
        with pytest.raises(ResolveError, match="cannot look for dialogs"):
            blind.apply(blind.plan())
        assert blind.project.pool.root.children == []


def audit_fails(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.on_items(cut_one_frame, "video", 1)


def build_fails(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    change_answer(
        monkeypatch, FakePool, "AppendToTimeline", lambda items: items[:-1], lambda i: len(i) == 2
    )


def save_fails(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.manager.save_ok = False


def save_loses_a_picture(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def lose_one(saved: object) -> object:
        timeline = world.project.current
        assert timeline is not None
        timeline.items.remove(timeline.GetItemListInTrack("video", 1)[-1])
        return saved

    change_answer(monkeypatch, FakeManager, "SaveProject", lose_one)


def unexpected_error(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    fail_instead(monkeypatch, FakeTimeline, "AddMarker", RuntimeError("boom"))


DAMAGES = [audit_fails, build_fails, save_fails, save_loses_a_picture, unexpected_error]
SHORT = (
    "Resolve placed 1 of 2 pictures from shot a (chunk 1); a short answer means a picture is "
    "missing (ledger timeline-append-errored-chunk-lost-on-save)"
)


class TestFailedRuns:
    @pytest.mark.parametrize("damage", DAMAGES)
    def test_a_failed_run_is_parked_reported_and_leaves_the_open_bin_as_it_was(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch, damage: Damage
    ) -> None:
        damage(world, monkeypatch)
        result = world.apply(full)
        assert (result.report.status, result.succeeded) == ("failed", False)
        assert result.report.timeline == TimelineRef(
            "dvr r1 conform", PARKED, ORIGIN, FPS, 1920, 1080
        )
        assert world.timeline().name == PARKED
        assert json.loads(report_file(world).read_text())["status"] == "failed"
        assert world.project.pool.current is world.project.pool.root

    @pytest.mark.parametrize(
        ("damage", "expected", "events"),
        [
            pytest.param(
                audit_fails,
                [
                    (
                        "picture_length",
                        "/segments/0",
                        "shot a lasts 23 frames on V1, the plan says 24",
                    ),
                    (
                        "picture_length",
                        "/segments/2",
                        "shot b lasts 35 frames on V1, the plan says 36",
                    ),
                ],
                [],
                id="audit",
            ),
            pytest.param(build_fails, [("build_failed", "", SHORT)], [], id="short-answer"),
            pytest.param(
                save_fails,
                [("build_failed", "", "SaveProject failed for 'harbour'")],
                ["save"],
                id="save-fails",
            ),
            pytest.param(
                save_loses_a_picture,
                [("picture_missing", "/segments/2", "shot b is not on V1 at frame 36")],
                ["save"],
                id="lost-on-save",
            ),
            pytest.param(
                unexpected_error, [("build_failed", "", "RuntimeError: boom")], [], id="error"
            ),
        ],
    )
    def test_each_failure_is_named_and_the_project_is_saved_only_after_a_clean_audit(
        self,
        world: World,
        full: PlanFiles,
        monkeypatch: pytest.MonkeyPatch,
        damage: Damage,
        expected: list[tuple[str, str, str]],
        events: list[str],
    ) -> None:
        damage(world, monkeypatch)
        result = world.apply(full)
        assert findings_of(result) == expected
        assert world.manager.events == events

    @pytest.mark.parametrize("error", [RuntimeError(), RuntimeError("  \n")], ids=["none", "blank"])
    def test_an_error_without_a_message_is_still_named_by_its_type(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        fail_instead(monkeypatch, FakeTimeline, "AddMarker", error)
        assert findings_of(world.apply(full)) == [("build_failed", "", "RuntimeError: no message")]

    def test_warnings_met_before_the_failure_stay_in_the_report_ahead_of_it(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        refuse_the_first_marker(monkeypatch)
        save_fails(world, monkeypatch)
        findings = world.apply(full).report.findings
        assert [(f.level, f.code) for f in findings] == [
            ("warn", "marker_refused"),
            ("fail", "build_failed"),
        ]

    def test_what_was_placed_before_the_failure_is_counted(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        unexpected_error(world, monkeypatch)
        result = world.apply(full)
        assert (result.report.counts, labels_of(result)) == (
            Counts(2, 1, 0, 0, 2, 2, 0, 0),
            EVERY_ITEM,
        )

    def test_a_picture_the_save_lost_is_not_in_the_items(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        save_loses_a_picture(world, monkeypatch)

        assert "V1@36:b" not in labels_of(world.apply(full))

    def test_a_failure_before_the_timeline_exists_leaves_the_bin_and_parks_nothing(
        self, world: World, full: PlanFiles
    ) -> None:
        world.project.pool.unreadable.add(str(full.files["shot:b"]))
        result = world.apply(full)
        assert (result.report.timeline, result.report.items) == (None, ())
        assert result.report.counts == Counts(0, 1, 0, 0, 0, 0, 0, 0)
        assert world.project.timelines == []
        assert [clip.name for clip in world.bin().clips] == ["a.mov"]
        assert findings_of(result)[0][0] == "build_failed"
        assert findings_of(result, "warn") == []

    @pytest.mark.usefixtures("far_zone")
    def test_the_stamp_of_a_parked_timeline_is_in_utc_whatever_the_local_zone(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        audit_fails(world, monkeypatch)
        timeline = world.apply(full).report.timeline
        assert timeline is not None
        assert timeline.parked_as == PARKED

    def test_a_timeline_that_cannot_be_renamed_is_reported_where_it_stays(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        audit_fails(world, monkeypatch)
        answer_instead(monkeypatch, FakeTimeline, "SetName", False)
        result = world.apply(full)
        assert result.report.timeline == TimelineRef(
            "dvr r1 conform", None, ORIGIN, FPS, 1920, 1080
        )
        assert findings_of(result, "warn") == [
            ("park_failed", "", "the failed timeline kept its name: remove it by hand")
        ]

    @pytest.mark.parametrize("error", [ResolveError("locked"), RuntimeError("locked")])
    def test_a_rename_that_raises_is_reported_with_its_reason(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        audit_fails(world, monkeypatch)
        fail_instead(monkeypatch, FakeTimeline, "SetName", error)
        result = world.apply(full)
        assert result.report.timeline is not None
        assert result.report.timeline.parked_as is None
        assert findings_of(result, "warn") == [
            ("park_failed", "", "the failed timeline was not renamed: locked")
        ]

    def test_an_interrupt_is_not_swallowed_and_the_open_bin_is_restored(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fail_instead(monkeypatch, FakeTimeline, "AddMarker", KeyboardInterrupt())
        with pytest.raises(KeyboardInterrupt):
            world.apply(full)
        assert world.project.pool.current is world.project.pool.root
        assert not report_file(world).exists()

    def test_a_report_that_cannot_be_written_is_told_and_the_built_timeline_stays(
        self, world: World, full: PlanFiles
    ) -> None:
        world.on_items(lambda item: report_file(world).write_text("someone else's"), "video", 1)
        result = world.apply(full)
        assert result.report.status == "built"
        assert result.report_path is None
        assert result.report_error == (
            f"the report could not be written to '{report_file(world)}': File exists"
        )
        assert report_file(world).read_text() == "someone else's"
        assert not result.succeeded

    def test_a_report_that_fails_to_write_for_any_reason_is_told_with_that_reason(
        self, world: World, full: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def full_disk(path: Path, text: str) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr("dvrkit.conform_apply.write_new_file", full_disk)
        result = world.apply(full)
        assert result.report_path is None
        assert result.report_error == (
            f"the report could not be written to '{report_file(world)}': No space left on device"
        )

    def test_a_result_succeeds_only_when_the_run_held_and_the_report_was_written(
        self, built: Run
    ) -> None:
        report = built.result.report
        path = Path("report.json")
        results = [
            ApplyResult(report, path, None),
            ApplyResult(replace(report, status="failed"), path, None),
            ApplyResult(report, None, "the report could not be written"),
        ]
        assert [result.succeeded for result in results] == [True, False, False]


class TestDialogWatch:
    def test_a_dialog_that_stays_open_calls_the_stuck_handler_while_the_build_waits(
        self, tmp_path: Path
    ) -> None:
        watched = World(tmp_path, probe=ScriptedProbe(default=True))
        files = watched.plan(FULL)
        watched.on_items(lambda item: watched.stuck.wait(5), "video", 1)
        watched.apply(files)
        assert watched.stuck.is_set()

    def test_a_quiet_probe_never_calls_the_stuck_handler(self, built: Run) -> None:
        assert not built.world.stuck.is_set()
