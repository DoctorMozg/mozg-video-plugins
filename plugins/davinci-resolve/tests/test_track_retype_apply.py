"""The retype on a copy: rebuilt tracks that read their layout, clips at the same starts with
their volume, pan and fades read back, the old clips switched off, and the original untouched."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from conftest import Studio
from dvrkit.audio_items import Fades
from dvrkit.track_retype_apply import (
    MAPPING_NOTE,
    UNEQUAL_FADES,
    RetypeApplier,
    RetypeFailed,
    RetypeRefused,
    RetypeRequest,
    RetypeResult,
)
from resolve_fakes import FakeClip, FakeItem, FakeManager, FakeTimeline
from resolve_fakes.pool import FakePool
from resolve_fakes.timeline import VideoFile

VOICE, SONG = "/media/voice.wav", "/media/song.wav"
CHANNELS = {VOICE: 1, SONG: 2}
NOW = 1_762_300_000.0


@pytest.fixture
def studio(make_studio: Callable[..., Studio]) -> Studio:
    """A 24 fps project whose timeline "cut" has A2 mono with a voice at frame 0 (fades 6/0,
    -4 dB, panned left) and A3 stereo with a song at frame 24."""
    made = make_studio(24.0)
    pool = made.project.pool
    for path in (VOICE, SONG):
        pool.root.clips.append(FakeClip(path.rsplit("/", 1)[1], 1000, path))
    cut = pool.CreateEmptyTimeline("cut")
    cut.AddTrack("audio", "mono")
    cut.AddTrack("audio", "stereo")
    voice = place(cut, 2, 0, (24, 120), "voice.wav")
    voice.props.update({"AudioVolume": -4.0, "AudioPan": -50.0})
    voice.fades = {"FadeIn": 6, "FadeOut": 0}
    place(cut, 3, 24, (0, 240), "song.wav")
    return made


def place(
    timeline: FakeTimeline, track: int, start: int, source: tuple[int, int], name: str
) -> FakeItem:
    first = timeline.GetStartFrame() + start
    item = FakeItem(timeline, "audio", track, first, first + source[1] - source[0], source, name)
    timeline.add(item)
    return item


def request(**asked: str) -> RetypeRequest:
    wanted = {int(track.removeprefix("A")): layout for track, layout in asked.items()}
    return RetypeRequest("studio", "cut", "cut retyped", wanted)


def applier(studio: Studio) -> RetypeApplier:
    return RetypeApplier(studio.session, CHANNELS.get, lambda: NOW)


def timeline_named(studio: Studio, name: str) -> FakeTimeline:
    (found,) = [each for each in studio.project.timelines if each.name == name]
    return found


def items_on(timeline: FakeTimeline, track: int) -> list[FakeItem]:
    return timeline.GetItemListInTrack("audio", track)


def retyped(studio: Studio, **asked: str) -> tuple[RetypeResult, FakeTimeline]:
    result = applier(studio).apply(request(**asked))
    return result, timeline_named(studio, "cut retyped")


class TestRetype:
    def test_a_retyped_a2_reads_stereo_with_its_clips_where_they_were(self, studio: Studio) -> None:
        result, copy = retyped(studio, A2="stereo")

        assert result.succeeded, result.problems
        assert [copy.GetTrackSubType("audio", n) for n in (4, 5)] == ["stereo", "stereo"]
        origin = copy.GetStartFrame()
        assert [(i.start - origin, i.source) for i in items_on(copy, 4)] == [(0, (24, 120))]
        assert [(i.start - origin, i.source) for i in items_on(copy, 5)] == [(24, (0, 240))]

    def test_volume_pan_and_fades_are_copied_and_read_back_after_the_save(
        self, studio: Studio
    ) -> None:
        result, copy = retyped(studio, A2="stereo")

        (voice,) = items_on(copy, 4)
        assert voice.GetProperties()["AudioVolume"] == -4.0
        assert voice.GetProperties()["AudioPan"] == -50.0
        assert voice.GetFades() == {"FadeIn": 6, "FadeOut": 0}
        assert result.fades_read == {"A2@0": Fades(6, 0), "A3@24": Fades()}
        assert studio.resolve.GetProjectManager().events[-1] == "save"

    def test_the_old_clips_are_switched_off_and_the_original_is_untouched(
        self, studio: Studio
    ) -> None:
        _, copy = retyped(studio, A2="stereo")

        assert [i.enabled for n in (2, 3) for i in items_on(copy, n)] == [False, False]
        cut = timeline_named(studio, "cut")
        assert cut.GetTrackCount("audio") == 3
        assert [i.enabled for n in (2, 3) for i in items_on(cut, n)] == [True, True]

    def test_a_clip_switched_off_before_stays_off_on_its_new_track(self, studio: Studio) -> None:
        (song,) = items_on(timeline_named(studio, "cut"), 3)
        song.enabled = False

        result, copy = retyped(studio, A2="stereo")

        assert result.succeeded, result.problems
        assert [i.enabled for i in items_on(copy, 5)] == [False]

    def test_the_record_names_each_move_its_level_and_the_tracks_to_remove(
        self, studio: Studio
    ) -> None:
        result, _ = retyped(studio, A2="stereo")

        record = result.as_dict()
        assert record["items"] == {
            "A2@0": {
                "to": "A4@0",
                "file": VOICE,
                "level": "+3 dB a side, run dvr-mix plan again",
                "fades_read": {"in": 6, "out": 0},
            },
            "A3@24": {
                "to": "A5@24",
                "file": SONG,
                "level": "no level change",
                "fades_read": {"in": 0, "out": 0},
            },
        }
        assert record["remove"] == ["A2", "A3"]
        assert record["written_at"] == "2025-11-04T23:46:40Z"
        assert MAPPING_NOTE in result.untested

    def test_uneven_fades_are_copied_and_named_untested(self, studio: Studio) -> None:
        (voice,) = items_on(timeline_named(studio, "cut"), 2)
        voice.fades = {"FadeIn": 6, "FadeOut": 12}

        result, copy = retyped(studio, A2="stereo")

        assert UNEQUAL_FADES in result.untested
        assert items_on(copy, 4)[0].untested == [
            "SetFades {'FadeIn': 6, 'FadeOut': 12} on an audio item"
        ]


class TestRefused:
    def test_a_plan_with_a_refusal_makes_no_copy(self, studio: Studio) -> None:
        with pytest.raises(RetypeRefused, match=r"^A2 already reads mono; nothing was changed$"):
            applier(studio).apply(request(A2="mono"))

        assert [each.name for each in studio.project.timelines] == ["cut"]

    def test_a_copy_name_that_is_taken(self, studio: Studio) -> None:
        studio.project.pool.CreateEmptyTimeline("cut retyped")

        with pytest.raises(RetypeRefused, match="already exist: cut retyped; 'cut' is as it was"):
            applier(studio).apply(request(A2="stereo"))

    def test_the_copy_needs_its_own_name(self) -> None:
        with pytest.raises(ValueError, match="a name of its own"):
            RetypeRequest("studio", "cut", "cut", {2: "stereo"})


class TestClipRateRounding:
    """Measured 2026-11-19: a 25 fps clip planned 46 frames long landed 45 on a 24 fps timeline."""

    @staticmethod
    def _rated_clip(studio: Studio, fps: float) -> None:
        name = f"c{fps:g}.mov"
        path = f"/media/{name}"
        CHANNELS[path] = 1
        pool = studio.project.pool
        pool.root.clips.append(FakeClip(name, 200, path, video=VideoFile(200, fps)))
        cut = timeline_named(studio, "cut")
        cut.AddTrack("audio", "mono")
        place(cut, 4, 0, (0, 46), name)

    @staticmethod
    def _land_one_short(monkeypatch: pytest.MonkeyPatch) -> None:
        append = FakePool.AppendToTimeline

        def shortened(self: FakePool, infos: list[Any]) -> list[FakeItem]:
            cut = [
                {**info, "endFrame": info["endFrame"] - 1}
                if info["mediaPoolItem"].name.endswith(".mov")
                else info
                for info in infos
            ]
            return append(self, cut)

        monkeypatch.setattr(FakePool, "AppendToTimeline", shortened)

    def test_a_clip_of_another_rate_may_land_a_frame_short(
        self, studio: Studio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._rated_clip(studio, 25.0)
        self._land_one_short(monkeypatch)

        result, copy = retyped(studio, A4="stereo")

        assert result.succeeded, result.problems
        assert [i.end - i.start for i in items_on(copy, 5)] == [45]

    def test_a_clip_of_the_timeline_rate_that_lands_short_still_stops(
        self, studio: Studio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._rated_clip(studio, 24.0)
        self._land_one_short(monkeypatch)

        with pytest.raises(RetypeFailed, match=r"landed 45(\.0)? frames long, the plan says 46"):
            applier(studio).apply(request(A4="stereo"))


class TestFailedOnTheCopy:
    def test_a_track_that_reads_another_layout_stops_the_retype(
        self, studio: Studio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        added = FakeTimeline.AddTrack

        def without_subtype(self: FakeTimeline, kind: str, sub: Any = None) -> bool:  # noqa: ANN401
            return added(self, kind)

        monkeypatch.setattr(FakeTimeline, "AddTrack", without_subtype)

        with pytest.raises(RetypeFailed) as raised:
            applier(studio).apply(request(A2="stereo"))
        assert str(raised.value).startswith(
            "A4 was added as stereo, but Resolve reads it as 'mono'"
        )
        assert str(raised.value).endswith(
            "the copy 'cut retyped' is part done and 'cut' is as it was: remove the copy by hand"
        )

    def test_a_save_that_fails_names_the_copy(
        self, studio: Studio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(FakeManager, "SaveProject", lambda self: False)

        with pytest.raises(RetypeFailed, match="SaveProject failed for 'studio'; the copy"):
            applier(studio).apply(request(A2="stereo"))

    def test_fades_lost_in_the_save_are_a_problem_not_a_pass(
        self, studio: Studio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        saved = FakeManager.SaveProject

        def losing_fades(self: FakeManager) -> bool:
            for item in timeline_named(studio, "cut retyped").items:
                item.fades = {"FadeIn": 0, "FadeOut": 0}
            return saved(self)

        monkeypatch.setattr(FakeManager, "SaveProject", losing_fades)

        result, _ = retyped(studio, A2="stereo")

        assert not result.succeeded
        assert "A4@0 reads fades 0/0 after the save, the plan copies 6/0" in result.problems
