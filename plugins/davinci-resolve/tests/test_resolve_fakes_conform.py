"""The fakes' conform surface: video and SRT imports, timeline settings, subtitles and placement."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.srt import SrtCue, cues_to_srt
from resolve_fakes import FakeClip, FakeItem, FakeProject, FakeTimeline, project_at
from resolve_fakes.placement import LINE_BREAK, parse_srt
from resolve_fakes.timeline import SubtitleCue, VideoFile

START = 108000
SOUND_ONLY = 2
PICTURE_ONLY = 1


def register(
    project: FakeProject,
    tmp_path: Path,
    name: str = "a.mov",
    *,
    frames: int = 90,
    fps: float = 30.0,
    sound: bool = True,
) -> str:
    path = tmp_path / name
    path.write_bytes(b"stand-in")
    project.pool.files[str(path)] = VideoFile(frames, fps, sound)
    return str(path)


def imported(
    project: FakeProject,
    tmp_path: Path,
    name: str = "a.mov",
    *,
    frames: int = 90,
    fps: float = 30.0,
    sound: bool = True,
) -> FakeClip:
    path = register(project, tmp_path, name, frames=frames, fps=fps, sound=sound)
    (clip,) = project.pool.ImportMedia([path])
    return clip


def srt_clip(project: FakeProject, tmp_path: Path, cues: list[SrtCue], fps: int = 30) -> FakeClip:
    path = tmp_path / "subs_ru.srt"
    path.write_text(cues_to_srt(cues, fps), encoding="utf-8")
    (clip,) = project.pool.ImportMedia([str(path)])
    return clip


def sample_cues() -> list[SrtCue]:
    return [SrtCue(15, 60, "one"), SrtCue(75, 120, "two"), SrtCue(126, 147, "three")]


def append(project: FakeProject, clip: FakeClip, **info: object) -> list[FakeItem]:
    call = {"mediaPoolItem": clip, "startFrame": 0, "endFrame": 60, "recordFrame": START, **info}
    return project.pool.AppendToTimeline([call])


def on_track(timeline: FakeTimeline, kind: str, track: int) -> list[tuple[int, int]]:
    """(start, duration) of the items of a track, counted from the start of the timeline."""
    origin = timeline.GetStartFrame()
    return [
        (int(item.GetStart()) - origin, int(item.GetDuration()))
        for item in timeline.GetItemListInTrack(kind, track)
    ]


@pytest.fixture
def project() -> FakeProject:
    fresh = project_at(30.0)
    fresh.pool.measured_placement = True
    return fresh


@pytest.fixture
def timeline(project: FakeProject) -> FakeTimeline:
    return project.pool.CreateEmptyTimeline("t")


class TestVideoImport:
    def test_a_video_answers_the_properties_the_sweep_read(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path, frames=97, fps=24.0)
        keys = ("Type", "Frames", "FPS", "File Path")
        assert [clip.GetClipProperty(key) for key in keys] == [
            "Video + Audio",
            "97",
            24.0,
            str(tmp_path / "a.mov"),
        ]

    def test_a_video_without_sound_is_of_type_video(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        assert imported(project, tmp_path, sound=False).GetClipProperty("Type") == "Video"

    def test_the_clip_lands_in_the_open_bin_under_its_file_name(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path, "shot_01.mov")
        assert (clip.GetName(), clip in project.pool.current.clips) == ("shot_01.mov", True)

    @pytest.mark.parametrize("key", ["Resolution", "Duration"])
    def test_a_property_nobody_read_stops_the_test(
        self, project: FakeProject, tmp_path: Path, key: str
    ) -> None:
        with pytest.raises(KeyError):
            imported(project, tmp_path).GetClipProperty(key)

    def test_a_video_nobody_registered_stops_the_test(self, project: FakeProject) -> None:
        with pytest.raises(AssertionError, match="registers"):
            project.pool.ImportMedia(["/x/a.mov"])

    def test_the_answer_keeps_the_asked_order(self, project: FakeProject, tmp_path: Path) -> None:
        paths = [register(project, tmp_path, name) for name in ("b.mov", "a.mov")]
        assert [clip.GetName() for clip in project.pool.ImportMedia(paths)] == ["b.mov", "a.mov"]

    def test_resolve_may_answer_in_an_order_of_its_own(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        project.pool.reverse_imports = True
        paths = [register(project, tmp_path, name) for name in ("b.mov", "a.mov")]
        assert [clip.GetName() for clip in project.pool.ImportMedia(paths)] == ["a.mov", "b.mov"]

    def test_a_relative_path_is_skipped_without_a_word(self, project: FakeProject) -> None:
        project.pool.files["clips/a.mov"] = VideoFile(90, 30.0)
        assert project.pool.ImportMedia(["clips/a.mov"]) == []

    def test_a_missing_file_is_skipped_without_a_word(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        missing = str(tmp_path / "gone.mov")
        project.pool.files[missing] = VideoFile(90, 30.0)
        assert project.pool.ImportMedia([missing]) == []

    def test_a_file_taken_for_non_media_is_skipped_without_a_word(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        project.pool.unreadable.add(register(project, tmp_path))
        assert project.pool.ImportMedia([str(tmp_path / "a.mov")]) == []

    def test_a_skipped_path_leaves_the_others_in_place(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        project.pool.files["relative.mov"] = VideoFile(90, 30.0)
        good = register(project, tmp_path)
        clips = project.pool.ImportMedia(["relative.mov", good])
        assert [clip.GetName() for clip in clips] == ["a.mov"]


class TestSrtImport:
    def test_the_item_is_named_without_the_extension_and_typed_subtitle(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        clip = srt_clip(project, tmp_path, sample_cues())
        assert (clip.GetName(), clip.GetClipProperty("Type")) == ("subs_ru", "Subtitle")

    def test_the_item_does_not_answer_a_file_path(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        with pytest.raises(KeyError):
            srt_clip(project, tmp_path, sample_cues()).GetClipProperty("File Path")

    def test_a_file_without_cues_stops_the_test(self, project: FakeProject, tmp_path: Path) -> None:
        empty = tmp_path / "empty.srt"
        empty.write_text("", encoding="utf-8")
        with pytest.raises(AssertionError, match="without cues"):
            project.pool.ImportMedia([str(empty)])

    @pytest.mark.parametrize(
        ("cues", "fps", "expected"),
        [
            ([SrtCue(15, 60, "one")], 30, (SubtitleCue(0.5, 2.0, "one"),)),
            ([SrtCue(10, 48, "a\nb")], 24, (SubtitleCue(0.417, 2.0, "a\nb"),)),
            ([SrtCue(108000, 108030, "late")], 30, (SubtitleCue(3600.0, 3601.0, "late"),)),
            ([SrtCue(0, 30, "Привет, «мир»")], 30, (SubtitleCue(0.0, 1.0, "Привет, «мир»"),)),
        ],
    )
    def test_the_cues_come_back_as_seconds_and_text(
        self, cues: list[SrtCue], fps: int, expected: tuple[SubtitleCue, ...]
    ) -> None:
        assert parse_srt(cues_to_srt(cues, fps)) == expected

    def test_several_cues_come_back_in_order(self) -> None:
        assert [cue.text for cue in parse_srt(cues_to_srt(sample_cues(), 30))] == [
            "one",
            "two",
            "three",
        ]


class TestSettings:
    FLOW = (
        ("useCustomSettings", "1"),
        ("timelineResolutionWidth", "720"),
        ("timelineResolutionHeight", "1280"),
        ("timelineFrameRate", "24"),
    )

    def run_flow(self, timeline: FakeTimeline) -> list[bool]:
        return [timeline.SetSetting(key, value) for key, value in self.FLOW]

    def test_the_flow_of_the_sweep_is_answered_true_at_every_step(
        self, timeline: FakeTimeline
    ) -> None:
        assert self.run_flow(timeline) == [True, True, True, True]

    def test_the_size_reads_back_as_text_and_the_rate_as_a_float(
        self, timeline: FakeTimeline
    ) -> None:
        self.run_flow(timeline)
        keys = ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate")
        assert [timeline.GetSetting(key) for key in keys] == ["720", "1280", 24.0]

    def test_a_new_timeline_reads_the_values_of_the_project(self, timeline: FakeTimeline) -> None:
        keys = ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate")
        assert [timeline.GetSetting(key) for key in keys] == ["1080", "1920", 30.0]

    @pytest.mark.parametrize("key", [key for key, _ in FLOW[1:]])
    def test_a_format_key_before_custom_settings_stops_the_test(
        self, timeline: FakeTimeline, key: str
    ) -> None:
        with pytest.raises(AssertionError, match="not measured"):
            timeline.SetSetting(key, "24")

    def test_custom_settings_after_a_clip_stop_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        append(project, imported(project, tmp_path))
        with pytest.raises(AssertionError, match="not measured"):
            timeline.SetSetting("useCustomSettings", "1")

    def test_with_a_clip_the_size_still_changes_and_the_rate_is_refused(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.SetSetting("useCustomSettings", "1")
        append(project, imported(project, tmp_path))
        answers = [
            timeline.SetSetting("timelineResolutionWidth", "720"),
            timeline.SetSetting("timelineFrameRate", "24"),
        ]
        assert (answers, timeline.GetSetting("timelineFrameRate")) == ([True, False], 30.0)

    def test_the_own_rate_moves_the_start_of_the_timeline(self, timeline: FakeTimeline) -> None:
        self.run_flow(timeline)
        assert timeline.GetStartFrame() == 86400

    @pytest.mark.parametrize("key", ["timelineOutputResolutionWidth", "colorScienceMode"])
    def test_a_key_the_sweep_never_set_stops_the_test(
        self, timeline: FakeTimeline, key: str
    ) -> None:
        timeline.SetSetting("useCustomSettings", "1")
        with pytest.raises(AssertionError, match="not measured"):
            timeline.SetSetting(key, "1")

    def test_reading_a_key_the_sweep_never_read_stops_the_test(
        self, timeline: FakeTimeline
    ) -> None:
        with pytest.raises(AssertionError, match="not measured"):
            timeline.GetSetting("useCustomSettings")


class TestSubtitleTrack:
    def test_a_new_timeline_has_none(self, timeline: FakeTimeline) -> None:
        assert timeline.GetTrackCount("subtitle") == 0

    def test_one_can_be_added(self, timeline: FakeTimeline) -> None:
        assert (timeline.AddTrack("subtitle"), timeline.GetTrackCount("subtitle")) == (True, 1)

    def test_the_items_of_a_track_that_is_absent_stop_the_test(
        self, timeline: FakeTimeline
    ) -> None:
        with pytest.raises(AssertionError, match="absent"):
            timeline.GetItemListInTrack("subtitle", 1)

    def test_the_type_of_a_subtitle_item_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.AddTrack("subtitle")
        (item,) = project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])
        with pytest.raises(AssertionError, match="GetType"):
            item.GetType()


class TestSrtAppend:
    @pytest.fixture
    def subtitled(self, timeline: FakeTimeline) -> FakeTimeline:
        timeline.AddTrack("subtitle")
        return timeline

    def test_the_cues_keep_their_own_times_on_an_empty_timeline(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])
        assert on_track(subtitled, "subtitle", 1) == [(15, 45), (75, 45), (126, 21)]

    def test_the_call_answers_one_item_whatever_the_cue_count(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        answer = project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])
        assert len(answer) == 1

    def test_the_cues_queue_after_the_video_that_is_already_there(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        append(project, imported(project, tmp_path), endFrame=150)
        project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])
        assert on_track(subtitled, "subtitle", 1) == [(165, 45), (225, 45), (276, 21)]

    def test_a_line_break_reads_back_as_the_line_separator(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        project.pool.AppendToTimeline([srt_clip(project, tmp_path, [SrtCue(0, 30, "top\nbottom")])])
        (item,) = subtitled.GetItemListInTrack("subtitle", 1)
        assert item.GetName() == f"top{LINE_BREAK}bottom"

    def test_the_frames_follow_the_rate_of_the_timeline(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        fresh = project.pool.CreateEmptyTimeline("own rate")
        fresh.SetSetting("useCustomSettings", "1")
        fresh.SetSetting("timelineFrameRate", "24")
        fresh.AddTrack("subtitle")
        project.pool.AppendToTimeline([srt_clip(project, tmp_path, [SrtCue(12, 36, "x")], 24)])
        assert on_track(fresh, "subtitle", 1) == [(12, 24)]

    def test_a_cue_goes_through_the_hook_like_any_item(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        seen: list[FakeItem] = []
        project.pool.on_new_item = seen.append
        project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])
        assert len(seen) == 3

    def test_an_srt_before_the_subtitle_track_exists_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        with pytest.raises(AssertionError, match="subtitle track"):
            project.pool.AppendToTimeline([srt_clip(project, tmp_path, sample_cues())])

    def test_the_dict_form_of_an_srt_stops_the_test(
        self, project: FakeProject, subtitled: FakeTimeline, tmp_path: Path
    ) -> None:
        with pytest.raises(AssertionError, match="dict append"):
            append(project, srt_clip(project, tmp_path, sample_cues()))

    def test_a_bare_pool_item_that_is_no_srt_stops_the_test(
        self, project: FakeProject, subtitled: FakeTimeline
    ) -> None:
        with pytest.raises(AssertionError, match="not an SRT"):
            project.pool.AppendToTimeline([FakeClip("a.wav", 30)])


class TestPictureAndSound:
    def test_the_sound_lands_on_a1_and_the_answer_holds_the_picture_only(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        answer = append(project, imported(project, tmp_path))
        assert ([item.kind for item in answer], on_track(timeline, "audio", 1)) == (
            ["video"],
            [(0, 60)],
        )

    def test_a_video_without_sound_places_a_picture_only(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        append(project, imported(project, tmp_path, sound=False))
        assert on_track(timeline, "audio", 1) == []

    def test_a_picture_only_append_adds_no_sound(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        append(project, imported(project, tmp_path), mediaType=PICTURE_ONLY)
        assert (on_track(timeline, "video", 1), on_track(timeline, "audio", 1)) == ([(0, 60)], [])

    def test_the_sound_of_a_picture_on_v2_still_lands_on_a1(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.AddTrack("video")
        append(project, imported(project, tmp_path), trackIndex=2)
        assert (on_track(timeline, "video", 2), on_track(timeline, "audio", 1)) == (
            [(0, 60)],
            [(0, 60)],
        )

    def test_the_hook_sees_the_picture_and_then_the_sound(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        seen: list[FakeItem] = []
        project.pool.on_new_item = seen.append
        append(project, imported(project, tmp_path))
        assert [item.kind for item in seen] == ["video", "audio"]

    def test_the_picture_keeps_the_source_range_asked_for(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        (item,) = append(project, imported(project, tmp_path), startFrame=10, endFrame=40)
        assert (item.GetSourceStartFrame(), item.GetDuration()) == (10, 30.0)


class TestTracks:
    def test_a_picture_on_a_missing_video_track_lands_on_v1_and_adds_none(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        (item,) = append(project, imported(project, tmp_path), trackIndex=2)
        assert (item.track, timeline.GetTrackCount("video")) == (1, 1)

    def test_a_sound_only_append_lands_on_the_track_asked_for_and_is_answered(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.AddTrack("audio")
        answer = append(project, imported(project, tmp_path), mediaType=SOUND_ONLY, trackIndex=2)
        assert [(item.kind, item.track) for item in answer] == [("audio", 2)]

    def test_a_picture_alone_on_v2_over_a_full_v1_leaves_both_whole_and_adds_no_sound(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        # Two pictures with sound were measured; a picture alone on V2 is modelled, not measured.
        clip = imported(project, tmp_path)
        append(project, clip, mediaType=PICTURE_ONLY)
        timeline.AddTrack("video")

        (item,) = append(
            project, clip, recordFrame=START + 10, mediaType=PICTURE_ONLY, trackIndex=2
        )

        assert (item.kind, item.track) == ("video", 2)
        assert on_track(timeline, "video", 1) == [(0, 60)]
        assert on_track(timeline, "video", 2) == [(10, 60)]
        assert on_track(timeline, "audio", 1) == []

    def test_the_sound_of_a_video_alone_lands_on_a1_with_the_range_asked_for(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        # Frames of a clip at the timeline's rate, end exclusive, as the sandbox measured
        # (ledger timeline-append-video-sound-range).
        clip = imported(project, tmp_path)

        (item,) = append(
            project, clip, mediaType=SOUND_ONLY, startFrame=20, endFrame=50, recordFrame=START + 5
        )

        assert (item.kind, item.track, item.GetSourceStartFrame()) == ("audio", 1, 20)
        assert on_track(timeline, "audio", 1) == [(5, 30)]
        assert on_track(timeline, "video", 1) == []

    def test_a_wav_lands_on_audio(self, project: FakeProject, timeline: FakeTimeline) -> None:
        wav = FakeClip("bed.wav", 60)
        (item,) = append(project, wav, mediaType=SOUND_ONLY)
        assert (item.kind, item.track) == ("audio", 1)

    def test_a_sound_on_an_audio_track_that_is_absent_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        with pytest.raises(AssertionError, match="absent"):
            append(project, imported(project, tmp_path), mediaType=SOUND_ONLY, trackIndex=2)


class TestRefusedAppends:
    @pytest.mark.parametrize("missing", ["startFrame", "endFrame", "recordFrame"])
    def test_a_call_without_a_frame_key_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path, missing: str
    ) -> None:
        call = {"mediaPoolItem": imported(project, tmp_path), "startFrame": 0, "endFrame": 60}
        call.update(recordFrame=START)
        call.pop(missing)
        with pytest.raises(AssertionError, match=f"without {missing}"):
            project.pool.AppendToTimeline([call])

    @pytest.mark.parametrize(("first", "last"), [(60, 60), (60, 40)])
    def test_an_empty_or_reversed_range_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path, first: int, last: int
    ) -> None:
        with pytest.raises(AssertionError, match="not modelled"):
            append(project, imported(project, tmp_path), startFrame=first, endFrame=last)

    def test_the_picture_of_a_sound_file_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        with pytest.raises(AssertionError, match="picture of a sound"):
            append(project, FakeClip("bed.wav", 60), mediaType=PICTURE_ONLY)

    def test_the_sound_of_a_silent_video_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path, sound=False)
        with pytest.raises(AssertionError, match="mediaType 2"):
            append(project, clip, mediaType=SOUND_ONLY)

    def test_a_media_type_nobody_tried_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        with pytest.raises(AssertionError, match="mediaType 3"):
            append(project, imported(project, tmp_path), mediaType=3)


class TestOverlap:
    def place_two(self, project: FakeProject, tmp_path: Path, **second: object) -> None:
        clip = imported(project, tmp_path, frames=90)
        append(project, clip)
        append(project, clip, recordFrame=START + 30, **second)

    def test_the_later_item_starts_where_the_earlier_ends_and_keeps_its_end(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        self.place_two(project, tmp_path)
        assert on_track(timeline, "video", 1) == [(0, 60), (60, 30)]

    def test_the_sound_on_a1_is_trimmed_the_same_way(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        self.place_two(project, tmp_path)
        assert on_track(timeline, "audio", 1) == [(0, 60), (60, 30)]

    def test_the_source_start_moves_by_the_lost_head(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        self.place_two(project, tmp_path)
        assert timeline.GetItemListInTrack("video", 1)[1].GetSourceStartFrame() == 30

    def test_two_video_tracks_keep_both_pictures_whole_and_trim_the_sound(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.AddTrack("video")
        self.place_two(project, tmp_path, trackIndex=2)
        assert (
            on_track(timeline, "video", 1),
            on_track(timeline, "video", 2),
            on_track(timeline, "audio", 1),
        ) == ([(0, 60)], [(30, 60)], [(0, 60), (60, 30)])

    def test_an_item_that_covers_the_start_of_an_earlier_one_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path)
        append(project, clip, recordFrame=START + 30)
        with pytest.raises(AssertionError, match="starts at or before"):
            append(project, clip)

    def test_an_item_that_ends_inside_the_earlier_one_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path)
        append(project, clip)
        with pytest.raises(AssertionError, match="ends inside"):
            append(project, clip, recordFrame=START + 10, endFrame=30)

    def test_a_clip_that_starts_where_the_last_ends_is_no_overlap(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        clip = imported(project, tmp_path)
        append(project, clip)
        append(project, clip, recordFrame=START + 60)
        assert on_track(timeline, "video", 1) == [(0, 60), (60, 60)]
