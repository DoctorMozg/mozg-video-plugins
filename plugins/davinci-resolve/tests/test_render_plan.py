"""Planning a master render: the request, folder, name, room, backup and the plan as text."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import NOW
from dvrkit.errors import ResolveError
from dvrkit.render_facts import estimate_size
from dvrkit.render_plan import Planner, PlanRequest, RenderPlanError, within
from dvrkit.renders import prores_master
from dvrkit.session import UNTITLED
from dvrkit.sizes import GIB, MIB
from render_docs import timeline_facts
from render_world import PlanWorld, build_world, codes


class TestRequest:
    def test_a_timeline_alone_is_a_request_with_the_defaults(self) -> None:
        request = PlanRequest("cut")

        assert (request.name, request.directory, request.min_free_gib) == (None, None, 2.0)
        assert request.min_free_bytes == 2 * GIB

    @pytest.mark.parametrize("name", ["a", "A_b-9", "x" * 100, "20261019-123045"])
    def test_a_name_the_renderer_takes_is_taken(self, name: str) -> None:
        assert PlanRequest("cut", name=name).name == name

    @pytest.mark.parametrize(
        "name",
        [
            "",
            " ",
            "two words",
            "a/b",
            "a\\b",
            "../x",
            ".hid",
            "with.dot",
            "x" * 101,
            "end\n",
            "ключ",
            "café",
            5,
            b"x",
            ["x"],
        ],
    )
    def test_a_name_the_renderer_would_refuse_is_refused_here(self, name: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the render name must be 1 to 100 letters"):
            PlanRequest("cut", name=name)

    @pytest.mark.parametrize("timeline", ["", "   ", None, 5])
    def test_a_timeline_is_named(self, timeline: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the timeline name must be a non-empty text"):
            PlanRequest(timeline)

    def test_a_timeline_name_can_be_anything_a_person_typed(self) -> None:
        assert PlanRequest("Фильм № 1 — final").timeline

    @pytest.mark.parametrize("folder", [Path("renders"), Path("."), "/abs/as/text", 5])
    def test_a_folder_is_an_absolute_path(self, folder: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the render folder must be an absolute path"):
            PlanRequest("cut", directory=folder)

    @pytest.mark.parametrize("folder", ["/a b/c", "/рендер/фильм"])
    def test_spaces_and_unicode_in_a_folder_are_fine(self, folder: str) -> None:
        assert PlanRequest("cut", directory=Path(folder)).directory == Path(folder)

    @pytest.mark.parametrize("keep", [True, None, "2", float("nan"), float("inf"), -0.5])
    def test_the_space_to_keep_is_a_number_of_gib_from_nothing_up(self, keep: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the space to keep free in GiB must be a number"):
            PlanRequest("cut", min_free_gib=keep)

    @pytest.mark.parametrize(
        ("keep", "bytes_"), [(0, 0), (0.5, GIB // 2), (3, 3 * GIB), (1e-12, 1), (2.5, 5 * GIB // 2)]
    )
    def test_the_space_to_keep_is_counted_in_bytes_and_rounded_up(
        self, keep: float, bytes_: int
    ) -> None:
        request = PlanRequest("cut", min_free_gib=keep)

        assert request.min_free_bytes == bytes_
        assert type(request.min_free_gib) is float


@pytest.fixture
def world(tmp_path: Path, backup_folder: Path, add_backup: Callable[..., Path]) -> PlanWorld:
    return build_world(tmp_path, backup_folder, add_backup)


def make_folder(world: PlanWorld, *parts: str) -> Path:
    folder = world.volume.joinpath(*parts)
    folder.mkdir(parents=True)
    return folder


def outside_folder(tmp_path: Path, name: str = "outside") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    return folder


def moment() -> str:
    return datetime.fromtimestamp(NOW).strftime("%Y%m%d-%H%M%S")


def refuse_to_follow(monkeypatch: pytest.MonkeyPatch, folder: Path, error: Exception) -> None:
    """Resolving `folder` fails with `error`; every other path is resolved as usual."""
    original = Path.resolve

    def resolve(self: Path, strict: bool = False) -> Path:
        if self == folder:
            raise error
        return original(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)


def as_nothing(path: Path) -> None:
    """Leaves the path unused."""


def as_file(path: Path) -> None:
    path.write_text("")


def as_folder(path: Path) -> None:
    path.mkdir()


def as_dangling_link(path: Path) -> None:
    path.symlink_to(path.parent / "nowhere")


def as_link_to_file(path: Path) -> None:
    target = path.parent / "real-target"
    target.write_text("")
    path.symlink_to(target)


class TestCleanPlan:
    def test_a_ready_world_has_nothing_to_report_and_the_files_have_their_places(
        self, world: PlanWorld
    ) -> None:
        plan = world.plan(name="master_v1")

        assert plan.findings == ()
        assert not plan.failed
        assert (plan.project, plan.name) == ("real", "master_v1")
        assert plan.directory == world.renders
        assert plan.target == world.renders / "master_v1.mov"
        assert plan.report == world.renders / "master_v1.mov.render.json"

    def test_the_master_has_the_size_and_rate_of_the_timeline_never_a_default(
        self, world: PlanWorld
    ) -> None:
        world.reader.facts = timeline_facts(width=1920, height=1080, rate=24.0, frames=48)

        assert world.plan(name="m").spec == prores_master(1920, 1080, 24.0)

    def test_an_unnamed_render_is_named_after_the_timeline_and_the_moment(
        self, world: PlanWorld
    ) -> None:
        world.reader.facts = timeline_facts(name="My Reel")

        assert world.plan("My Reel").name == f"My_Reel_{moment()}"

    def test_the_estimate_and_the_room_are_those_of_the_timeline_and_the_folder(
        self, world: PlanWorld
    ) -> None:
        world.free = 123_456_789_012

        plan = world.plan(name="m")

        assert plan.estimate == estimate_size(timeline_facts())
        assert (plan.free_bytes, plan.min_free_bytes) == (123_456_789_012, 2 * GIB)
        assert world.asked == [world.renders]

    def test_the_backup_is_reported_with_its_age(self, world: PlanWorld) -> None:
        plan = world.plan(name="m")

        assert plan.backup.fresh
        assert plan.backup.newest is not None
        assert (plan.backup.newest.path, plan.backup.newest.age) == (world.backup, 60.0)
        assert plan.backup_max_age == 1800.0

    def test_planning_creates_nothing_anywhere(self, world: PlanWorld) -> None:
        before = sorted(world.volume.rglob("*")) + sorted(world.config.backup_dir.rglob("*"))

        world.plan(name="m")

        assert (
            sorted(world.volume.rglob("*")) + sorted(world.config.backup_dir.rglob("*")) == before
        )

    def test_it_asks_only_for_the_timeline_that_was_named(self, world: PlanWorld) -> None:
        with pytest.raises(ResolveError, match="timeline 'other' is not in project 'real'"):
            world.plan("other")


class TestFolder:
    def test_the_first_render_root_that_exists_under_a_volume_is_the_default(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        elsewhere = outside_folder(tmp_path)
        world.config = replace(
            world.config, render_roots=(world.volume / "gone", elsewhere, world.renders)
        )

        assert world.plan(name="m").directory == world.renders

    def test_when_the_first_root_is_usable_it_wins(self, world: PlanWorld) -> None:
        second = make_folder(world, "second")
        world.config = replace(world.config, render_roots=(second, world.renders))

        assert world.plan(name="m").directory == second

    def test_with_no_render_root_at_all_the_person_is_sent_to_dvr_init(
        self, world: PlanWorld
    ) -> None:
        world.config = replace(world.config, render_roots=())

        with pytest.raises(RenderPlanError, match=r"no render folder: pass --dir.*dvr-init plan"):
            world.plan(name="m")

    def test_render_roots_that_cannot_be_used_are_named_and_dvr_init_is_suggested(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        gone, elsewhere = world.volume / "gone", outside_folder(tmp_path)
        world.config = replace(world.config, render_roots=(gone, elsewhere))

        with pytest.raises(RenderPlanError) as raised:
            world.plan(name="m")

        assert str(raised.value) == (
            f"none of the render roots ({str(gone)!r}, {str(elsewhere)!r}) is an existing folder "
            "under a Media Storage volume: pass --dir, or run `dvr-init plan` to choose them"
        )

    @pytest.mark.parametrize("make", [as_nothing, as_file, as_dangling_link])
    def test_a_folder_that_is_not_a_folder_cannot_be_planned(
        self, world: PlanWorld, make: Callable[[Path], None]
    ) -> None:
        path = world.volume / "x"
        make(path)

        with pytest.raises(RenderPlanError, match="is not an existing folder"):
            world.plan(name="m", directory=path)

    def test_dots_in_the_path_are_resolved_before_the_folder_is_judged(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        elsewhere = outside_folder(tmp_path)
        sneaky = world.renders / ".." / ".." / "outside"

        plan = world.plan(name="m", directory=sneaky)

        assert plan.directory == elsewhere
        assert codes(plan, "fail") == ["folder_outside_volumes", "folder_outside_roots"]

    def test_a_folder_outside_every_volume_fails_and_names_the_volumes(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        world.reader.mounted = ["/mnt/vol", "/mnt/other"]

        plan = world.plan(name="m", directory=outside_folder(tmp_path))

        assert codes(plan, "fail") == ["folder_outside_volumes", "folder_outside_roots"]
        assert "blocking dialog" in plan.findings[0].message
        assert "(volumes: '/mnt/vol'; '/mnt/other')" in plan.findings[0].message

    def test_with_no_volume_mounted_it_says_so(self, world: PlanWorld) -> None:
        world.reader.mounted = []

        plan = world.plan(name="m", directory=world.renders)

        assert codes(plan, "fail") == ["folder_outside_volumes"]
        assert "(volumes: none are mounted)" in plan.findings[0].message

    def test_a_folder_under_a_volume_but_outside_the_render_roots_fails_on_the_roots_only(
        self, world: PlanWorld
    ) -> None:
        world.config = replace(world.config, render_roots=(Path("/mnt/render"),))

        plan = world.plan(name="m", directory=make_folder(world, "other"))

        assert codes(plan) == ["folder_outside_roots"]
        assert "pass --dir inside one (roots: '/mnt/render')" in plan.findings[0].message

    def test_without_render_roots_a_folder_under_a_volume_is_enough(self, world: PlanWorld) -> None:
        world.config = replace(world.config, render_roots=())

        assert world.plan(name="m", directory=make_folder(world, "other")).findings == ()

    def test_a_folder_inside_a_render_root_is_inside_it(self, world: PlanWorld) -> None:
        deeper = world.renders / "2026" / "october"
        deeper.mkdir(parents=True)

        assert world.plan(name="m", directory=deeper).findings == ()

    def test_a_sibling_whose_name_starts_like_a_volume_is_not_inside_it(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        sibling = outside_folder(tmp_path, "volume-other")

        assert "folder_outside_volumes" in codes(world.plan(name="m", directory=sibling))

    def test_a_link_inside_a_volume_that_leads_out_of_it_fails(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        link = world.renders / "escape"
        link.symlink_to(outside_folder(tmp_path))

        plan = world.plan(name="m", directory=link)

        assert codes(plan, "fail") == ["folder_outside_volumes", "folder_outside_roots"]

    def test_a_link_outside_the_volumes_that_leads_in_fails_too(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        link = tmp_path / "shortcut"
        link.symlink_to(world.renders)

        plan = world.plan(name="m", directory=link)

        assert codes(plan, "fail") == ["folder_outside_volumes", "folder_outside_roots"]

    def test_a_link_inside_the_volume_to_a_render_root_is_not_inside_the_root_as_written(
        self, world: PlanWorld
    ) -> None:
        link = world.volume / "alias"
        link.symlink_to(world.renders)

        assert codes(world.plan(name="m", directory=link)) == ["folder_outside_roots"]

    def test_a_volume_reached_through_a_link_holds_the_folders_below_it(
        self, world: PlanWorld, tmp_path: Path
    ) -> None:
        door = tmp_path / "door"
        door.symlink_to(world.volume)
        world.reader.mounted = [str(door)]
        world.config = replace(world.config, render_roots=(door / "renders",))

        assert world.plan(name="m", directory=door / "renders").findings == ()

    @pytest.mark.parametrize("parts", [("my renders",), ("фильм", "рендер")])
    def test_spaces_and_unicode_in_the_folder_are_fine(
        self, world: PlanWorld, parts: tuple[str, ...]
    ) -> None:
        folder = world.renders.joinpath(*parts)
        folder.mkdir(parents=True)

        plan = world.plan(name="m", directory=folder)

        assert plan.findings == ()
        assert plan.target == folder / "m.mov"


class TestWithin:
    def test_a_root_holds_itself_and_what_is_below_it(self, tmp_path: Path) -> None:
        below = tmp_path / "a" / "b"
        below.mkdir(parents=True)

        assert within(tmp_path / "a", [tmp_path / "a"])
        assert within(below, [tmp_path / "a"])
        assert not within(tmp_path, [tmp_path / "a"])

    def test_no_roots_hold_nothing(self, tmp_path: Path) -> None:
        assert not within(tmp_path, [])

    def test_a_root_with_dots_and_a_trailing_slash_is_read_as_it_means(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "a").mkdir()

        assert within(tmp_path / "a", [Path(f"{tmp_path}/x/../a/")])

    def test_a_loop_of_links_is_judged_as_written(self, tmp_path: Path) -> None:
        loop = tmp_path / "loop"
        loop.symlink_to(loop)

        assert within(loop, [loop])
        assert not within(loop, [tmp_path / "other"])

    @pytest.mark.parametrize("error", [OSError(13, "denied"), RuntimeError("loop")])
    def test_a_folder_that_cannot_be_followed_is_judged_as_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        folder = tmp_path / "a"
        folder.mkdir()
        refuse_to_follow(monkeypatch, folder, error)

        assert within(folder, [tmp_path])
        assert not within(folder, [tmp_path / "other"])


class TestName:
    @pytest.mark.parametrize("make", [as_file, as_folder, as_dangling_link, as_link_to_file])
    def test_a_name_that_is_taken_fails_whatever_took_it(
        self, world: PlanWorld, make: Callable[[Path], None]
    ) -> None:
        make(world.renders / "m.mov")

        plan = world.plan(name="m")

        assert codes(plan, "fail") == ["name_exists"]
        assert plan.findings[0].message == (
            "'m.mov' already exists in the render folder: pick another --name"
        )

    @pytest.mark.parametrize("make", [as_file, as_dangling_link])
    def test_a_report_that_is_there_already_fails_by_itself(
        self, world: PlanWorld, make: Callable[[Path], None]
    ) -> None:
        make(world.renders / "m.mov.render.json")

        plan = world.plan(name="m")

        assert codes(plan, "fail") == ["report_exists"]
        assert plan.findings[0].message == (
            "'m.mov.render.json' already exists in the render folder: pick another --name"
        )

    def test_both_in_the_way_are_both_named(self, world: PlanWorld) -> None:
        (world.renders / "m.mov").write_text("")
        (world.renders / "m.mov.render.json").write_text("{}")

        assert codes(world.plan(name="m")) == ["name_exists", "report_exists"]

    def test_files_of_the_same_stem_that_are_not_the_master_are_no_hindrance(
        self, world: PlanWorld
    ) -> None:
        for other in ("m.wav", "m.mov.bak", "m.mp4", "mm.mov", "M.mov", "m.render.json"):
            (world.renders / other).write_text("")

        assert world.plan(name="m").findings == ()

    def test_an_unnamed_render_that_meets_a_file_of_the_same_second_fails(
        self, world: PlanWorld
    ) -> None:
        (world.renders / f"cut_{moment()}.mov").write_text("")

        assert codes(world.plan()) == ["name_exists"]


class TestDisk:
    @staticmethod
    def needed(keep_gib: float = 2.0) -> int:
        return estimate_size(timeline_facts()).total_bytes + int(keep_gib * GIB)

    def test_the_free_space_must_hold_the_estimate_and_the_room_to_keep(
        self, world: PlanWorld
    ) -> None:
        world.free = self.needed()
        assert world.plan(name="m").findings == ()

        world.free = self.needed() - 1
        assert codes(world.plan(name="m"), "fail") == ["disk_too_small"]

    @pytest.mark.parametrize("keep", [0.0, 0.5, 10.0])
    def test_the_room_to_keep_is_the_option_not_a_constant(
        self, world: PlanWorld, keep: float
    ) -> None:
        world.free = self.needed(keep)
        assert world.plan(name="m", min_free_gib=keep).findings == ()

        world.free = self.needed(keep) - 1
        assert codes(world.plan(name="m", min_free_gib=keep)) == ["disk_too_small"]

    def test_the_message_says_what_is_free_what_is_needed_and_what_stays_free(
        self, world: PlanWorld
    ) -> None:
        world.free = 512 * MIB

        message = world.plan(name="m").findings[0].message

        assert "only 512.0 MiB are free" in message
        assert "about 845.2 MiB" in message
        assert "2.00 GiB must stay free" in message

    def test_a_disk_that_cannot_be_read_fails_by_itself_and_leaves_the_room_unknown(
        self, world: PlanWorld
    ) -> None:
        world.free = OSError(5, "Input/output error")

        plan = world.plan(name="m")

        assert codes(plan, "fail") == ["disk_unreadable"]
        assert plan.free_bytes is None
        assert plan.findings[0].message == (
            f"cannot read the free space of {str(world.renders)!r}: [Errno 5] Input/output error"
        )


class TestBackup:
    def test_no_backup_fails_and_names_dvr_backup(self, world: PlanWorld) -> None:
        world.backup.unlink()

        plan = world.plan(name="m")

        assert codes(plan) == ["backup_missing"]
        assert "run dvr-backup first" in plan.findings[0].message
        assert plan.backup.newest is None

    def test_a_backup_folder_that_does_not_exist_is_no_backup(self, world: PlanWorld) -> None:
        world.backup.unlink()
        world.config.backup_dir.rmdir()

        assert codes(world.plan(name="m")) == ["backup_missing"]

    def test_a_backup_as_old_as_the_limit_still_counts(self, world: PlanWorld) -> None:
        os.utime(world.backup, (NOW - 1800.0, NOW - 1800.0))

        assert world.plan(name="m").findings == ()

    @pytest.mark.parametrize(("age", "said"), [(1801.0, "30 min"), (7200.0, "2 h")])
    def test_a_backup_past_the_limit_is_stale_and_said_with_its_age(
        self, world: PlanWorld, age: float, said: str
    ) -> None:
        os.utime(world.backup, (NOW - age, NOW - age))

        plan = world.plan(name="m")

        assert codes(plan, "fail") == ["backup_stale"]
        assert plan.findings[0].message == (
            f"the newest project backup is {said} old, past the limit of 30 min: "
            "run dvr-backup first"
        )

    def test_the_newest_of_several_backups_is_the_one_that_counts(self, world: PlanWorld) -> None:
        os.utime(world.backup, (NOW - 7200.0, NOW - 7200.0))
        (world.config.backup_dir / "real_newer.drp").write_bytes(b"x")
        os.utime(world.config.backup_dir / "real_newer.drp", (NOW - 30.0, NOW - 30.0))

        assert world.plan(name="m").findings == ()


class TestProject:
    def test_the_untitled_project_fails_and_is_named_in_the_plan(self, world: PlanWorld) -> None:
        world.reader.project = UNTITLED

        plan = world.plan(name="m")

        assert codes(plan, "fail") == ["untitled_project"]
        assert plan.project == UNTITLED
        assert plan.findings[0].message == (
            "the open project is 'Untitled Project', which was never saved: "
            "save it under a name first"
        )

    def test_a_project_that_only_looks_untitled_is_a_project(self, world: PlanWorld) -> None:
        world.reader.project = "Untitled Project 2"

        assert world.plan(name="m").findings == ()

    def test_a_timeline_without_a_video_clip_fails(self, world: PlanWorld) -> None:
        world.reader.facts = timeline_facts(video_items=0)

        plan = world.plan(name="m")

        assert codes(plan) == ["no_video_item"]
        assert plan.findings[0].message == (
            "timeline 'cut' has no clip on a video track: Resolve queues no render job for it"
        )

    @pytest.mark.parametrize("clips", [1, 3])
    def test_a_timeline_with_a_video_clip_is_enough(self, world: PlanWorld, clips: int) -> None:
        world.reader.facts = timeline_facts(video_items=clips)

        assert world.plan(name="m").findings == ()

    def test_another_render_in_progress_fails(self, world: PlanWorld) -> None:
        world.reader.busy = True

        plan = world.plan(name="m")

        assert codes(plan) == ["render_in_progress"]
        assert "dvr-render status" in plan.findings[0].message

    def test_a_missing_ffprobe_fails_before_a_long_render_is_started(
        self, world: PlanWorld
    ) -> None:
        world.tools = {"ffmpeg"}

        plan = world.plan(name="m")

        assert codes(plan) == ["ffprobe_missing"]
        assert "install ffmpeg" in plan.findings[0].message


class TestNotes:
    @pytest.mark.parametrize("rate", [23.976, 29.97, 59.94])
    def test_a_fractional_rate_is_a_warning_and_the_plan_still_runs(
        self, world: PlanWorld, rate: float
    ) -> None:
        world.reader.facts = timeline_facts(rate=rate, frames=240)

        plan = world.plan(name="m")

        assert [(f.level, f.code) for f in plan.findings] == [("warn", "fractional_rate")]
        assert plan.findings[0].message == (
            f"the frame rate {rate:g} is not a whole number: masters at fractional rates have "
            "not been measured, and Resolve may refuse the job"
        )
        assert not plan.failed

    @pytest.mark.parametrize("rate", [24.0, 25.0, 30.0, 50.0, 60.0])
    def test_a_whole_rate_has_nothing_to_note(self, world: PlanWorld, rate: float) -> None:
        world.reader.facts = timeline_facts(rate=rate)

        assert world.plan(name="m").findings == ()

    @pytest.mark.parametrize(("space", "shown"), [("", "not stated"), ("Rec.2020", "'Rec.2020'")])
    def test_a_colour_space_that_was_not_measured_is_a_warning(
        self, world: PlanWorld, space: str, shown: str
    ) -> None:
        world.reader.facts = timeline_facts(output_space=space)

        plan = world.plan(name="m")

        assert [(f.level, f.code) for f in plan.findings] == [("warn", "colour_not_judged")]
        assert plan.findings[0].message == (
            f"the output colour space is {shown}: only 'Rec.709 Gamma 2.2' and 'Rec.709 (Scene)' "
            "masters have been measured, so the colour tags are recorded, not judged"
        )
        assert not plan.failed

    def test_the_scene_output_space_of_a_default_project_is_judged(self, world: PlanWorld) -> None:
        world.reader.facts = timeline_facts(output_space="Rec.709 (Scene)")

        assert world.plan(name="m").findings == ()

    def test_a_master_with_as_many_samples_as_gstreamer_refuses_is_a_warning(
        self, world: PlanWorld
    ) -> None:
        # 4096 frames at 30 fps are 6,553,600 samples at 48 kHz, the first count refused.
        world.reader.facts = timeline_facts(frames=4096)

        plan = world.plan(name="m")

        assert [(f.level, f.code) for f in plan.findings] == [("warn", "gstreamer_index")]
        assert plan.findings[0].message == (
            "the master's sound will be 6,553,600 samples long, and GStreamer 1.24 refuses to "
            "index 6,553,600 or more (about 136.5 s), so its players may play the master mute: "
            "listen to the copy that dvr-render review makes"
        )
        assert not plan.failed

    @pytest.mark.parametrize(("rate", "frames"), [(30.0, 4095), (29.97, 4091)])
    def test_a_master_a_frame_shorter_has_nothing_to_note_about_gstreamer(
        self, world: PlanWorld, rate: float, frames: int
    ) -> None:
        world.reader.facts = timeline_facts(rate=rate, frames=frames)

        assert "gstreamer_index" not in codes(world.plan(name="m"))

    def test_a_long_master_at_a_fractional_rate_is_counted_in_samples(
        self, world: PlanWorld
    ) -> None:
        # 4091 frames at 29.97 fps are 6,552,146 samples, 4092 frames 6,553,747.
        world.reader.facts = timeline_facts(rate=29.97, frames=4092)

        assert codes(world.plan(name="m")) == ["fractional_rate", "gstreamer_index"]


class TestOrder:
    def test_findings_come_in_a_fixed_order(self, world: PlanWorld, tmp_path: Path) -> None:
        elsewhere = outside_folder(tmp_path)
        (elsewhere / "m.mov").write_text("")
        (elsewhere / "m.mov.render.json").write_text("{}")
        world.reader.project = UNTITLED
        world.reader.facts = timeline_facts(video_items=0, rate=29.97, frames=300, output_space="")
        world.reader.busy = True
        world.free = 0
        world.backup.unlink()
        world.tools = set()

        plan = world.plan(name="m", directory=elsewhere)

        assert codes(plan) == [
            "untitled_project",
            "no_video_item",
            "render_in_progress",
            "folder_outside_volumes",
            "folder_outside_roots",
            "name_exists",
            "report_exists",
            "disk_too_small",
            "backup_missing",
            "ffprobe_missing",
            "fractional_rate",
            "colour_not_judged",
        ]
        assert plan.failed

    def test_a_disk_that_cannot_be_read_takes_the_place_of_a_disk_too_small(
        self, world: PlanWorld
    ) -> None:
        (world.renders / "m.mov.render.json").write_text("{}")
        world.free = OSError("gone")
        world.backup.unlink()

        assert codes(world.plan(name="m")) == ["report_exists", "disk_unreadable", "backup_missing"]


class TestLogging:
    @pytest.mark.parametrize(("busy", "end"), [(False, "it can run"), (True, "it would not run")])
    def test_the_plan_is_logged_with_its_verdict(
        self, world: PlanWorld, caplog: pytest.LogCaptureFixture, busy: bool, end: str
    ) -> None:
        world.reader.busy = busy

        with caplog.at_level(logging.INFO):
            world.plan(name="m")

        assert f"planned the render of 'cut' to {world.renders / 'm.mov'}" in caplog.text
        assert caplog.text.rstrip().endswith(end)


class TestPlannerInputs:
    def test_the_planner_needs_its_sources(self) -> None:
        with pytest.raises(ValueError, match="the planner needs PlanSources"):
            Planner(object())  # type: ignore[arg-type]

    def test_the_plan_needs_a_request(self, world: PlanWorld) -> None:
        with pytest.raises(ValueError, match="the plan needs a PlanRequest"):
            Planner(world.sources()).plan("cut")  # type: ignore[arg-type]
