"""Placing a plan on the timeline: captions, pictures, stems and markers, and the progress kept."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conform_apply_docs import (
    FPS,
    FULL,
    CallLog,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
    answer_instead,
    change_answer,
    cut_one_frame,
    shift_one_frame,
)
from dvrkit.conform_build import (
    PICTURE_CHUNK,
    Progress,
)
from dvrkit.conform_values import Caption
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from resolve_fakes import FakeClip, FakePool, FakeTimeline

ORIGIN = 3600 * FPS
CAPTIONS = PlanSpec(shots=(ShotSpec("a", sound=False),), captions=(Caption("c1", 2, 20, "Hello"),))


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def append_kinds(log: CallLog) -> list[str]:
    """What each AppendToTimeline call carried: the caption file, pictures, or one stem."""
    kinds = []
    for (infos,) in log.arguments("AppendToTimeline"):
        first = infos[0]
        if isinstance(first, FakeClip):
            kinds.append("srt")
        else:
            kinds.append("stem" if first.get("mediaType") == 2 else "pictures")
    return kinds


def without_clip(info: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in info.items() if key != "mediaPoolItem"}


def stem_info(end: int, track: int, record: int) -> dict[str, int]:
    return {
        "startFrame": 0,
        "endFrame": end,
        "mediaType": 2,
        "trackIndex": track,
        "recordFrame": record,
    }


def stems_only(infos: list[Any]) -> bool:
    return isinstance(infos[0], dict) and infos[0].get("mediaType") == 2


def of_kind(kind: str) -> Callable[[str], bool]:
    return lambda track_kind, *_: track_kind == kind


def srt_exists(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    (world.folder / "plan.r1.srt").write_text("a file that was there before")


def srt_skipped(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.project.pool.unreadable.add(str(world.folder / "plan.r1.srt"))


def srt_not_subtitles(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_instead(
        monkeypatch, FakeClip, "GetClipProperty", "Video", when=lambda key: key == "Type"
    )


def no_subtitle_track(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_instead(monkeypatch, FakeTimeline, "AddTrack", False, when=of_kind("subtitle"))


def nothing_appended(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_instead(
        monkeypatch,
        FakePool,
        "AppendToTimeline",
        [],
        when=lambda infos: isinstance(infos[0], FakeClip),
    )


class TestCaptions:
    def test_the_caption_file_is_placed_before_the_pictures_and_the_stems(
        self, world: World
    ) -> None:
        builder = world.build(world.plan(FULL))
        assert append_kinds(world.log) == ["srt", "pictures", "stem", "stem"]
        assert builder.progress.captions is True

    def test_the_caption_file_holds_one_cue_per_caption_at_the_plan_rate(
        self, world: World
    ) -> None:
        world.build(world.plan(FULL))
        assert (world.folder / "plan.r1.srt").read_text() == (
            "1\n00:00:00,083 --> 00:00:00,833\nHello\n\n2\n00:00:01,667 --> 00:00:02,500\nAgain\n"
        )

    def test_the_file_is_imported_by_its_path_and_its_cues_land_on_the_subtitle_track(
        self, world: World
    ) -> None:
        world.build(world.plan(FULL))
        assert world.log.arguments("ImportMedia")[-1] == ([str(world.folder / "plan.r1.srt")],)
        assert [(start, end) for start, end, _ in world.items("r1", "subtitle", 1)] == [
            (2, 20),
            (40, 60),
        ]

    def test_a_plan_without_captions_writes_no_file_and_adds_no_subtitle_track(
        self, world: World
    ) -> None:
        world.build(world.plan())
        assert not (world.folder / "plan.r1.srt").exists()
        assert world.timeline().GetTrackCount("subtitle") == 0

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param(lambda clips: None, id="no-list"),
            pytest.param(lambda clips: [*clips, *clips], id="two-clips"),
            pytest.param(lambda clips: [None], id="a-none"),
        ],
    )
    def test_an_answer_that_is_not_exactly_one_caption_file_is_a_warning(
        self, world: World, monkeypatch: pytest.MonkeyPatch, change: Callable[[Any], object]
    ) -> None:
        change_answer(
            monkeypatch,
            FakePool,
            "ImportMedia",
            change,
            when=lambda paths: paths[0].endswith(".srt"),
        )
        builder = world.build(world.plan(CAPTIONS))
        (found,) = builder.progress.findings
        assert (
            found.message == "the captions were not placed: Resolve did not import the caption file"
        )

    def test_a_caption_text_the_srt_cannot_hold_is_a_warning_and_the_pictures_stand(
        self, world: World
    ) -> None:
        shots = (ShotSpec("a", sound=False),)
        spec = PlanSpec(shots=shots, captions=(Caption("c1", 2, 20, "a --> b"),))
        builder = world.build(world.plan(spec))
        (found,) = builder.progress.findings
        assert (found.code, builder.progress.pictures) == ("captions_not_placed", 1)
        assert "holds '-->'" in found.message

    @pytest.mark.parametrize(
        ("damage", "reason"),
        [
            pytest.param(srt_exists, r"\[Errno 17\] File exists", id="file-exists"),
            pytest.param(srt_skipped, "Resolve did not import the caption file$", id="skipped"),
            pytest.param(
                srt_not_subtitles,
                "Resolve did not take the caption file for subtitles$",
                id="not-subtitles",
            ),
            pytest.param(
                no_subtitle_track, "Resolve refused to add the subtitle track$", id="no-track"
            ),
            pytest.param(nothing_appended, "Resolve placed no caption$", id="nothing-placed"),
        ],
    )
    def test_captions_that_cannot_be_placed_are_a_warning_and_the_pictures_stand(
        self,
        world: World,
        monkeypatch: pytest.MonkeyPatch,
        damage: Callable[[World, pytest.MonkeyPatch], None],
        reason: str,
    ) -> None:
        files = world.plan(CAPTIONS)
        damage(world, monkeypatch)
        builder = world.build(files)
        (found,) = builder.progress.findings
        assert (found.level, found.code, found.path) == ("warn", "captions_not_placed", "/captions")
        assert re.search(rf"^the captions were not placed: .*{reason}", found.message)
        assert builder.progress.captions is False
        assert builder.progress.pictures == 1


class TestPictures:
    def test_pictures_land_at_their_plan_frames_with_their_source_ranges(
        self, world: World
    ) -> None:
        world.build(world.plan(FULL))
        assert world.items("r1", "video", 1) == [(0, 24, (0, 24)), (36, 72, (10, 46))]
        timeline = world.timeline()
        assert [item.clip for item in timeline.GetItemListInTrack("video", 1)] == [
            "a.mov",
            "b.mov",
        ]

    def test_each_picture_is_asked_for_on_track_one_at_an_absolute_frame_with_its_own_sound(
        self, world: World
    ) -> None:
        world.build(world.plan(PlanSpec(shots=FULL.shots)))
        (infos,) = world.log.arguments("AppendToTimeline")[0]
        assert [without_clip(info) for info in infos] == [
            {"startFrame": 0, "endFrame": 24, "recordFrame": ORIGIN, "trackIndex": 1},
            {"startFrame": 10, "endFrame": 46, "recordFrame": ORIGIN + 36, "trackIndex": 1},
        ]

    def test_the_sound_of_a_picture_lands_with_it_and_a_silent_one_has_none(
        self, world: World
    ) -> None:
        spec = PlanSpec(shots=(ShotSpec("a", 24), ShotSpec("b", 12, sound=False)))
        world.build(world.plan(spec))
        assert world.items("r1", "audio", 1) == [(0, 24, (0, 24))]

    def test_pictures_are_appended_in_chunks_of_fifty(self, world: World) -> None:
        shots = tuple(ShotSpec(f"s{number:03d}", 2) for number in range(120))
        world.build(world.plan(PlanSpec(shots=shots)))
        sizes = [len(infos) for (infos,) in world.log.arguments("AppendToTimeline")]
        assert sizes == [PICTURE_CHUNK, PICTURE_CHUNK, 20]
        assert len(world.items("r1", "video", 1)) == 120

    def test_a_chunk_that_fails_leaves_the_pictures_of_the_earlier_ones_counted(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        shots = tuple(ShotSpec(f"s{number:03d}", 2) for number in range(120))
        files = world.plan(PlanSpec(shots=shots))
        answer_instead(monkeypatch, FakePool, "AppendToTimeline", [], when=lambda i: len(i) == 20)
        builder, error = world.failing_build(files)
        assert builder.progress.pictures == 2 * PICTURE_CHUNK
        assert re.search(r"placed 0 of 20 pictures from shot s100 \(chunk 3\)", str(error))

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param(lambda items: items[:-1], id="short"),
            pytest.param(lambda items: [*items[:-1], None], id="with-a-none"),
            pytest.param(lambda items: None, id="no-list"),
        ],
    )
    def test_an_answer_that_misses_a_picture_stops_the_build_and_names_where(
        self, world: World, monkeypatch: pytest.MonkeyPatch, change: Callable[[Any], object]
    ) -> None:
        change_answer(monkeypatch, FakePool, "AppendToTimeline", change)
        builder, error = world.failing_build(world.plan())
        assert re.search(
            r"Resolve placed \d of 2 pictures from shot a \(chunk 1\); a short", str(error)
        )
        assert "timeline-append-errored-chunk-lost-on-save" in str(error)
        assert builder.progress.pictures == 0


class TestStems:
    def test_each_stem_is_appended_alone_on_its_track_as_sound_only(self, world: World) -> None:
        world.build(world.plan(PlanSpec(shots=FULL.shots, stems=FULL.stems)))
        stems = world.log.arguments("AppendToTimeline")[1:]
        assert [without_clip(info) for (infos,) in stems for info in infos] == [
            stem_info(30, 2, ORIGIN + 5),
            stem_info(72, 3, ORIGIN),
        ]

    def test_stems_land_on_their_tracks_at_the_plan_frames(self, world: World) -> None:
        world.build(world.plan(FULL))
        assert world.items("r1", "audio", 2) == [(5, 35, (0, 30))]
        assert world.items("r1", "audio", 3) == [(0, 72, (0, 72))]

    def test_gains_are_set_including_a_gain_of_zero_and_counted(self, world: World) -> None:
        builder = world.build(world.plan(FULL))
        assert world.log.arguments("SetProperties") == [
            ({"AudioVolume": 0.0},),
            ({"AudioVolume": -14.0},),
        ]
        assert builder.progress.stems == 2

    def test_a_stem_without_a_gain_keeps_the_volume_it_came_with(self, world: World) -> None:
        spec = PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24),))
        world.build(world.plan(spec))
        assert "SetProperties" not in world.log.names

    @pytest.mark.parametrize(
        ("change", "landed"),
        [(shift_one_frame, "frame 6 for 30 frames"), (cut_one_frame, "frame 5 for 29 frames")],
        ids=["shifted", "shortened"],
    )
    def test_a_stem_that_lands_elsewhere_stops_the_build_with_the_range_unit_as_the_reason(
        self, world: World, change: Callable[[Any], None], landed: str
    ) -> None:
        world.on_items(change, "audio", 2)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error).startswith(f"stem v landed at {landed}, the plan says frame 5 for 30 (")
        assert "timeline-append-audio-range-unit" in str(error)

    def test_a_stem_that_plays_another_part_of_its_file_stops_the_build(self, world: World) -> None:
        def read_two_frames_on(item: Any) -> None:  # noqa: ANN401
            item.source = (item.source[0] + 2, item.source[1] + 2)

        world.on_items(read_two_frames_on, "audio", 2)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == "stem v plays its file from frame 2, the plan says 0"

    @pytest.mark.parametrize(
        ("change", "count"),
        [
            pytest.param(lambda items: [], 0, id="none"),
            pytest.param(lambda items: [*items, *items], 2, id="two"),
            pytest.param(lambda items: [None], 1, id="a-none"),
            pytest.param(lambda items: None, 0, id="no-list"),
        ],
    )
    def test_an_answer_that_is_not_exactly_one_item_stops_the_build(
        self,
        world: World,
        monkeypatch: pytest.MonkeyPatch,
        change: Callable[[Any], object],
        count: int,
    ) -> None:
        change_answer(monkeypatch, FakePool, "AppendToTimeline", change, when=stems_only)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == f"Resolve placed {count} item(s) for stem v"

    @pytest.mark.parametrize(
        ("mode", "message"),
        [
            ("refuse", "Resolve refused to set the volume of stem m"),
            ("ignore", "stem m: volume -14.0 dB was not taken, the item reads 0.0"),
        ],
    )
    def test_a_gain_resolve_does_not_take_stops_the_build(
        self, world: World, mode: str, message: str
    ) -> None:
        world.on_items(lambda item: getattr(item, mode).add("AudioVolume"), "audio", 3)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == message
        assert isinstance(error, ResolveError)


class TestMarkers:
    def test_markers_are_added_with_frame_colour_name_note_and_length(self, world: World) -> None:
        builder = world.build(world.plan(FULL))
        assert world.log.arguments("AddMarker") == [
            (0, "Yellow", "TEXT title", "HARBOUR", 12),
            (30, "Blue", "beat", "", 1),
        ]
        assert builder.progress.markers == [0, 1]

    def test_a_refused_marker_is_a_warning_and_the_others_go_on(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(
            monkeypatch, FakeTimeline, "AddMarker", False, when=lambda frame, *_: frame == 0
        )
        builder = world.build(world.plan(FULL))
        assert builder.progress.markers == [1]
        assert builder.progress.refused_markers == 1
        assert builder.progress.findings == [
            Finding("warn", "marker_refused", "/markers/0", "Resolve refused the marker at frame 0")
        ]


class TestProgress:
    def test_a_new_progress_has_done_nothing(self) -> None:
        assert Progress() == Progress(None, None, 0, 0, 0, 0, 0, False, [], 0, [])

    def test_two_progress_records_do_not_share_their_lists(self) -> None:
        first, second = Progress(), Progress()
        first.markers.append(1)
        first.findings.append(Finding("warn", "x", "", "m"))
        assert (second.markers, second.findings) == ([], [])
