"""The fakes act as Resolve did in the capability sweep; the module tests stand on this."""

from __future__ import annotations

import struct
import wave
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, ClassVar

import pytest
from PIL import Image
from resolve_fakes import (
    FakeClip,
    FakeComp,
    FakeItem,
    FakeManager,
    FakeProject,
    FakeResolve,
    FakeTimeline,
    FakeTool,
    StaleHandle,
    make_resolve,
    project_at,
)

FPS = 30
START = 108000


def write_wav(path: Path, seconds: float, rate: int = 48000, width: int = 2) -> str:
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(width)
        target.setframerate(rate)
        target.writeframes(bytes(round(seconds * rate) * width))
    return str(path)


def write_float_wav(path: Path) -> str:
    """A 32-bit float WAV, which Python's wave module cannot read."""
    fmt = struct.pack("<HHIIHH", 3, 1, 48000, 48000 * 4, 4, 32)
    body = (
        b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", 4) + bytes(4)
    )
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return str(path)


@pytest.fixture
def project() -> FakeProject:
    return FakeProject("p")


@pytest.fixture
def timeline(project: FakeProject) -> FakeTimeline:
    return project.pool.CreateEmptyTimeline("t")


def place(
    timeline: FakeTimeline,
    start: int = START,
    end: int = START + 60,
    *,
    kind: str = "video",
    track: int = 1,
    source: tuple[int, int] = (0, 60),
) -> FakeItem:
    item = FakeItem(timeline, kind, track, start, end, source, "clip.mov")
    timeline.add(item)
    return item


class TestClock:
    @pytest.mark.parametrize(
        ("rate", "start"), [(24.0, 86400), (25.0, 90000), (30.0, 108000), (23.976, 86400)]
    )
    def test_a_timeline_starts_one_hour_of_frames_in(self, rate: float, start: int) -> None:
        assert project_at(rate).pool.CreateEmptyTimeline("t").GetStartFrame() == start

    def test_an_empty_timeline_ends_where_it_starts(self, timeline: FakeTimeline) -> None:
        assert timeline.GetEndFrame() == timeline.GetStartFrame()

    def test_the_end_follows_the_last_item(self, timeline: FakeTimeline) -> None:
        place(timeline, START, START + 30)
        place(timeline, START + 30, START + 75)
        assert timeline.GetEndFrame() == START + 75

    def test_the_playhead_starts_at_the_start_and_a_move_reads_back(
        self, timeline: FakeTimeline
    ) -> None:
        assert timeline.GetCurrentTimecode() == "01:00:00:00"
        timeline.SetCurrentTimecode("01:00:02:15")
        assert timeline.GetCurrentTimecode() == "01:00:02:15"


class TestTracks:
    def test_a_track_can_be_added_and_named(self, timeline: FakeTimeline) -> None:
        timeline.AddTrack("audio")
        assert timeline.GetTrackCount("audio") == 2
        assert timeline.SetTrackName("audio", 2, "music")
        assert timeline.track_names[("audio", 2)] == "music"

    @pytest.mark.parametrize("index", [0, 2])
    def test_naming_a_track_that_does_not_exist_is_refused(
        self, timeline: FakeTimeline, index: int
    ) -> None:
        assert not timeline.SetTrackName("video", index, "x")

    def test_a_missing_track_answers_none_as_resolve_does(self, timeline: FakeTimeline) -> None:
        assert timeline.GetItemListInTrack("video", 3) is None

    def test_items_come_back_in_time_order_and_video_includes_transitions(
        self, timeline: FakeTimeline
    ) -> None:
        late = place(timeline, START + 60, START + 90)
        early = place(timeline, START, START + 60)
        cut = place(timeline, START + 20, START + 40, kind="transition")
        place(timeline, START, START + 60, kind="audio")
        assert timeline.GetItemListInTrack("video", 1) == [early, cut, late]
        assert [i.kind for i in timeline.GetItemListInTrack("audio", 1)] == ["audio"]


class TestMarkers:
    def test_a_marker_is_stored_by_frame(self, timeline: FakeTimeline) -> None:
        assert timeline.AddMarker(12, "Blue", "n", "note", 1)
        assert timeline.GetMarkers()[12]["name"] == "n"

    @pytest.mark.parametrize("frame", [-1, 12])
    def test_a_negative_frame_and_a_taken_frame_are_refused(
        self, timeline: FakeTimeline, frame: int
    ) -> None:
        timeline.AddMarker(12, "Blue", "first", "", 1)
        assert not timeline.AddMarker(frame, "Red", "second", "", 1)
        assert timeline.GetMarkers()[12]["name"] == "first"


