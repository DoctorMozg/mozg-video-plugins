"""Clips are found by where they start, and transitions are never mistaken for them; the plan's
items are found by the place it gives them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal

import pytest
from conform_docs import Rig, film, missing_shot, video_facts
from dvrkit.errors import ResolveError
from dvrkit.track_items import (
    ItemKey,
    clip_at,
    clips_on,
    items_in_track,
    placed_items,
    planned_items,
    whole,
)
from resolve_fakes import FakeItem, FakeProject, FakeTimeline, as_api, project_at

if TYPE_CHECKING:
    from dvrkit.conform_model import ConformPlan


def place(timeline: FakeTimeline, kind: str, track: int, start: int, end: int) -> FakeItem:
    item = FakeItem(timeline, kind, track, start, end, (0, end - start), f"{kind}{start}")
    timeline.add(item)
    return item


class AskedTimeline:
    """Answers every track with no items and remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, int]] = []

    def GetItemListInTrack(self, kind: str, track: int) -> list[object]:
        self.asked.append((kind, track))
        return []


@pytest.fixture
def timeline() -> FakeTimeline:
    return FakeProject("p").pool.CreateEmptyTimeline("lookup")


@pytest.fixture
def start(timeline: FakeTimeline) -> int:
    return timeline.GetStartFrame()


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def labels(plan: ConformPlan) -> list[str]:
    return [item.key.label for item in planned_items(plan)]


class TestItemsInTrack:
    def test_transitions_are_kept_and_the_items_come_in_the_order_they_start(
        self, timeline: FakeTimeline, start: int
    ) -> None:
        second = place(timeline, "video", 1, start + 40, start + 90)
        cross = place(timeline, "transition", 1, start + 35, start + 45)
        first = place(timeline, "video", 1, start, start + 40)
        assert items_in_track(as_api(timeline), "video", 1) == [
            as_api(first),
            as_api(cross),
            as_api(second),
        ]

    @pytest.mark.parametrize(("kind", "track"), [("video", 5), ("audio", 9), ("video", 0)])
    def test_a_track_that_does_not_exist_is_an_empty_list_not_none(
        self, timeline: FakeTimeline, kind: Literal["video", "audio"], track: int
    ) -> None:
        assert timeline.GetItemListInTrack(kind, track) is None
        assert items_in_track(as_api(timeline), kind, track) == []

    @pytest.mark.parametrize("kind", ["video", "audio", "subtitle"])
    def test_each_track_type_resolve_has_reaches_resolve_unchanged(self, kind: str) -> None:
        asked = AskedTimeline()
        assert items_in_track(as_api(asked), kind, 2) == []  # type: ignore[arg-type]
        assert asked.asked == [(kind, 2)]

    @pytest.mark.parametrize("kind", ["Video", "", "picture"])
    def test_a_track_type_resolve_does_not_have_is_refused(
        self, timeline: FakeTimeline, kind: str
    ) -> None:
        with pytest.raises(ValueError, match="track type must be one of video, audio, subtitle"):
            items_in_track(as_api(timeline), kind, 1)  # type: ignore[arg-type]


class TestClipsOn:
    def test_a_track_that_does_not_exist_has_no_clips(self, timeline: FakeTimeline) -> None:
        assert clips_on(as_api(timeline), "video", 3) == []

    def test_transitions_are_left_out(self, timeline: FakeTimeline, start: int) -> None:
        first = place(timeline, "video", 1, start, start + 40)
        place(timeline, "transition", 1, start + 35, start + 45)
        second = place(timeline, "video", 1, start + 40, start + 90)
        assert clips_on(as_api(timeline), "video", 1) == [as_api(first), as_api(second)]

    def test_an_empty_track_has_no_clips(self, timeline: FakeTimeline) -> None:
        assert clips_on(as_api(timeline), "video", 1) == []

    def test_only_the_asked_track_is_listed(self, timeline: FakeTimeline, start: int) -> None:
        timeline.AddTrack("video")
        place(timeline, "video", 2, start, start + 10)
        assert clips_on(as_api(timeline), "video", 1) == []


class TestClipAt:
    def test_the_frame_is_counted_from_the_start_of_the_timeline(
        self, timeline: FakeTimeline, start: int
    ) -> None:
        place(timeline, "video", 1, start, start + 48)
        later = place(timeline, "video", 1, start + 48, start + 102)
        assert clip_at(as_api(timeline), "video", 1, 48) is as_api(later)

    def test_the_start_follows_the_frame_rate_of_the_timeline(self) -> None:
        timeline = project_at(24.0).pool.CreateEmptyTimeline("t")
        clip = place(timeline, "video", 1, 86400 + 24, 86400 + 48)
        assert clip_at(as_api(timeline), "video", 1, 24) is as_api(clip)

    def test_a_transition_starting_on_the_same_frame_is_skipped(
        self, timeline: FakeTimeline, start: int
    ) -> None:
        place(timeline, "transition", 1, start + 48, start + 54)
        clip = place(timeline, "video", 1, start + 48, start + 100)
        assert clip_at(as_api(timeline), "video", 1, 48) is as_api(clip)

    def test_a_frame_inside_a_clip_is_not_where_it_starts(
        self, timeline: FakeTimeline, start: int
    ) -> None:
        place(timeline, "video", 1, start, start + 48)
        with pytest.raises(ResolveError, match="no video item on track 1 at frame 10"):
            clip_at(as_api(timeline), "video", 1, 10)

    def test_audio_and_video_are_told_apart(self, timeline: FakeTimeline, start: int) -> None:
        place(timeline, "audio", 1, start, start + 48)
        with pytest.raises(ResolveError, match="no video item"):
            clip_at(as_api(timeline), "video", 1, 0)


