"""The audio audit holds each track's layout against the channel count of its sound."""

from __future__ import annotations

import pytest
from dvrkit.audio_items import ExpectedItem, ExpectedTrack, audio_problems
from resolve_fakes import FakeTimeline, as_api, project_at

MUSIC = "A2 (music)"


@pytest.fixture
def timeline() -> FakeTimeline:
    """A1 as a new timeline has it (stereo), A2 added without a subtype (mono), A3 stereo."""
    made = project_at(24.0).pool.CreateEmptyTimeline("layouts")
    made.AddTrack("audio")
    made.AddTrack("audio", "stereo")
    return made


def problems(timeline: FakeTimeline, track: ExpectedTrack) -> list[str]:
    return audio_problems(as_api(timeline), timeline.GetStartFrame(), [track])


class TestLayouts:
    @pytest.mark.parametrize(
        ("index", "channels"),
        [(1, 2), (1, 1), (2, 1), (3, 2), (3, 1)],
        ids=["stereo on stereo", "mono on stereo a1", "mono on mono", "stereo on a3", "mono on a3"],
    )
    def test_a_layout_that_holds_the_channels_of_its_sound_passes(
        self, timeline: FakeTimeline, index: int, channels: int
    ) -> None:
        assert problems(timeline, ExpectedTrack(index, "bed", (), channels)) == []

    @pytest.mark.parametrize("channels", [2, 6])
    def test_sound_of_more_channels_than_its_track_holds_plays_folded(
        self, timeline: FakeTimeline, channels: int
    ) -> None:
        assert problems(timeline, ExpectedTrack(2, MUSIC, (), channels)) == [
            f"{MUSIC} is mono, so its sound of {channels} channels plays folded"
        ]

    @pytest.mark.parametrize(
        ("read", "shown"), [("5.1", "'5.1'"), ("adaptive_2", "'adaptive_2'"), (None, "None")]
    )
    def test_a_layout_neither_mono_nor_stereo_is_named(
        self, timeline: FakeTimeline, read: object, shown: str
    ) -> None:
        timeline.audio_subtypes[2] = read  # type: ignore[assignment]
        assert problems(timeline, ExpectedTrack(2, MUSIC, (), 1)) == [
            f"{MUSIC} reads {shown} as its layout, where mono or stereo was expected"
        ]

    def test_the_layout_is_read_in_any_case(self, timeline: FakeTimeline) -> None:
        timeline.audio_subtypes[2] = "Stereo"
        assert problems(timeline, ExpectedTrack(2, MUSIC, (), 2)) == []

    def test_a_track_without_a_channel_count_has_its_layout_left_unread(
        self, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delattr(FakeTimeline, "GetTrackSubType")
        assert problems(timeline, ExpectedTrack(2, MUSIC, ())) == []

    def test_a_folded_track_also_names_the_items_that_differ(self, timeline: FakeTimeline) -> None:
        assert problems(timeline, ExpectedTrack(2, MUSIC, (ExpectedItem(0),), 2)) == [
            f"{MUSIC} is mono, so its sound of 2 channels plays folded",
            f"{MUSIC} items differ from the plan",
        ]


class TestExpectedChannels:
    @pytest.mark.parametrize("channels", [0, -2, 1.5, "2"])
    def test_a_channel_count_that_is_no_whole_number_of_one_or_more_is_refused(
        self, channels: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^ExpectedTrack\.channels must be a whole number"):
            ExpectedTrack(1, "x", (), channels)  # type: ignore[arg-type]

    def test_the_channel_count_is_optional(self) -> None:
        assert ExpectedTrack(1, "x", ()).channels is None
