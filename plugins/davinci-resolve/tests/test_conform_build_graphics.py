"""Building logos and titles on the timeline: tracks above the inserts, stills, carriers."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from conform_apply_docs import (
    SIZE,
    InsertSpec,
    PlanSpec,
    ShotSpec,
    World,
    graphic_files,
)
from dvrkit.conform_build import MAX_VIDEO_TRACKS
from dvrkit.conform_values import LogoPlacement, TitlePlacement
from dvrkit.errors import ResolveError
from dvrkit.graphics import logo_transform
from resolve_fakes import FakeClip, FakeItem, FakeTimeline

SHOTS = (ShotSpec("a", 24), ShotSpec("b", 36, source_in=10))


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def logo_at(folder: Path, **changes: object) -> LogoPlacement:
    fields: dict[str, object] = {
        "cue_id": "mark",
        "file": str(graphic_files(folder)[0]),
        "sha256": "a" * 64,
        "width": 640,
        "height": 320,
        "track": 2,
        "start_frame": 6,
        "frames": 30,
        "position": "top_right",
        "size": 0.15,
        "fade_in": 6,
        "fade_out": 6,
    }
    return LogoPlacement(**{**fields, **changes})  # type: ignore[arg-type]


def title_at(folder: Path, **changes: object) -> TitlePlacement:
    fields: dict[str, object] = {
        "cue_id": "ttl",
        "file": str(graphic_files(folder)[1]),
        "sha256": "b" * 64,
        "text": "THE ROAD",
        "fields": {"Subtitle": "Ep 3"},
        "track": 2,
        "start_frame": 12,
        "frames": 24,
    }
    return TitlePlacement(**{**fields, **changes})  # type: ignore[arg-type]


def spec(
    *, logos: tuple[LogoPlacement, ...] = (), titles: tuple[TitlePlacement, ...] = ()
) -> PlanSpec:
    return PlanSpec(shots=SHOTS, logos=logos, titles=titles)


class TestLogo:
    def test_a_logo_is_a_still_on_its_track_for_the_planned_frames(self, world: World) -> None:
        world.build(world.plan(spec(logos=(logo_at(world.folder),))))

        (start, end, _), *_ = world.items("r1", "video", 2)
        assert (start, end) == (6, 36)
        assert world.timeline().GetTrackCount("video") == 2

    def test_the_marks_are_cleared_so_the_picture_keeps_no_length_of_its_own(
        self, world: World
    ) -> None:
        world.build(world.plan(spec(logos=(logo_at(world.folder),))))

        clip = next(c for c in world.bin().clips if c.GetName() == "logo.png")
        assert isinstance(clip, FakeClip)
        assert clip.marks is None

    def test_it_is_placed_by_the_measured_numbers(self, world: World) -> None:
        logo = logo_at(world.folder)
        world.build(world.plan(spec(logos=(logo,))))

        item = _items(world, 2)[0]
        move = logo_transform("top_right", 0.15, (640, 320), SIZE, "fill")
        props = item.GetProperties()
        assert props["Pan"] == pytest.approx(move.pan)
        assert props["Tilt"] == pytest.approx(move.tilt)
        assert props["ZoomX"] == props["ZoomY"] == pytest.approx(move.zoom)

    def test_the_placement_follows_the_fit_of_the_plan(self, world: World) -> None:
        world.build(world.plan(replace(spec(logos=(logo_at(world.folder),)), fit="fit")))

        props = _items(world, 2)[0].GetProperties()
        assert props["ZoomX"] == pytest.approx(
            logo_transform("top_right", 0.15, (640, 320), SIZE, "fit").zoom
        )

    def test_each_fade_is_a_dissolve_at_its_end_of_the_picture(self, world: World) -> None:
        world.build(world.plan(spec(logos=(logo_at(world.folder),))))

        origin = world.timeline().GetStartFrame()
        spans = sorted(
            (item.start - origin, item.end - origin)
            for item in world.timeline().items
            if item.kind == "transition"
        )
        assert spans == [(6, 12), (30, 36)]

    def test_no_fade_asks_for_no_transition(self, world: World) -> None:
        logo = logo_at(world.folder, fade_in=0, fade_out=0)

        world.build(world.plan(spec(logos=(logo,))))

        assert not [i for i in world.timeline().items if i.kind == "transition"]

    def test_a_logo_goes_above_an_insert_on_the_next_track(self, world: World) -> None:
        plan = PlanSpec(
            shots=SHOTS, inserts=(InsertSpec("i1", 6),), logos=(logo_at(world.folder, track=3),)
        )

        world.build(world.plan(plan))

        assert world.timeline().GetTrackCount("video") == 3
        assert len(_items(world, 3)) == 1
        assert [item.clip for item in _items(world, 2)] == ["i1.mov"]

    def test_a_logo_that_two_cues_share_is_imported_once(self, world: World) -> None:
        first = logo_at(world.folder)
        second = logo_at(world.folder, cue_id="again", start_frame=40, frames=10, fade_in=0)

        world.build(world.plan(spec(logos=(first, second))))

        assert len(_items(world, 2)) == 2
        assert [c.GetName() for c in world.bin().clips].count("logo.png") == 1

    def test_a_picture_resolve_does_not_import_stops_the_build(self, world: World) -> None:
        files = world.plan(spec(logos=(logo_at(world.folder),)))
        world.project.pool.unreadable.add(files.plan.logos[0].file)

        _, error = world.failing_build(files)

        assert isinstance(error, ResolveError)
        assert "did not import the logo" in str(error)

    def test_a_placement_that_does_not_read_back_stops_the_build(self, world: World) -> None:
        files = world.plan(spec(logos=(logo_at(world.folder),)))
        world.on_items(lambda item: item.ignore.update({"Pan", "Tilt"}), "video", 2)

        _, error = world.failing_build(files)

        assert "reads Pan=" in str(error)

    def test_a_plan_with_a_logo_above_the_track_limit_is_refused_before_resolve_is_asked(
        self, world: World
    ) -> None:
        files = world.plan(spec(logos=(logo_at(world.folder, track=MAX_VIDEO_TRACKS + 1),)))

        with pytest.raises(ValueError, match=f"uses video track {MAX_VIDEO_TRACKS + 1}"):
            world.builder(files)


class TestTitle:
    def test_a_title_is_a_carrier_nested_on_its_track(self, world: World) -> None:
        world.build(world.plan(spec(titles=(title_at(world.folder),))))

        (start, end, _), *_ = world.items("r1", "video", 2)
        assert (start, end) == (12, 36)

    def test_the_carrier_holds_the_template_with_its_slots_filled(self, world: World) -> None:
        world.build(world.plan(spec(titles=(title_at(world.folder),))))

        carrier = _carrier(world, 1)
        (item,) = carrier.items
        comp = item.GetFusionCompByIndex(item.GetFusionCompCount())
        assert comp is not None
        macro = comp.FindTool("SeriesTitleCard")
        assert macro is not None
        assert macro.GetInput("Input1") == "THE ROAD"
        assert macro.GetInput("Input2") == "Ep 3"

    def test_the_carrier_lasts_as_long_as_the_title(self, world: World) -> None:
        world.build(world.plan(spec(titles=(title_at(world.folder, frames=40),))))

        carrier = _carrier(world, 1)
        assert carrier.GetEndFrame() - carrier.GetStartFrame() == 40

    def test_each_title_has_a_carrier_and_the_cut_is_the_timeline_left_open(
        self, world: World
    ) -> None:
        titles = (
            title_at(world.folder),
            title_at(world.folder, cue_id="two", start_frame=40, frames=10),
        )

        world.build(world.plan(spec(titles=titles)))

        names = [t.name for t in world.project.timelines]
        assert len(names) == 3
        assert world.project.current is world.timeline()

    def test_a_template_that_resolve_does_not_import_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(FakeItem, "ImportFusionComp", lambda self, path: None)
        files = world.plan(spec(titles=(title_at(world.folder),)))

        _, error = world.failing_build(files)

        assert "import the template SeriesTitleCard" in str(error)


def _items(world: World, track: int) -> list[FakeItem]:
    return [i for i in world.timeline().GetItemListInTrack("video", track) if i.kind == "video"]


def _carrier(world: World, number: int) -> FakeTimeline:
    found = [t for t in world.project.timelines if t.name.endswith(f"title {number}")]
    assert len(found) == 1, f"expected one carrier {number}, got {len(found)}"
    return found[0]
