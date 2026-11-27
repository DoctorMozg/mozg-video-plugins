"""The retype plan: what each rebuilt audio track holds, where it goes, what the move does to its
level, and every clip that cannot be moved."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.audio_items import Fades
from dvrkit.track_retype import (
    ItemReading,
    MovedItem,
    RetypePlan,
    TrackMove,
    level_change,
    plan_retype,
)
from resolve_fakes import FakeClip, FakeItem, FakeTimeline, as_api, project_at
from resolve_fakes.timeline import VideoFile

VOICE, SONG, ROOM = "/media/voice.wav", "/media/song.wav", "/media/room.wav"
CHANNELS = {VOICE: 1, SONG: 2, ROOM: 4}


def timeline() -> FakeTimeline:
    """A1 stereo, A2 mono with a voice at frame 0, A3 stereo with a song at frame 24."""
    project = project_at(24)
    for path in (VOICE, SONG, ROOM):
        name = path.rsplit("/", 1)[1]
        project.pool.root.clips.append(FakeClip(name, 1000, path))
    made = project.pool.CreateEmptyTimeline("cut")
    made.AddTrack("audio", "mono")
    made.AddTrack("audio", "stereo")
    place(made, 2, 0, 96, "voice.wav")
    place(made, 3, 24, 240, "song.wav")
    return made


def place(made: FakeTimeline, track: int, start: int, length: int, name: str) -> FakeItem:
    first = made.GetStartFrame() + start
    item = FakeItem(made, "audio", track, first, first + length, (0, length), name)
    made.add(item)
    return item


def item_at(made: FakeTimeline, track: int) -> FakeItem:
    (found,) = made.GetItemListInTrack("audio", track)
    return found


def planned(made: FakeTimeline, **asked: str) -> RetypePlan:
    wanted = {int(track.removeprefix("A")): layout for track, layout in asked.items()}
    return plan_retype(as_api(made), wanted, CHANNELS.get)


class TestLevelChange:
    @pytest.mark.parametrize(
        ("channels", "before", "after", "said"),
        [
            (1, "mono", "stereo", "+3 dB a side, run dvr-mix plan again"),
            (1, "stereo", "mono", "-3 dB a side, run dvr-mix plan again"),
            (
                2,
                "mono",
                "stereo",
                "plays both its channels where it played the first 3 dB down, run dvr-mix plan "
                "again",
            ),
            (
                2,
                "stereo",
                "mono",
                "plays its first channel only, 3 dB down on each side, run dvr-mix plan again",
            ),
            (1, "stereo", "stereo", "no level change"),
        ],
        ids=["mono-clip-up", "mono-clip-down", "stereo-clip-up", "stereo-clip-down", "kept"],
    )
    def test_the_mix_model_laws(self, channels: int, before: str, after: str, said: str) -> None:
        assert level_change(channels, before, after) == said  # type: ignore[arg-type]

    def test_a_clip_of_more_channels_than_two_has_no_known_change(self) -> None:
        assert level_change(4, "mono", "stereo") == (
            "a clip of 4 channels plays its first only, at a level not measured: "
            "run dvr-mix plan again"
        )

    def test_a_file_of_unknown_channels_has_no_known_change(self) -> None:
        assert level_change(None, "mono", "stereo").startswith("the channel count of its file")


class TestPlan:
    def test_a_mono_voice_moved_to_a_stereo_track_is_named_3_db_up(self) -> None:
        plan = planned(timeline(), A2="stereo")

        (voice, song) = plan.items
        assert (voice.item.label, voice.to_label, voice.level) == (
            "A2@0",
            "A4@0",
            "+3 dB a side, run dvr-mix plan again",
        )
        assert (song.item.label, song.to_label, song.level) == ("A3@24", "A5@24", "no level change")

    def test_every_track_from_the_lowest_asked_up_is_rebuilt_after_the_last(self) -> None:
        plan = planned(timeline(), A2="stereo")

        assert plan.tracks == (
            TrackMove(2, 4, "mono", "stereo"),
            TrackMove(3, 5, "stereo", "stereo"),
        )
        assert plan.remove == (2, 3)
        assert plan.ready

    def test_a_track_asked_alone_at_the_top_moves_alone(self) -> None:
        plan = planned(timeline(), A3="mono")

        assert plan.tracks == (TrackMove(3, 4, "stereo", "mono"),)
        (song,) = plan.items
        assert song.level.startswith("plays its first channel only")

    def test_the_reading_carries_what_a_copy_needs(self) -> None:
        made = timeline()
        voice = item_at(made, 2)
        voice.props.update({"AudioVolume": -4.0, "AudioPan": -50.0, "AudioPitchCents": 0.0})
        voice.fades = {"FadeIn": 6.0, "FadeOut": 0.0}  # type: ignore[dict-item]
        voice.source = (24, 120)
        voice.enabled = False

        plan = planned(made, A2="stereo")

        assert plan.items[0] == MovedItem(
            ItemReading(
                track=2,
                start=0,
                length=96,
                source_start=24,
                source_end=120,
                name="voice.wav",
                path=VOICE,
                channels=1,
                enabled=False,
                fades=Fades(6, 0),
                keys={"AudioVolume": -4.0, "AudioPan": -50.0},
            ),
            4,
            "+3 dB a side, run dvr-mix plan again",
        )

    def test_what_no_call_can_read_is_named_as_not_carried(self) -> None:
        (note,) = planned(timeline(), A2="stereo").notes

        assert "volume keyframes, track faders, track pan, track FX" in note


class TestRefusals:
    def refusals(self, made: FakeTimeline, **asked: str) -> tuple[str, ...]:
        plan = planned(made, **asked)
        assert not plan.ready
        return plan.refusals

    def test_a_clip_linked_to_its_picture(self) -> None:
        made = timeline()
        picture = FakeItem(made, "video", 1, 86400, 86496, (0, 96), "voice.wav")
        made.add(picture)
        made.SetClipsLinked([picture, item_at(made, 2)], True)

        assert self.refusals(made, A2="stereo") == (
            "A2@0 is linked to 1 other item(s); moving it apart from them is UNTESTED",
        )

    def test_the_sound_of_a_take_placed_with_its_picture(self, tmp_path: Path) -> None:
        made = timeline()
        take = tmp_path / "take.mov"
        take.write_bytes(b"take")
        made.project.pool.files[str(take)] = VideoFile(frames=48, fps=24)
        made.project.pool.measured_placement = True
        (clip,) = made.project.pool.ImportMedia([str(take)])
        info = {"mediaPoolItem": clip, "startFrame": 0, "endFrame": 48, "recordFrame": 86400}
        made.project.pool.AppendToTimeline([info])

        (refusal,) = self.refusals(made, A1="mono")
        assert refusal.startswith("A1@0 is linked to 1 other item(s)")
        assert "GetLinkedItems of an item linked to another" in item_at(made, 1).untested

    def test_a_retimed_clip(self) -> None:
        made = timeline()
        item_at(made, 3).speed = 50.0

        assert self.refusals(made, A2="stereo") == (
            "A3@24 plays at 50.0 percent speed, and a re-append plays at 100",
        )

    def test_a_channel_mapping_the_pool_clip_does_not_have(self) -> None:
        made = timeline()
        mapping = '{"track_mapping": {"1": {"channel_idx": [2], "type": "mono"}}}'
        assert item_at(made, 2).SetSourceAudioChannelMapping(mapping)

        (refusal,) = self.refusals(made, A2="stereo")
        assert refusal.startswith("A2@0 has a channel mapping of its own")

    def test_the_same_mapping_set_on_both_passes(self) -> None:
        made = timeline()
        mapping = '{"track_mapping": {"1": {"channel_idx": [2], "type": "mono"}}}'
        assert item_at(made, 2).GetMediaPoolItem().SetAudioMapping(mapping)  # type: ignore[union-attr]
        assert item_at(made, 2).SetSourceAudioChannelMapping(mapping.replace(": ", ":"))

        assert planned(made, A2="stereo").ready

    def test_a_clip_without_a_pool_clip(self) -> None:
        made = timeline()
        place(made, 2, 200, 24, "gone.wav")

        assert self.refusals(made, A2="stereo") == (
            "A2@200 names no pool clip, so it cannot be appended again",
        )

    def test_a_fade_of_part_of_a_frame(self) -> None:
        made = timeline()
        item_at(made, 2).fades = {"FadeIn": 2.5, "FadeOut": 0.0}  # type: ignore[dict-item]

        (refusal,) = self.refusals(made, A2="stereo")
        assert refusal == (
            "A2@0 reads fades of 2.5 in and 0.0 out, which cannot be written again in whole frames"
        )

    def test_a_crossfade_on_a_rebuilt_track(self, monkeypatch: pytest.MonkeyPatch) -> None:
        made = timeline()
        listed = made.GetItemListInTrack
        fade = FakeItem(made, "transition", 3, 86500, 86512, (0, 0), "Cross Fade +3 dB")

        def with_fade(kind: str, index: int) -> list[FakeItem]:
            return [*listed(kind, index), *([fade] if (kind, index) == ("audio", 3) else [])]

        monkeypatch.setattr(made, "GetItemListInTrack", with_fade)

        assert self.refusals(made, A2="stereo") == (
            "A3 holds 1 transition(s), which a rebuild of it would lose",
        )

    def test_a_track_of_another_layout_above(self) -> None:
        made = timeline()
        made.audio_subtypes[3] = "5.1"

        assert self.refusals(made, A2="stereo") == (
            "A3 reads '5.1'; only mono and stereo tracks are rebuilt",
        )

    def test_a_track_that_already_reads_the_layout(self) -> None:
        assert self.refusals(timeline(), A2="mono") == ("A2 already reads mono",)

    def test_a_track_the_timeline_lacks(self) -> None:
        assert self.refusals(timeline(), A2="stereo", A9="mono") == (
            "the timeline has 3 audio tracks, no A9",
        )

    def test_every_refusal_is_listed_not_only_the_first(self) -> None:
        made = timeline()
        item_at(made, 2).speed = 200.0
        item_at(made, 3).speed = 50.0

        assert len(self.refusals(made, A2="stereo")) == 2


class TestAsked:
    @pytest.mark.parametrize(
        ("asked", "message"),
        [
            ({}, "at least one audio track"),
            ({0: "stereo"}, "an audio track number"),
            ({2: "5.1"}, "A2 can be made mono or stereo, not '5.1'"),
        ],
        ids=["nothing", "track-0", "another-layout"],
    )
    def test_what_cannot_be_asked(self, asked: dict[int, str], message: str) -> None:
        with pytest.raises(ValueError, match=message):
            plan_retype(as_api(timeline()), asked, CHANNELS.get)