class TestAppendToTimeline:
    def make_clip(self, project: FakeProject, frames: int = 90) -> FakeClip:
        clip = FakeClip("a.mov", frames)
        project.pool.root.clips.append(clip)
        return clip

    def test_a_clip_lands_at_its_record_frame_with_its_source_range(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        clip = self.make_clip(project)
        info = {"mediaPoolItem": clip, "mediaType": 1, "recordFrame": START, "startFrame": 10}
        (item,) = project.pool.AppendToTimeline([{**info, "endFrame": 40}])
        assert (item.kind, item.start, item.end, item.source) == (
            "video",
            START,
            START + 30,
            (10, 40),
        )

    def test_the_whole_clip_is_taken_without_a_range(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        clip = self.make_clip(project, frames=90)
        (item,) = project.pool.AppendToTimeline([{"mediaPoolItem": clip, "recordFrame": START}])
        assert (item.kind, item.end - item.start) == ("audio", 90)

    def test_a_clip_that_starts_where_the_last_one_ends_is_not_an_overlap(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        clip = self.make_clip(project, frames=30)
        first = {"mediaPoolItem": clip, "mediaType": 1, "recordFrame": START}
        next_one = {**first, "recordFrame": START + 30}
        assert len(project.pool.AppendToTimeline([first, next_one])) == 2

    def test_an_overlap_and_a_missing_track_are_skipped(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        clip = self.make_clip(project)
        first = {"mediaPoolItem": clip, "mediaType": 1, "recordFrame": START}
        overlap = {**first, "recordFrame": START + 50}
        missing = {**first, "trackIndex": 2, "recordFrame": START + 200}
        placed = project.pool.AppendToTimeline([first, overlap, missing])
        assert len(placed) == 1

    def test_nothing_is_placed_without_an_open_timeline(self, project: FakeProject) -> None:
        clip = self.make_clip(project)
        assert project.pool.AppendToTimeline([{"mediaPoolItem": clip, "recordFrame": START}]) == []

    def test_a_hook_sees_each_new_item(self, project: FakeProject, timeline: FakeTimeline) -> None:
        seen: list[FakeItem] = []
        project.pool.on_new_item = seen.append
        clip = self.make_clip(project)
        project.pool.AppendToTimeline([{"mediaPoolItem": clip, "recordFrame": START}])
        assert len(seen) == 1


class TestImportMedia:
    @pytest.mark.parametrize(("rate", "frames"), [(24.0, 48), (30.0, 60)])
    def test_a_wav_is_as_long_as_the_file_in_project_frames(
        self, tmp_path: Path, rate: float, frames: int
    ) -> None:
        project = project_at(rate)
        (clip,) = project.pool.ImportMedia([write_wav(tmp_path / "a.wav", 2.0)])
        assert (clip.name, clip.frames) == ("a.wav", frames)
        assert clip in project.pool.current.clips

    def test_a_file_that_is_not_a_wav_stops_the_test(self, project: FakeProject) -> None:
        with pytest.raises(AssertionError, match="only WAV"):
            project.pool.ImportMedia(["/x/a.mp3"])

    def test_a_wav_that_is_not_pcm_stops_the_test(
        self, project: FakeProject, tmp_path: Path
    ) -> None:
        with pytest.raises(AssertionError, match="PCM WAV"):
            project.pool.ImportMedia([write_float_wav(tmp_path / "float.wav")])


class TestTimelineNames:
    def test_a_duplicate_name_stops_the_test_as_it_opens_a_dialog_in_resolve(
        self, timeline: FakeTimeline, project: FakeProject
    ) -> None:
        with pytest.raises(AssertionError, match="duplicate timeline name"):
            project.pool.CreateEmptyTimeline("t")

    def test_a_new_timeline_becomes_the_current_one(self, project: FakeProject) -> None:
        first = project.pool.CreateEmptyTimeline("a")
        second = project.pool.CreateEmptyTimeline("b")
        assert project.GetCurrentTimeline() is second
        assert project.GetTimelineByIndex(1) is first
        assert project.GetTimelineByIndex(3) is None

    def test_a_refused_switch_leaves_the_current_timeline(self, project: FakeProject) -> None:
        first = project.pool.CreateEmptyTimeline("a")
        second = project.pool.CreateEmptyTimeline("b")
        project.accepts_timeline = False
        assert not project.SetCurrentTimeline(first)
        assert project.GetCurrentTimeline() is second


class TestRetime:
    def test_a_speed_change_keeps_the_length_and_stretches_the_source(
        self, timeline: FakeTimeline
    ) -> None:
        old = place(timeline, START, START + 60, source=(100, 160))
        assert old.SetSpeed({"Percentage": 200.0})
        (new,) = timeline.items
        assert (new.start, new.end, new.source, new.speed) == (START, START + 60, (100, 220), 200.0)

    @pytest.mark.parametrize(("length", "percent", "consumed"), [(61, 150.0, 92), (61, 149.0, 91)])
    def test_the_source_range_is_rounded_to_the_nearest_frame(
        self, timeline: FakeTimeline, length: int, percent: float, consumed: int
    ) -> None:
        place(timeline, START, START + length, source=(0, length)).SetSpeed({"Percentage": percent})
        assert timeline.items[0].source == (0, consumed)

    def test_the_old_handle_is_stale_after_the_change(self, timeline: FakeTimeline) -> None:
        old = place(timeline)
        old.SetSpeed({"Percentage": 50.0})
        with pytest.raises(StaleHandle):
            old.GetName()

    def test_a_freeze_holds_the_last_source_frame(self, timeline: FakeTimeline) -> None:
        place(timeline, source=(10, 70)).SetSpeed({"Percentage": 0})
        assert timeline.items[0].source == (69, 69)

    def test_the_source_end_can_fall_short_as_resolve_does_at_high_speed(
        self, timeline: FakeTimeline
    ) -> None:
        timeline.end_shortfall = 1
        place(timeline, source=(0, 60)).SetSpeed({"Percentage": 300.0})
        assert timeline.items[0].source == (0, 179)

    def test_a_speed_change_that_does_nothing_is_still_answered_true(
        self, timeline: FakeTimeline
    ) -> None:
        timeline.ignore_speed = True
        item = place(timeline)
        assert item.SetSpeed({"Percentage": 200.0})
        assert timeline.items == [item]
        assert item.GetSpeed() == {"Percentage": 100.0}

    def test_the_treatment_survives_the_replacement(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        item.SetProperties({"Zoom": 2})
        item.SetClipColor("Blue")
        item.SetSpeed({"Percentage": 50.0})
        assert timeline.items[0].props == {"Zoom": 2}
        assert timeline.items[0].color == "Blue"


class TestItemTreatment:
    def test_picture_clips_report_treatment_keys_that_audio_does_not(
        self, timeline: FakeTimeline
    ) -> None:
        picture = place(timeline).GetProperties()
        sound = place(timeline, kind="audio").GetProperties()
        assert picture["RetimeProcess"] == 0
        assert sound == {"AudioVolume": 0.0}

    def test_a_refused_key_refuses_the_whole_call(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        item.refuse = {"Pan"}
        assert not item.SetProperties({"Pan": 1, "Tilt": 2})
        assert "Tilt" not in item.props

    def test_an_ignored_key_is_answered_true_and_not_stored(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        item.ignore = {"Pan"}
        assert item.SetProperties({"Pan": 1, "Tilt": 2})
        assert item.props == {"Tilt": 2}

    def test_fades_can_be_refused_or_ignored(self, timeline: FakeTimeline) -> None:
        item = place(timeline, kind="audio")
        item.refuse = {"Fades"}
        assert not item.SetFades({"FadeIn": 5})
        item.refuse, item.ignore = set(), {"Fades"}
        assert item.SetFades({"FadeIn": 5})
        assert item.GetFades() == {"FadeIn": 0, "FadeOut": 0}

    def test_types_are_named_as_resolve_names_them(self, timeline: FakeTimeline) -> None:
        kinds = ("video", "audio", "transition")
        assert [place(timeline, kind=k).GetType() for k in kinds] == [
            "Video",
            "Audio",
            "Transition",
        ]

    def test_a_transition_sits_on_the_track_centred_on_the_cut(
        self, timeline: FakeTimeline
    ) -> None:
        item = place(timeline, START, START + 60)
        options = {"duration": 10, "position": "end", "alignment": "center", "type": "Cross"}
        transition = item.AddTransition(options)
        assert transition is not None
        assert (transition.kind, transition.start, transition.end) == (
            "transition",
            START + 55,
            START + 65,
        )

    def test_a_transition_anywhere_else_is_refused(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        options = {"duration": 10, "position": "start", "alignment": "center", "type": "Cross"}
        assert item.AddTransition(options) is None


class TestGrading:
    def cdl(self, **changes: object) -> dict[str, Any]:
        return {"NodeIndex": 1, "Slope": "1 1 1", "Offset": "0 0 0", "Power": "1 1 1", **changes}

    def test_node_one_with_three_numbers_per_group_is_taken(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        assert item.SetCDL(self.cdl(Slope="1.1 1 0.9", Saturation=0.8))
        assert item.cdl is not None
        assert item.cdl["Slope"] == "1.1 1 0.9"

    @pytest.mark.parametrize("change", [{"NodeIndex": 2}, {"Slope": "1 1"}, {"Power": "1 1 1 1"}])
    def test_another_node_or_a_wrong_count_is_refused(
        self, timeline: FakeTimeline, change: dict[str, Any]
    ) -> None:
        item = place(timeline)
        assert not item.SetCDL(self.cdl(**change))
        assert item.cdl is None

    def test_a_refresh_without_a_library_folder_lists_nothing(self, project: FakeProject) -> None:
        assert project.RefreshLUTList()
        assert project.known_luts == set()

    def test_a_colour_decision_can_be_answered_true_and_not_stored(
        self, timeline: FakeTimeline
    ) -> None:
        item = place(timeline)
        item.ignore = {"CDL"}
        assert item.SetCDL(self.cdl())
        assert item.cdl is None

    def test_a_lut_must_be_in_the_list_resolve_refreshed(
        self, timeline: FakeTimeline, project: FakeProject, tmp_path: Path
    ) -> None:
        (tmp_path / "look").mkdir()
        (tmp_path / "look" / "a.cube").write_text("LUT")
        project.lut_root = tmp_path
        graph = place(timeline).GetNodeGraph()
        assert not graph.SetLUT(1, "look/a.cube")
        project.RefreshLUTList()
        assert graph.SetLUT(1, "look/a.cube")
        assert graph.GetLUT(1) == "look/a.cube"
        assert graph.SetLUT(1, "")
        assert graph.GetLUT(1) == ""

    def test_a_node_that_does_not_exist_is_refused_and_its_read_stops_the_test(
        self, timeline: FakeTimeline
    ) -> None:
        graph = place(timeline).GetNodeGraph()
        assert not graph.SetLUT(2, "")
        with pytest.raises(AssertionError, match="not measured"):
            graph.GetLUT(2)

    def test_a_lut_set_answers_true_without_storing_when_told_to_ignore_it(
        self, timeline: FakeTimeline, project: FakeProject, tmp_path: Path
    ) -> None:
        (tmp_path / "a.cube").write_text("LUT")
        project.lut_root = tmp_path
        project.RefreshLUTList()
        item = place(timeline)
        item.ignore = {"LUT"}
        assert item.GetNodeGraph().SetLUT(1, "a.cube")
        assert item.lut == ""


class TestEdlExport:
    ZERO, ONE = "(0.000000 0.000000 0.000000)", "(1.000000 1.000000 1.000000)"
    SOP = f"*ASC_SOP (1.100000 1.000000 0.900000){ZERO}{ONE}"
    IDENTITY = f"*ASC_SOP {ONE}{ZERO}{ONE}"

    def export(self, timeline: FakeTimeline, path: Path) -> str:
        assert timeline.Export(str(path), FakeResolve.EXPORT_EDL, FakeResolve.EXPORT_CDL)
        return path.read_text()

    def test_each_video_clip_is_an_event_with_its_colour_decisions_in_project_timecode(
        self, tmp_path: Path
    ) -> None:
        timeline = project_at(24.0).pool.CreateEmptyTimeline("t")
        start = timeline.GetStartFrame()
        graded = place(timeline, start, start + 48, source=(0, 48))
        place(timeline, start + 48, start + 72, source=(24, 48))
        cdl = {"NodeIndex": 1, "Slope": "1.1 1 0.9", "Offset": "0 0 0", "Power": "1 1 1"}
        graded.SetCDL({**cdl, "Saturation": 0.8})
        assert self.export(timeline, tmp_path / "t.edl") == "\n".join(
            [
                "TITLE: t",
                "FCM: NON-DROP FRAME",
                "",
                "001  AX       V     C        00:00:00:00 00:00:02:00 01:00:00:00 01:00:02:00  ",
                self.SOP,
                "*ASC_SAT 0.800000",
                "",
                "002  AX       V     C        00:00:01:00 00:00:02:00 01:00:02:00 01:00:03:00  ",
                self.IDENTITY,
                "*ASC_SAT 1.000000",
                "",
            ]
        )

    def test_only_the_first_video_track_and_no_transitions_are_listed(
        self, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        timeline.AddTrack("video")
        place(timeline)
        place(timeline, START + 10, START + 20, kind="transition")
        place(timeline, track=2)
        place(timeline, kind="audio")
        assert self.export(timeline, tmp_path / "t.edl").count("AX       V") == 1

    def test_an_existing_file_is_refused(self, timeline: FakeTimeline, tmp_path: Path) -> None:
        target = tmp_path / "t.edl"
        target.write_text("keep")
        assert not timeline.Export(str(target), FakeResolve.EXPORT_EDL, FakeResolve.EXPORT_CDL)
        assert target.read_text() == "keep"

    def test_any_other_format_is_refused(self, timeline: FakeTimeline, tmp_path: Path) -> None:
        assert not timeline.Export(str(tmp_path / "t.xml"), 1.0, 0.0)


class TestDuplicateTimeline:
    def test_items_links_markers_and_track_names_come_along_as_copies(
        self, timeline: FakeTimeline
    ) -> None:
        video, sound = place(timeline), place(timeline, kind="audio")
        timeline.SetClipsLinked([video, sound], True)
        timeline.AddMarker(5, "Blue", "m", "", 1)
        timeline.AddTrack("audio")
        timeline.SetTrackName("audio", 2, "music")
        copy = timeline.DuplicateTimeline("copy")
        assert copy.items[0] is not video
        assert copy.items[0].end == video.end
        assert copy.linked == [[copy.items[0], copy.items[1]]]
        assert copy.GetMarkers() == timeline.GetMarkers()
        assert copy.track_names == {("audio", 2): "music"}
        assert copy.tracks == timeline.tracks

    def test_a_change_to_the_copy_leaves_the_original(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        timeline.AddMarker(5, "Blue", "m", "", 1)
        copy = timeline.DuplicateTimeline("copy")
        copy.items[0].SetClipColor("Red")
        copy.AddMarker(9, "Red", "x", "", 1)
        assert item.color == ""
        assert list(timeline.GetMarkers()) == [5]

    def test_the_copy_is_not_opened_and_a_taken_name_stops_the_test(
        self, timeline: FakeTimeline, project: FakeProject
    ) -> None:
        timeline.DuplicateTimeline("copy")
        assert project.GetCurrentTimeline() is timeline
        with pytest.raises(AssertionError, match="duplicate"):
            timeline.DuplicateTimeline("copy")


class TestFusionTitle:
    def title_at(self, project: FakeProject, timeline: FakeTimeline) -> FakeItem | None:
        project.SetCurrentTimeline(timeline)
        return timeline.InsertFusionTitleIntoTimeline("Text+")

    def test_a_title_without_marks_lasts_five_seconds_at_the_playhead(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        timeline.SetCurrentTimecode("01:00:01:00")
        item = self.title_at(project, timeline)
        assert item is not None
        assert (item.start, item.end - item.start) == (START + FPS, 5 * FPS)
        assert item.comp is not None

    def test_marks_give_the_length(self, project: FakeProject, timeline: FakeTimeline) -> None:
        timeline.SetMarkInOut(0, 44)
        item = self.title_at(project, timeline)
        assert item is not None
        assert item.end - item.start == 45

    def test_the_length_follows_the_frame_rate(self) -> None:
        project = project_at(24.0)
        item = self.title_at(project, project.pool.CreateEmptyTimeline("t"))
        assert item is not None
        assert item.end - item.start == 120

    def test_a_timeline_that_is_not_open_a_foreign_title_or_an_overlap_gives_none(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        other = project.pool.CreateEmptyTimeline("other")
        assert timeline.InsertFusionTitleIntoTimeline("Text+") is None
        assert other.InsertFusionTitleIntoTimeline("Fast Glow") is None
        assert self.title_at(project, other) is not None
        assert other.InsertFusionTitleIntoTimeline("Text+") is None

    def test_a_plain_clip_has_no_composition(self, timeline: FakeTimeline) -> None:
        item = place(timeline)
        assert item.GetFusionCompCount() == 0
        assert item.GetFusionCompByIndex(1) is None
        assert not item.ExportFusionComp("/nowhere", 1)

    def test_the_composition_can_be_exported_once_to_a_new_file(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        item = self.title_at(project, timeline)
        assert item is not None
        assert item.GetFusionCompCount() == 1
        assert item.GetFusionCompByIndex(2) is None
        assert item.ExportFusionComp(str(tmp_path / "c.comp"), 1)
        item.export_ok = False
        assert not item.ExportFusionComp(str(tmp_path / "d.comp"), 1)


class TestNormaliser:
    OPTIONS: ClassVar[dict[str, object]] = {
        "normalizationMode": "True Peak",
        "targetLevel": -1.5,
        "setLevelMode": 1.0,
    }

    def test_every_item_gets_one_new_gain_on_the_open_timeline(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        items = [
            place(timeline, kind="audio"),
            place(timeline, START + 100, START + 160, kind="audio"),
        ]
        assert timeline.NormalizeAudioLevel(items, self.OPTIONS)
        assert [i.props["AudioVolume"] for i in items] == [5.8, 5.8]

    def test_on_a_timeline_that_is_not_open_it_answers_true_and_does_nothing(
        self, project: FakeProject, timeline: FakeTimeline
    ) -> None:
        project.pool.CreateEmptyTimeline("other")
        item = place(timeline, kind="audio")
        assert timeline.NormalizeAudioLevel([item], self.OPTIONS)
        assert "AudioVolume" not in item.props

    @pytest.mark.parametrize(
        ("mode", "answer", "gain"), [("nothing", True, None), ("refuse", False, None)]
    )
    def test_the_project_can_be_told_to_ignore_or_refuse(
        self,
        project: FakeProject,
        timeline: FakeTimeline,
        mode: str,
        answer: bool,
        gain: float | None,
    ) -> None:
        project.normalise = mode
        item = place(timeline, kind="audio")
        assert timeline.NormalizeAudioLevel([item], self.OPTIONS) is answer
        assert item.props.get("AudioVolume") == gain

    def test_options_the_sweep_did_not_try_stop_the_test(self, timeline: FakeTimeline) -> None:
        with pytest.raises(AssertionError, match="knows only"):
            timeline.NormalizeAudioLevel([], {**self.OPTIONS, "targetLevel": -23.0})


class TestStills:
    def test_the_frame_under_the_playhead_is_written_at_the_project_size(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        seen: list[tuple[str, int]] = []

        def render(shown: FakeTimeline, frame: int) -> Image.Image:
            seen.append((shown.name, frame))
            return Image.new("RGB", (4, 2))

        project.render = render
        timeline.SetCurrentTimecode("01:00:01:10")
        assert project.ExportCurrentFrameAsStill(str(tmp_path / "s.png"))
        assert seen == [("t", 40)]
        # Reading only the size leaves the file open, which -W error turns into a failure.
        with Image.open(tmp_path / "s.png") as written:
            assert written.size == (4, 2)

    def test_the_default_picture_is_black_at_the_project_size(self, tmp_path: Path) -> None:
        project = project_at(25.0, timelineResolutionWidth="1920", timelineResolutionHeight="1080")
        project.pool.CreateEmptyTimeline("t")
        assert project.ExportCurrentFrameAsStill(str(tmp_path / "s.png"))
        picture = Image.open(tmp_path / "s.png")
        assert picture.size == (1920, 1080)
        assert picture.getextrema() == ((0, 0), (0, 0), (0, 0))

    def test_the_deliver_page_an_existing_file_and_a_refusal_switch_answer_false(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        target = tmp_path / "s.png"
        project.ui.page = "deliver"
        assert not project.ExportCurrentFrameAsStill(str(target))
        project.ui.page = "edit"
        target.write_bytes(b"keep")
        assert not project.ExportCurrentFrameAsStill(str(target))
        target.unlink()
        project.still_refused = True
        assert not project.ExportCurrentFrameAsStill(str(target))
        assert not target.exists()

    @pytest.mark.parametrize(
        ("mode", "exists", "size"), [("nothing", False, 0), ("empty", True, 0)]
    )
    def test_an_export_can_answer_true_and_write_nothing_or_zero_bytes(
        self,
        project: FakeProject,
        timeline: FakeTimeline,
        tmp_path: Path,
        mode: str,
        exists: bool,
        size: int,
    ) -> None:
        project.still_writes = mode
        target = tmp_path / "s.png"
        assert project.ExportCurrentFrameAsStill(str(target))
        assert target.exists() is exists
        assert (target.stat().st_size if exists else 0) == size

    def test_no_still_without_an_open_timeline(self, project: FakeProject, tmp_path: Path) -> None:
        assert not project.ExportCurrentFrameAsStill(str(tmp_path / "s.png"))


class TestRenderApi:
    def queue(
        self,
        project: FakeProject,
        tmp_path: Path,
        changes: Mapping[str, object] | None = None,
        *,
        choose_format: bool = True,
    ) -> str:
        if choose_format:
            project.SetCurrentRenderFormatAndCodec("mov", "ProRes422HQ")
        settings: dict[str, Any] = {
            "SelectAllFrames": True,
            "TargetDir": str(tmp_path),
            "CustomName": "out",
            "ExportVideo": True,
            "ExportAudio": True,
            "AudioCodec": "pcm_s24le",
            "AudioBitDepth": 24,
            "AudioSampleRate": 48000,
            **(changes or {}),
        }
        assert project.SetRenderSettings(settings)
        return project.AddRenderJob()

    def test_a_job_runs_for_the_polls_and_then_writes_its_file(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        job = self.queue(project, tmp_path)
        assert project.GetRenderJobStatus(job)["JobStatus"] == "Ready"
        assert project.StartRendering([job])
        assert project.ui.page == "deliver"
        assert project.IsRenderingInProgress()
        assert project.GetRenderJobStatus(job)["JobStatus"] == "Rendering"
        assert project.GetRenderJobStatus(job)["JobStatus"] == "Complete"
        assert (tmp_path / "out.mov").read_bytes() == b"render"
        assert not project.IsRenderingInProgress()

    @pytest.mark.parametrize(("rate", "size"), [(24.0, ("1080", "1920")), (25.0, ("3840", "2160"))])
    def test_the_queued_record_follows_the_project(
        self, tmp_path: Path, rate: float, size: tuple[str, str]
    ) -> None:
        width, height = size
        project = project_at(rate, timelineResolutionWidth=width, timelineResolutionHeight=height)
        project.pool.CreateEmptyTimeline("t")
        self.queue(project, tmp_path)
        (record,) = project.GetRenderJobList()
        assert (record["FrameRate"], record["FormatWidth"], record["FormatHeight"]) == (
            str(int(rate)),
            int(width),
            int(height),
        )
        assert record["MarkIn"] == 3600 * int(rate)
        assert record["OutputFilename"] == "out.mov"

    def test_the_record_marks_the_whole_timeline(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        place(timeline, START, START + 60)
        self.queue(project, tmp_path)
        (record,) = project.GetRenderJobList()
        assert (record["MarkIn"], record["MarkOut"]) == (START, START + 59)

    @pytest.mark.parametrize(
        ("change", "needle"),
        [
            ({"SelectAllFrames": False}, "marked range without marks"),
            ({"ExportVideo": False}, "without video"),
        ],
    )
    def test_a_job_the_sweep_did_not_try_stops_the_test(
        self,
        project: FakeProject,
        timeline: FakeTimeline,
        tmp_path: Path,
        change: dict[str, object],
        needle: str,
    ) -> None:
        with pytest.raises(AssertionError, match=needle):
            self.queue(project, tmp_path, change)

    def test_an_explicit_size_in_the_settings_wins(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        self.queue(project, tmp_path, {"FormatWidth": 640, "FormatHeight": 360})
        assert project.GetRenderJobList()[0]["FormatWidth"] == 640

    def test_a_failure_is_reported_with_its_error(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        project.render_error = "disk full"
        job = self.queue(project, tmp_path)
        project.StartRendering([job])
        project.GetRenderJobStatus(job)
        assert project.GetRenderJobStatus(job) == {
            "JobStatus": "Failed",
            "CompletionPercentage": 0,
            "Error": "disk full",
        }

    def test_a_job_needs_an_open_timeline(self, project: FakeProject, tmp_path: Path) -> None:
        assert self.queue(project, tmp_path) == ""

    def test_adding_a_job_can_be_refused(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        project.refuse_add_job = True
        assert self.queue(project, tmp_path) == ""
        assert project.GetRenderJobList() == []

    def test_starting_unknown_jobs_or_none_is_refused(self, project: FakeProject) -> None:
        assert not project.StartRendering([])
        assert not project.StartRendering(["nope"])

    def test_a_rendered_file_can_be_replaced_by_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        def custom(shown: FakeTimeline, settings: dict[str, Any], target: Path) -> None:
            target.write_bytes(b"custom")

        project.render_output = custom
        job = self.queue(project, tmp_path)
        project.StartRendering([job])
        project.GetRenderJobStatus(job)
        project.GetRenderJobStatus(job)
        assert (tmp_path / "out.mov").read_bytes() == b"custom"

    @pytest.mark.parametrize(
        ("call", "needle"),
        [
            (lambda p: p.SetCurrentRenderFormatAndCodec("mp4", "H264"), "format mp4/H264"),
            (lambda p: p.SetCurrentRenderMode(0), "render mode 0"),
            (lambda p: p.SetRenderSettings({"Nonsense": 1}), "Nonsense"),
            (lambda p: p.StartRendering(["x"], True), "interactive"),
            (lambda p: p.GetRenderJobStatus("x"), "status of job x"),
        ],
    )
    def test_what_the_sweep_did_not_try_stops_the_test(
        self, project: FakeProject, call: Callable[[FakeProject], object], needle: str
    ) -> None:
        with pytest.raises(AssertionError, match=needle):
            call(project)

    @pytest.mark.parametrize("drop", ["TargetDir", "CustomName", "AudioCodec", "AudioSampleRate"])
    def test_a_job_queued_without_a_required_key_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path, drop: str
    ) -> None:
        project.SetCurrentRenderFormatAndCodec("mov", "ProRes422HQ")
        settings: dict[str, Any] = {
            "SelectAllFrames": True,
            "TargetDir": str(tmp_path),
            "CustomName": "out",
            "ExportVideo": True,
            "ExportAudio": True,
            "AudioCodec": "pcm_s24le",
            "AudioBitDepth": 24,
            "AudioSampleRate": 48000,
        }
        del settings[drop]
        project.SetRenderSettings(settings)
        with pytest.raises(AssertionError, match=f"without {drop}"):
            project.AddRenderJob()

    def test_a_job_before_a_format_was_chosen_stops_the_test(
        self, project: FakeProject, timeline: FakeTimeline, tmp_path: Path
    ) -> None:
        assert project.GetCurrentRenderFormatAndCodec() == {"format": "unknown", "codec": ""}
        with pytest.raises(AssertionError, match="video job with the format"):
            self.queue(project, tmp_path, choose_format=False)

    def test_a_setting_that_is_always_refused_refuses_the_whole_dict(
        self, project: FakeProject
    ) -> None:
        assert not project.SetRenderSettings({"ExportAlpha": True, "CustomName": "x"})
        assert project.render_settings == {}


class TestManager:
    @pytest.fixture
    def manager(self) -> FakeManager:
        return FakeManager({"a": FakeProject("a"), "b": FakeProject("b")}, "a")

    def test_saves_loads_and_exports_are_recorded_in_order(
        self, manager: FakeManager, tmp_path: Path
    ) -> None:
        manager.SaveProject()
        manager.LoadProject("b")
        manager.ExportProject("b", str(tmp_path / "b.drp"), True)
        assert manager.events == ["save", "load b", "export"]
        assert manager.GetCurrentProject() is manager.projects["b"]

    def test_loading_a_project_that_does_not_exist_keeps_the_open_one(
        self, manager: FakeManager
    ) -> None:
        assert manager.LoadProject("nope") is None
        assert manager.GetCurrentProject() is manager.projects["a"]

    @pytest.mark.parametrize(
        ("ok", "writes", "partial", "answer", "written"),
        [
            (True, True, False, True, True),
            (True, False, False, True, False),
            (False, True, False, False, False),
            (False, True, True, False, True),
        ],
    )
    def test_an_export_can_fail_write_nothing_or_leave_a_partial_file(
        self,
        manager: FakeManager,
        tmp_path: Path,
        ok: bool,
        writes: bool,
        partial: bool,
        answer: bool,
        written: bool,
    ) -> None:
        manager.export_ok, manager.export_writes, manager.export_leaves_partial = (
            ok,
            writes,
            partial,
        )
        target = tmp_path / "x.drp"
        assert manager.ExportProject("a", str(target), True) is answer
        assert target.exists() is written

    def test_a_save_can_fail(self, manager: FakeManager) -> None:
        manager.save_ok = False
        assert not manager.SaveProject()


class TestApplication:
    def test_the_application_and_its_project_show_one_page(self) -> None:
        resolve = make_resolve("p")
        resolve.OpenPage("color")
        assert resolve.manager.projects["p"].ui.page == "color"

    def test_a_resolve_made_without_a_page_reads_the_one_of_the_open_project(self) -> None:
        project = FakeProject("p")
        resolve = FakeResolve(FakeManager({"p": project}, "p"))
        resolve.OpenPage("deliver")
        assert project.ui.page == "deliver"

    def test_a_page_the_sweep_did_not_visit_stops_the_test(self) -> None:
        with pytest.raises(AssertionError, match="fusion"):
            make_resolve("p").OpenPage("fusion")

    def test_the_volume_list_has_one_default_and_can_be_given(self) -> None:
        manager = FakeManager({}, None)
        assert FakeResolve(manager).GetMediaStorage().GetMountedVolumeList() == [
            "/home/user/Videos"
        ]
        assert FakeResolve(manager, volumes=["/a"]).GetMediaStorage().GetMountedVolumeList() == [
            "/a"
        ]

    def test_bins_hold_their_clips_with_lengths(self) -> None:
        resolve = make_resolve("p", {"Footage": {"a.mov": 90, "b.mov": 30}, "SFX": {"x.wav": 12}})
        folders = {
            f.GetName(): f for f in resolve.manager.projects["p"].pool.root.GetSubFolderList()
        }
        assert {c.GetName(): c.frames for c in folders["Footage"].GetClipList()} == {
            "a.mov": 90,
            "b.mov": 30,
        }
        assert folders["SFX"].GetClipList()[0].GetClipProperty("Type") == "Audio"

    def test_a_clip_knows_its_type_and_only_a_few_properties(self) -> None:
        resolve = make_resolve("p", {"Footage": {"a.mov": 90}})
        (clip,) = resolve.manager.projects["p"].pool.root.GetSubFolderList()[0].GetClipList()
        assert clip.GetClipProperty("Type") == "Video + Audio"
        with pytest.raises(KeyError):
            clip.GetClipProperty("Codec")

    def test_a_timeline_is_a_pool_item_of_the_type_timeline(self, timeline: FakeTimeline) -> None:
        place(timeline, START, START + 45)
        pool_item = timeline.GetMediaPoolItem()
        assert (pool_item.GetName(), pool_item.frames, pool_item.GetClipProperty("Type")) == (
            "t",
            45,
            "Timeline",
        )


class TestFusionFakes:
    def test_a_written_input_reads_back_and_a_default_fills_the_rest(self) -> None:
        tool = FakeTool("Transform")
        tool.defaults["Size"] = 1.0
        assert tool.SetInput("Angle", 5.0)
        assert (tool.GetInput("Angle"), tool.GetInput("Size"), tool.GetInput("Missing")) == (
            5.0,
            1.0,
            None,
        )

    def test_a_pair_reads_back_as_a_one_based_table(self) -> None:
        tool = FakeTool("Transform")
        tool.SetInput("Center", [0.25, 0.75])
        assert tool.GetInput("Center") == {1: 0.25, 2: 0.75}

    def test_a_refused_input_answers_false_and_a_swallowed_write_is_lost_once(self) -> None:
        tool = FakeTool("Transform")
        tool.refuse, tool.swallow = {"Angle"}, {"Size": 1}
        assert not tool.SetInput("Angle", 1.0)
        assert tool.SetInput("Size", 2.0)
        assert tool.GetInput("Size") is None
        assert tool.SetInput("Size", 3.0)
        assert tool.GetInput("Size") == 3.0

    def test_a_spline_keys_the_current_value_and_is_linear_between_keys(self) -> None:
        tool = FakeTool("Transform")
        tool.SetInput("Angle", 10.0)
        assert tool.AddModifier("Angle", "BezierSpline")
        tool.SetInput("Angle", 30.0, time=20)
        assert [tool.GetInput("Angle", time=t) for t in (0, 10, 20, 99)] == [10.0, 20.0, 30.0, 30.0]
        assert not tool.AddModifier("Size", "Perlin")

    def test_a_spline_can_key_the_default_instead_and_bulge_between_keys(self) -> None:
        tool = FakeTool("Transform")
        tool.defaults["Angle"], tool.keys_default_at_zero, tool.bulge = 1.0, True, 0.5
        tool.SetInput("Angle", 9.0)
        tool.AddModifier("Angle", "BezierSpline")
        tool.SetInput("Angle", 3.0, time=10)
        assert tool.GetInput("Angle", time=0) == 1.0
        assert tool.GetInput("Angle", time=5) == 2.5

    def test_a_rename_shows_in_the_name_unless_refused(self) -> None:
        tool = FakeTool("Transform")
        tool.SetAttrs({"TOOLS_Name": "Move"})
        assert tool.name == "Move"
        tool.refuse_rename = True
        tool.SetAttrs({"TOOLS_Name": "Other"})
        assert tool.GetAttrs()["TOOLS_Name"] == "Move"

    def test_a_connection_is_stored_unless_refused(self) -> None:
        a, b = FakeTool("Transform"), FakeTool("Merge")
        assert b.ConnectInput("Foreground", a)
        assert b.links["Foreground"] is a
        b.refuse = {"Background"}
        assert not b.ConnectInput("Background", a)

    def test_a_fresh_composition_holds_the_template_text_and_the_output(self) -> None:
        comp = FakeComp()
        assert [t.name for t in comp.tools] == ["Template", "MediaOut1"]
        assert comp.named("Template").tool_id == "TextPlus"
        with pytest.raises(KeyError, match="no tool named 'Nope'"):
            comp.named("Nope")

    def test_a_new_transform_starts_centred_and_a_refused_tool_is_none(self) -> None:
        comp = FakeComp()
        comp.refuse_ids = {"Blur"}
        transform = comp.AddTool("Transform")
        assert transform is not None
        assert transform.GetInput("Center") == {1: 0.5, 2: 0.5}
        assert comp.AddTool("Blur") is None
        assert comp.of_kind("Transform") == [transform]
        assert comp.FindTool("nothing") is None

    def test_the_composition_can_set_up_a_misbehaving_tool_before_use(self) -> None:
        comp = FakeComp()
        comp.refuse_rename = True
        comp.on_new_tool = lambda tool: tool.refuse.add("Angle")
        tool = comp.AddTool("Transform")
        assert tool is not None
        assert tool.refuse_rename
        assert not tool.SetInput("Angle", 1.0)