class TestWhole:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (24, 24),
            (24.0, 24),
            (0, 0),
            (24.5, None),
            (None, None),
            ("24", None),
            (True, None),
            (float("nan"), None),
            (float("inf"), None),
        ],
    )
    def test_a_frame_is_whole_or_it_is_nothing(self, value: object, expected: int | None) -> None:
        assert whole(value) == expected


class TestItemKey:
    @pytest.mark.parametrize(("kind", "label"), [("video", "V2@24:i01"), ("audio", "A2@24:i01")])
    def test_the_label_names_the_track_the_first_frame_and_the_owner(
        self, kind: Literal["video", "audio"], label: str
    ) -> None:
        assert ItemKey(kind, 2, 24, "i01").label == label

    @pytest.mark.parametrize(
        ("fields", "refused"),
        [
            (("subtitle", 1, 0, "a"), "kind must be one of video, audio, got 'subtitle'"),
            (("video", 0, 0, "a"), "track must be a whole number, 1 or more"),
            (("video", 1, -1, "a"), "start_frame must be a whole number, 0 or more"),
            (("audio", 1, 0, ""), "owner must be a non-empty text"),
        ],
    )
    def test_a_place_no_timeline_has_is_refused(
        self, fields: tuple[str, int, int, str], refused: str
    ) -> None:
        with pytest.raises(ValueError, match=refused):
            ItemKey(*fields)  # type: ignore[arg-type]


class TestPlannedItems:
    def test_each_picture_and_its_sound_are_keyed_by_track_start_and_shot(self, rig: Rig) -> None:
        items = planned_items(film(rig))

        assert [
            (item.key.label, item.role, item.media_key, item.source_in, item.frames)
            for item in items
        ] == [
            ("A1@0:a", "sound", "shot:a", 0, 96),
            ("A1@96:b", "sound", "shot:b", 0, 96),
            ("V1@0:a", "picture", "shot:a", 0, 96),
            ("V1@96:b", "picture", "shot:b", 0, 96),
        ]

    def test_a_gap_and_a_take_without_sound_place_only_what_they_have(self, rig: Rig) -> None:
        silent = rig.ok_shot("a", 1, clip=video_facts(rig.path("a.mov"), sound=False))

        assert labels(film(rig, shots=[silent, missing_shot("b", 2)])) == ["V1@0:a"]

    def test_an_insert_playing_its_own_sound_splits_the_sound_under_it(self, rig: Rig) -> None:
        over = rig.ok_insert("i", 3, "a", 2, insert_sound="own")
        plan = film(rig, shots=[rig.ok_shot("a", 1), rig.ok_shot("b", 2), over])

        found = [
            (item.key.label, item.role, item.source_in, item.frames) for item in planned_items(plan)
        ]

        assert found == [
            ("A1@0:a", "sound", 0, 48),
            ("A1@48:i", "sound", 0, 24),
            ("A1@72:a", "sound", 72, 24),
            ("A1@96:b", "sound", 0, 96),
            ("V1@0:a", "picture", 0, 96),
            ("V1@96:b", "picture", 0, 96),
            ("V2@48:i", "insert", 0, 24),
        ]

    def test_an_added_sound_lies_on_its_lane_and_a_stem_on_its_track(self, rig: Rig) -> None:
        over = rig.ok_insert("j", 3, "b", 1, insert_sound="add")
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2), over]
        plan = film(rig, [rig.ok_stem("m1", kind="music")], shots=shots)

        above = {item.key.label: item.role for item in planned_items(plan) if item.key.track > 1}

        assert above == {"A2@0:m1": "stem", "A3@120:j": "lane", "V2@120:j": "insert"}

    def test_the_sound_of_a_take_switched_off_is_marked_muted(self, rig: Rig) -> None:
        muted = [
            (item.key.label, item.muted) for item in planned_items(film(rig, take_sound="none"))
        ]

        assert muted == [("A1@0:a", True), ("A1@96:b", True), ("V1@0:a", False), ("V1@96:b", False)]


class TestPlacedItems:
    def test_the_clip_at_each_planned_place_is_found_and_a_missing_one_left_out(
        self, rig: Rig, timeline: FakeTimeline, start: int
    ) -> None:
        first = place(timeline, "video", 1, start, start + 96)
        sound = place(timeline, "audio", 1, start, start + 96)
        second = place(timeline, "video", 1, start + 96, start + 192)
        place(timeline, "video", 1, start + 192, start + 200)

        found = placed_items(as_api(timeline), film(rig))

        assert [(each.planned.key.label, each.planned.role, each.clip) for each in found] == [
            ("A1@0:a", "sound", as_api(sound)),
            ("V1@0:a", "picture", as_api(first)),
            ("V1@96:b", "picture", as_api(second)),
        ]

    def test_a_transition_where_a_clip_should_start_is_not_taken_for_it(
        self, rig: Rig, timeline: FakeTimeline, start: int
    ) -> None:
        place(timeline, "video", 1, start, start + 96)
        place(timeline, "transition", 1, start + 96, start + 100)

        found = placed_items(as_api(timeline), film(rig))

        assert [each.planned.key.label for each in found] == ["V1@0:a"]

    def test_places_are_counted_from_the_start_of_the_timeline(
        self, rig: Rig, timeline: FakeTimeline, start: int
    ) -> None:
        place(timeline, "video", 1, 0, 96)
        place(timeline, "video", 1, 96, 192)

        assert (start > 192, placed_items(as_api(timeline), film(rig))) == (True, ())
