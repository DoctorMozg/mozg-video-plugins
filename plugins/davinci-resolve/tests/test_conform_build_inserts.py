"""Building inserts on the timeline: video tracks from V2, picture alone, sound apart."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conform_apply_docs import (
    CallLog,
    InsertSpec,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
    answer_instead,
    shift_one_frame,
)
from dvrkit.conform_build import MAX_VIDEO_TRACKS, PICTURE_CHUNK
from dvrkit.errors import ResolveError
from resolve_fakes import FakeTimeline

SHOTS = (ShotSpec("a", 24), ShotSpec("b", 36, source_in=10))
Span = tuple[int, int, tuple[int, int]]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def inserted(*inserts: InsertSpec, stems: tuple[StemSpec, ...] = ()) -> PlanSpec:
    """Shot a on frames 0-24 and shot b on 24-60, with the inserts over them."""
    return PlanSpec(shots=SHOTS, inserts=inserts, stems=stems)


def appended(log: CallLog) -> list[dict[str, Any]]:
    """The infos of every dict append, without the clip, in the order they were made."""
    return [
        {key: value for key, value in info.items() if key != "mediaPoolItem"}
        for (infos,) in log.arguments("AppendToTimeline")
        for info in infos
        if isinstance(info, dict)
    ]


def of_insert(infos: list[dict[str, Any]], media_type: int, track: int) -> list[dict[str, Any]]:
    return [
        info
        for info in infos
        if info.get("mediaType") == media_type and info.get("trackIndex") == track
    ]


class TestVideoTracks:
    def test_a_plan_without_inserts_adds_no_video_track_and_asks_for_no_media_type(
        self, world: World
    ) -> None:
        world.build(world.plan(PlanSpec()))

        assert ("video",) not in world.log.arguments("AddTrack")
        assert all("mediaType" not in info for info in appended(world.log))

    def test_one_insert_asks_for_v2(self, world: World) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 6))))

        assert world.timeline().GetTrackCount("video") == 2
        assert world.log.arguments("AddTrack").count(("video",)) == 1

    def test_overlapping_inserts_ask_for_a_track_each(self, world: World) -> None:
        spec = inserted(InsertSpec("i1", 6), InsertSpec("i2", 10, track=3))

        world.build(world.plan(spec))

        assert world.timeline().GetTrackCount("video") == 3
        assert world.log.arguments("AddTrack").count(("video",)) == 2

    def test_the_tracks_come_before_the_first_picture(self, world: World) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 6))))

        calls = world.log.calls
        adds = [
            n for n, (name, args) in enumerate(calls) if name == "AddTrack" and args == ("video",)
        ]
        first = world.log.names.index("AppendToTimeline")
        assert adds
        assert all(position < first for position in adds)

    @pytest.mark.parametrize(
        ("answer", "message"),
        [
            (False, "Resolve refused to add a video track"),
            (True, "adding a video track took the count from 1 to 1"),
        ],
        ids=["refused", "no-growth"],
    )
    def test_a_video_track_that_does_not_come_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch, answer: bool, message: str
    ) -> None:
        answer_instead(
            monkeypatch, FakeTimeline, "AddTrack", answer, when=lambda kind, *_: kind == "video"
        )

        _, error = world.failing_build(world.plan(inserted(InsertSpec("i1", 6))))

        assert str(error) == message

    def test_a_plan_that_needs_more_video_tracks_than_the_limit_is_refused_before_resolve_is_asked(
        self, world: World
    ) -> None:
        files = world.plan(inserted(InsertSpec("i1", 6, track=MAX_VIDEO_TRACKS + 1)))

        with pytest.raises(ValueError, match=f"uses video track {MAX_VIDEO_TRACKS + 1}"):
            world.builder(files)

        assert world.log.calls == []


class TestInsertPictures:
    def test_an_insert_lands_alone_on_its_track_at_its_frame(self, world: World) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 6, 12))))

        assert world.items("r1", "video", 2) == [(6, 18, (0, 12))]
        assert world.items("r1", "video", 1) == [(0, 24, (0, 24)), (24, 60, (10, 46))]

    def test_the_append_asks_for_the_picture_only_on_that_track(self, world: World) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 6, 12, source_in=3))))

        (info,) = of_insert(appended(world.log), 1, 2)
        origin = world.timeline().GetStartFrame()
        assert info == {
            "startFrame": 3,
            "endFrame": 15,
            "recordFrame": origin + 6,
            "trackIndex": 2,
            "mediaType": 1,
        }

    def test_an_insert_that_is_under_leaves_the_sound_of_the_pictures_whole(
        self, world: World
    ) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 6, 12))))

        assert world.items("r1", "audio", 1) == [(0, 24, (0, 24)), (24, 60, (10, 46))]
        assert of_insert(appended(world.log), 2, 1) == []

    def test_inserts_on_two_tracks_both_stay_whole(self, world: World) -> None:
        spec = inserted(InsertSpec("i1", 6, 12), InsertSpec("i2", 10, 12, track=3))

        world.build(world.plan(spec))

        assert world.items("r1", "video", 2) == [(6, 18, (0, 12))]
        assert world.items("r1", "video", 3) == [(10, 22, (0, 12))]

    def test_inserts_one_after_the_other_share_a_track(self, world: World) -> None:
        spec = inserted(InsertSpec("i1", 6, 12), InsertSpec("i2", 18, 12))

        world.build(world.plan(spec))

        assert world.items("r1", "video", 2) == [(6, 18, (0, 12)), (18, 30, (0, 12))]

    def test_an_insert_may_cross_a_cut(self, world: World) -> None:
        world.build(world.plan(inserted(InsertSpec("i1", 18, 12))))

        assert world.items("r1", "video", 2) == [(18, 30, (0, 12))]

    def test_the_progress_counts_the_inserts_placed(self, world: World) -> None:
        builder = world.build(world.plan(inserted(InsertSpec("i1", 6), InsertSpec("i2", 30))))

        assert (builder.progress.pictures, builder.progress.inserts) == (2, 2)

    def test_inserts_go_in_chunks_like_the_pictures(self, world: World) -> None:
        many = tuple(InsertSpec(f"i{n:02d}", n, 1) for n in range(PICTURE_CHUNK + 1))

        builder = world.build(world.plan(inserted(*many)))

        sizes = [len(infos) for (infos,) in world.log.arguments("AppendToTimeline")]
        assert sizes == [2, PICTURE_CHUNK, 1]
        assert builder.progress.inserts == PICTURE_CHUNK + 1

    def test_a_short_answer_for_the_inserts_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = world.plan(inserted(InsertSpec("i1", 6)))
        answer_instead(
            monkeypatch,
            type(world.project.pool),
            "AppendToTimeline",
            [],
            when=lambda infos: any(info.get("mediaType") == 1 for info in infos),
        )

        _, error = world.failing_build(files)

        assert "Resolve placed 0 of 1 pictures from shot i1" in str(error)


class TestAddedSound:
    @pytest.fixture(params=["add", "duck"])
    def spec(self, request: pytest.FixtureRequest) -> PlanSpec:
        """An insert that plays its sound on a lane: one that adds it, or one that ducks."""
        sounding = InsertSpec("i1", 6, 12, sound=request.param, sound_track=3)
        return inserted(sounding, stems=(StemSpec("v", 0, 20, 2, "voice"),))

    def test_the_sound_lands_on_its_lane_at_the_start_of_the_insert(
        self, world: World, spec: PlanSpec
    ) -> None:
        world.build(world.plan(spec))

        assert world.items("r1", "audio", 3) == [(6, 18, (0, 12))]

    def test_it_is_asked_for_alone_with_the_range_of_the_insert(
        self, world: World, spec: PlanSpec
    ) -> None:
        world.build(world.plan(spec))

        (info,) = of_insert(appended(world.log), 2, 3)
        assert (info["startFrame"], info["endFrame"]) == (0, 12)

    def test_the_pictures_keep_their_sound_whole_on_a1(self, world: World, spec: PlanSpec) -> None:
        world.build(world.plan(spec))

        assert world.items("r1", "audio", 1) == [(0, 24, (0, 24)), (24, 60, (10, 46))]

    def test_an_insert_whose_file_has_no_sound_adds_no_sound(self, world: World) -> None:
        spec = inserted(InsertSpec("i1", 6, 12, sound="add", has_sound=False))

        builder = world.build(world.plan(spec))

        assert builder.progress.sound_pieces == 0
        assert of_insert(appended(world.log), 2, 2) == []

    def test_a_sound_that_lands_a_frame_late_stops_the_build(
        self, world: World, spec: PlanSpec
    ) -> None:
        files = world.plan(spec)
        world.on_items(shift_one_frame, "audio", 3)

        _, error = world.failing_build(files)

        assert isinstance(error, ResolveError)
        assert "the sound of insert i1 landed at frame 7 for 12 frames" in str(error)


class TestOwnSound:
    def own(self, *inserts: InsertSpec) -> PlanSpec:
        return inserted(*inserts)

    def test_the_shot_under_an_insert_goes_on_v1_alone_and_the_other_keeps_its_sound(
        self, world: World
    ) -> None:
        spec = self.own(InsertSpec("i1", 6, 12, sound="own", sound_track=1))

        world.build(world.plan(spec))

        pictures = [
            info
            for info in appended(world.log)
            if info["trackIndex"] == 1 and info.get("mediaType") != 2
        ]
        infos = {info["recordFrame"]: info for info in pictures}
        origin = world.timeline().GetStartFrame()
        assert infos[origin + 0].get("mediaType") == 1
        assert "mediaType" not in infos[origin + 24]

    def test_a1_holds_the_shot_around_the_insert_and_the_insert_in_the_gap(
        self, world: World
    ) -> None:
        spec = self.own(InsertSpec("i1", 6, 12, sound="own", sound_track=1))

        world.build(world.plan(spec))

        assert world.items("r1", "audio", 1) == [
            (0, 6, (0, 6)),
            (6, 18, (0, 12)),
            (18, 24, (18, 24)),
            (24, 60, (10, 46)),
        ]

    def test_the_pictures_on_v1_are_still_whole(self, world: World) -> None:
        spec = self.own(InsertSpec("i1", 6, 12, sound="own", sound_track=1))

        world.build(world.plan(spec))

        assert world.items("r1", "video", 1) == [(0, 24, (0, 24)), (24, 60, (10, 46))]

    def test_across_a_cut_both_shots_are_cut_and_each_piece_keeps_its_source_offset(
        self, world: World
    ) -> None:
        spec = self.own(InsertSpec("i1", 18, 12, sound="own", sound_track=1))

        world.build(world.plan(spec))

        assert world.items("r1", "audio", 1) == [
            (0, 18, (0, 18)),
            (18, 30, (0, 12)),
            (30, 60, (16, 46)),
        ]

    def test_an_insert_with_no_sound_of_its_own_leaves_a_silent_gap(self, world: World) -> None:
        spec = self.own(InsertSpec("i1", 6, 12, sound="own", has_sound=False))

        world.build(world.plan(spec))

        assert world.items("r1", "audio", 1) == [
            (0, 6, (0, 6)),
            (18, 24, (18, 24)),
            (24, 60, (10, 46)),
        ]

    def test_a_shot_without_sound_is_placed_as_before(self, world: World) -> None:
        spec = PlanSpec(
            shots=(ShotSpec("a", 24, sound=False), ShotSpec("b", 36)),
            inserts=(InsertSpec("i1", 6, 12, sound="own", sound_track=1),),
        )

        world.build(world.plan(spec))

        first = [i for i in appended(world.log) if i["trackIndex"] == 1 and i.get("mediaType") != 2]
        assert "mediaType" not in first[0]

    def test_of_two_overlapping_inserts_the_higher_one_has_the_overlap(self, world: World) -> None:
        spec = self.own(
            InsertSpec("i1", 6, 12, sound="own", sound_track=1),
            InsertSpec("i2", 12, 12, track=3, sound="own", sound_track=1),
        )

        world.build(world.plan(spec))

        assert world.items("r1", "audio", 1) == [
            (0, 6, (0, 6)),
            (6, 12, (0, 6)),
            (12, 24, (0, 12)),
            (24, 60, (10, 46)),
        ]

    def test_a_piece_that_lands_in_the_wrong_place_stops_the_build(self, world: World) -> None:
        files = world.plan(self.own(InsertSpec("i1", 6, 12, sound="own", sound_track=1)))
        world.on_items(shift_one_frame, "audio", 1)

        _, error = world.failing_build(files)

        assert "landed at frame" in str(error)

    def test_each_piece_is_counted(self, world: World) -> None:
        spec = self.own(InsertSpec("i1", 6, 12, sound="own", sound_track=1))

        builder = world.build(world.plan(spec))

        assert builder.progress.sound_pieces == 3


def switches(world: World) -> list[bool]:
    """Whether each item on A1 is switched on, by start."""
    return [item.GetClipEnabled() for item in world.timeline().GetItemListInTrack("audio", 1)]


class TestMutedTakes:
    MUTED = PlanSpec(shots=(ShotSpec("a", 24, muted=True), SHOTS[1]))

    def test_a_muted_take_has_its_picture_alone_and_its_sound_apart_switched_off(
        self, world: World
    ) -> None:
        world.build(world.plan(self.MUTED))

        pictures = [info for info in appended(world.log) if info.get("mediaType") != 2]
        assert [info.get("mediaType") for info in pictures] == [1, None]
        assert world.items("r1", "audio", 1) == [(0, 24, (0, 24)), (24, 60, (10, 46))]
        assert switches(world) == [False, True]

    def test_around_an_insert_that_plays_instead_the_muted_pieces_stay_off(
        self, world: World
    ) -> None:
        own = InsertSpec("i1", 6, 12, sound="own", sound_track=1)

        world.build(world.plan(PlanSpec(shots=self.MUTED.shots, inserts=(own,))))

        assert world.items("r1", "audio", 1) == [
            (0, 6, (0, 6)),
            (6, 18, (0, 12)),
            (18, 24, (18, 24)),
            (24, 60, (10, 46)),
        ]
        assert switches(world) == [False, True, False, True]

    @pytest.mark.parametrize(
        ("deaf", "answer"), [("refuse", "False"), ("ignore", "True")], ids=["refused", "ignored"]
    )
    def test_a_switch_that_does_not_read_back_off_stops_the_build(
        self, world: World, deaf: str, answer: str
    ) -> None:
        files = world.plan(self.MUTED)
        world.on_items(lambda item: getattr(item, deaf).add("Enabled"), "audio", 1)

        _, error = world.failing_build(files)

        assert isinstance(error, ResolveError)
        assert str(error) == (
            f"the sound of a at frame 0 was to be muted: Resolve answered {answer} to switching "
            "it off and reads it as enabled True"
        )

    @pytest.mark.parametrize("flag", [False, None], ids=["playing", "a plan before take_sound"])
    def test_a_take_that_is_not_muted_keeps_its_sound_with_its_picture(
        self, world: World, flag: bool | None
    ) -> None:
        world.build(world.plan(PlanSpec(shots=(ShotSpec("a", 24, muted=flag), SHOTS[1]))))

        assert all("mediaType" not in info for info in appended(world.log))
        assert switches(world) == [True, True]
