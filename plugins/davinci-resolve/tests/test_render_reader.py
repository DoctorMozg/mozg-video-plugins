"""Reading the open project into plain values: timelines, volumes, the queue, and a dead handle."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from dvrkit.render_facts import MEASURED_OUTPUT_SPACE, TimelineFacts
from dvrkit.render_reader import (
    NoProjectError,
    SessionReader,
    answering,
)
from render_live import (
    FRAMES,
    Live,
    add_cut,
    add_item,
    build_live,
    give_timelines_settings,
    only_getters,
    queue_job,
    spied,
)
from resolve_fakes import FakeProject

TIMELINE_KEYS = ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate")
OWN_SETTINGS = {
    "timelineResolutionWidth": "1920",
    "timelineResolutionHeight": "1080",
    "timelineFrameRate": "24",
    "colorSpaceOutput": "Rec.2020",
}


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> Live:
    give_timelines_settings(monkeypatch)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


@pytest.fixture
def reader(live: Live) -> SessionReader:
    return SessionReader(live.api)


class DeadResolve:
    """A handle whose Resolve has crashed: every call answers like a call on None."""

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        def call(*args: object) -> None:
            raise TypeError("'NoneType' object is not callable")

        return call


def with_settings(live: Live, **changes: object) -> None:
    live.cut.own_settings = {**OWN_SETTINGS, **changes}  # type: ignore[attr-defined]


class TestConstruction:
    def test_it_needs_a_resolve_object(self) -> None:
        with pytest.raises(ValueError, match="a Resolve object is needed to read from"):
            SessionReader(None)  # type: ignore[arg-type]


class TestProjectName:
    def test_it_names_the_open_project(self, reader: SessionReader) -> None:
        assert reader.project_name() == "real"

    def test_a_project_opened_later_is_read_afresh(self, live: Live, reader: SessionReader) -> None:
        manager = live.fake.manager
        manager.projects["other"] = FakeProject("other")
        manager.current = manager.projects["other"]

        assert reader.project_name() == "other"

    def test_no_open_project_is_said_so(self, live: Live, reader: SessionReader) -> None:
        live.fake.manager.current = None

        with pytest.raises(NoProjectError, match="no project is open in Resolve"):
            reader.project_name()

    @pytest.mark.parametrize("name", ["", "   ", None, 5])
    def test_a_name_that_is_no_name_is_refused(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch, name: object
    ) -> None:
        monkeypatch.setattr(live.project, "GetName", lambda: name)

        with pytest.raises(ResolveError, match="Resolve gave no usable project name"):
            reader.project_name()


class TestTimeline:
    def test_it_reads_a_whole_cut(self, reader: SessionReader) -> None:
        assert reader.timeline("cut") == TimelineFacts(
            name="cut",
            width=1080,
            height=1920,
            rate=30.0,
            frames=FRAMES,
            video_items=1,
            output_space=MEASURED_OUTPUT_SPACE,
            start_frame=108000,
        )

    def test_a_timeline_with_its_own_settings_is_read_by_them(
        self, live: Live, reader: SessionReader
    ) -> None:
        with_settings(live)

        facts = reader.timeline("cut")

        assert (facts.width, facts.height, facts.rate) == (1920, 1080, 24.0)
        assert facts.output_space == "Rec.2020"

    def test_the_timeline_asked_for_is_found_among_several(
        self, live: Live, reader: SessionReader
    ) -> None:
        add_cut(live.project, "final", frames=48)

        assert (reader.timeline("final").frames, reader.timeline("cut").frames) == (48, FRAMES)

    @pytest.mark.parametrize("name", ["Сцена 1 — final", "my cut", "cut (v2) [x]", "a/b"])
    def test_a_name_with_spaces_or_unicode_is_matched_whole(
        self, live: Live, reader: SessionReader, name: str
    ) -> None:
        add_cut(live.project, name, frames=10)

        assert reader.timeline(name).name == name

    @pytest.mark.parametrize("name", ["CUT", "cu", "cut ", " cut", "cut\n"])
    def test_the_match_is_exact(self, reader: SessionReader, name: str) -> None:
        with pytest.raises(ResolveError, match="is not in project 'real'"):
            reader.timeline(name)

    def test_a_missing_timeline_is_named_with_its_project(self, reader: SessionReader) -> None:
        with pytest.raises(ResolveError) as raised:
            reader.timeline("nope")

        assert str(raised.value) == "timeline 'nope' is not in project 'real'"

    def test_a_project_without_timelines_has_none_to_give(
        self, live: Live, reader: SessionReader
    ) -> None:
        live.project.timelines.clear()

        with pytest.raises(ResolveError, match="timeline 'cut' is not in project"):
            reader.timeline("cut")

    @pytest.mark.parametrize("name", ["", "  ", None, 5])
    def test_a_name_that_is_no_name_is_refused(self, reader: SessionReader, name: object) -> None:
        with pytest.raises(ValueError, match="the timeline name"):
            reader.timeline(name)  # type: ignore[arg-type]

    def test_timelines_are_asked_for_by_their_numbers_from_one(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[int] = []
        real = live.project.GetTimelineByIndex

        def note(index: int) -> Any:  # noqa: ANN401
            asked.append(index)
            return real(index)

        monkeypatch.setattr(live.project, "GetTimelineByIndex", note)
        add_cut(live.project, "second", frames=30)

        with pytest.raises(ResolveError, match="is not in project"):
            reader.timeline("absent")

        assert asked == [1, 2]

    def test_a_gap_in_the_timeline_list_is_skipped(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real = live.project.GetTimelineByIndex
        monkeypatch.setattr(
            live.project, "GetTimelineByIndex", lambda i: None if i == 1 else real(i)
        )
        add_cut(live.project, "second", frames=30)
        monkeypatch.setattr(live.project, "GetTimelineCount", lambda: 2)

        assert reader.timeline("second").frames == 30


class TestTimelineSettings:
    @pytest.mark.parametrize(
        ("rate", "expected"),
        [(30, 30.0), (23.976, 23.976), ("23.976", 23.976), ("29.97", 29.97), ("1e1", 10.0)],
    )
    def test_the_rate_comes_as_a_number_or_as_text(
        self, live: Live, reader: SessionReader, rate: object, expected: float
    ) -> None:
        with_settings(live, timelineFrameRate=rate)

        assert reader.timeline("cut").rate == expected

    @pytest.mark.parametrize("value", ["1080", 1080, 1080.0, "1080.0", " 1080 "])
    def test_a_size_comes_as_a_number_or_as_text(
        self, live: Live, reader: SessionReader, value: object
    ) -> None:
        with_settings(live, timelineResolutionWidth=value)

        assert reader.timeline("cut").width == 1080

    @pytest.mark.parametrize("key", TIMELINE_KEYS)
    @pytest.mark.parametrize("value", [None, "", "abc", "nan", "inf", "-inf", True, [], {}])
    def test_a_setting_that_is_no_number_names_itself(
        self, live: Live, reader: SessionReader, key: str, value: object
    ) -> None:
        with_settings(live, **{key: value})

        with pytest.raises(ResolveError, match=rf"timeline 'cut' states no usable {key}"):
            reader.timeline("cut")

    @pytest.mark.parametrize("key", TIMELINE_KEYS)
    def test_a_setting_that_is_missing_names_itself(
        self, live: Live, reader: SessionReader, key: str
    ) -> None:
        live.cut.own_settings = {k: v for k, v in OWN_SETTINGS.items() if k != key}  # type: ignore[attr-defined]

        with pytest.raises(ResolveError, match=rf"states no usable {key}: Resolve gave None"):
            reader.timeline("cut")

    @pytest.mark.parametrize("key", TIMELINE_KEYS[:2])
    @pytest.mark.parametrize("value", ["1080.5", 1080.25, "0.5"])
    def test_a_size_that_is_not_whole_is_refused(
        self, live: Live, reader: SessionReader, key: str, value: object
    ) -> None:
        with_settings(live, **{key: value})

        with pytest.raises(ResolveError, match=rf"states no whole number for {key}"):
            reader.timeline("cut")

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"timelineResolutionWidth": "0"}, "the timeline width must be a whole number, 1"),
            ({"timelineResolutionHeight": "-5"}, "the timeline height must be a whole number, 1"),
            ({"timelineResolutionWidth": "70000"}, "the timeline width must be at most 65536"),
            ({"timelineFrameRate": "0"}, "the timeline frame rate must be a positive number"),
            ({"timelineFrameRate": "-24"}, "the timeline frame rate must be a positive number"),
            ({"timelineFrameRate": "1001"}, "the timeline frame rate must be at most 1000"),
        ],
    )
    def test_facts_that_no_master_can_match_are_refused_with_the_reason(
        self, live: Live, reader: SessionReader, changes: dict[str, str], why: str
    ) -> None:
        with_settings(live, **changes)

        with pytest.raises(ResolveError, match=f"states facts that no master can match: {why}"):
            reader.timeline("cut")

    @pytest.mark.parametrize("settings", [None, "settings", [("a", 1)], 5])
    def test_settings_that_are_no_mapping_are_refused(
        self,
        live: Live,
        reader: SessionReader,
        monkeypatch: pytest.MonkeyPatch,
        settings: object,
    ) -> None:
        monkeypatch.setattr(live.cut, "GetSettings", lambda: settings, raising=False)

        with pytest.raises(ResolveError, match="Resolve gave no settings for timeline 'cut'"):
            reader.timeline("cut")

    @pytest.mark.parametrize("space", [None, 5, ["Rec.709"]])
    def test_an_output_space_that_is_no_text_reads_as_not_stated(
        self, live: Live, reader: SessionReader, space: object
    ) -> None:
        with_settings(live, colorSpaceOutput=space)

        assert reader.timeline("cut").output_space == ""

    def test_an_output_space_that_is_left_out_reads_as_not_stated(
        self, live: Live, reader: SessionReader
    ) -> None:
        live.cut.own_settings = {k: v for k, v in OWN_SETTINGS.items() if k != "colorSpaceOutput"}  # type: ignore[attr-defined]

        assert reader.timeline("cut").output_space == ""


class TestFrames:
    def test_an_empty_timeline_has_no_frames_and_no_clips(
        self, live: Live, reader: SessionReader
    ) -> None:
        live.project.pool.CreateEmptyTimeline("empty")

        facts = reader.timeline("empty")

        assert (facts.frames, facts.video_items) == (0, 0)

    def test_the_length_is_the_end_less_the_start_of_the_timeline(
        self, live: Live, reader: SessionReader
    ) -> None:
        timeline = live.project.pool.CreateEmptyTimeline("late")
        add_item(timeline, "video", 1, 24, 100)

        assert reader.timeline("late").frames == 100

    def test_an_end_before_the_start_is_refused(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.cut, "GetEndFrame", lambda: live.cut.GetStartFrame() - 5)

        with pytest.raises(ResolveError, match="the timeline length in frames must be a whole"):
            reader.timeline("cut")

    def test_sound_only_makes_a_timeline_with_no_video_clip(
        self, live: Live, reader: SessionReader
    ) -> None:
        timeline = live.project.pool.CreateEmptyTimeline("sound")
        add_item(timeline, "audio", 1, 0, 240)

        facts = reader.timeline("sound")

        assert (facts.frames, facts.video_items) == (240, 0)

    def test_transitions_are_no_clips(self, live: Live, reader: SessionReader) -> None:
        timeline = live.project.pool.CreateEmptyTimeline("fade")
        add_item(timeline, "video", 1, 0, 100)
        add_item(timeline, "transition", 1, 90, 110)

        assert reader.timeline("fade").video_items == 1

    def test_every_video_track_is_counted(self, live: Live, reader: SessionReader) -> None:
        timeline = live.project.pool.CreateEmptyTimeline("layers")
        timeline.AddTrack("video")
        timeline.AddTrack("video")
        for track, first in ((1, 0), (1, 100), (2, 0), (3, 50)):
            add_item(timeline, "video", track, first, first + 40)

        assert reader.timeline("layers").video_items == 4

    def test_a_clip_on_an_upper_track_alone_is_a_video_clip(
        self, live: Live, reader: SessionReader
    ) -> None:
        timeline = live.project.pool.CreateEmptyTimeline("upper")
        timeline.AddTrack("video")
        add_item(timeline, "video", 2, 0, 40)

        assert reader.timeline("upper").video_items == 1

    def test_a_track_count_that_is_no_number_is_a_dead_handle(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.cut, "GetTrackCount", lambda kind: None)

        with pytest.raises(ResolveError, match="Resolve stopped answering while reading timeline"):
            reader.timeline("cut")


class TestVolumes:
    def test_the_mounted_volumes_come_as_text(self, live: Live, reader: SessionReader) -> None:
        assert reader.volumes() == [str(live.volume)]

    def test_several_volumes_keep_their_order(self, live: Live, reader: SessionReader) -> None:
        live.fake.storage.volumes = ["/b", "/a", "/mnt/render"]

        assert reader.volumes() == ["/b", "/a", "/mnt/render"]

    def test_none_mounted_is_an_empty_list(self, live: Live, reader: SessionReader) -> None:
        live.fake.storage.volumes = []

        assert reader.volumes() == []

    @pytest.mark.parametrize("answer", [None, []])
    def test_no_list_is_an_empty_list(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch, answer: object
    ) -> None:
        monkeypatch.setattr(live.fake.storage, "GetMountedVolumeList", lambda: answer)

        assert reader.volumes() == []

    def test_no_storage_object_is_an_empty_list(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.fake, "GetMediaStorage", lambda: None)

        assert reader.volumes() == []

    def test_a_path_object_is_made_text(
        self, live: Live, reader: SessionReader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(live.fake.storage, "GetMountedVolumeList", lambda: [Path("/x y")])

        assert reader.volumes() == ["/x y"]


class TestRendering:
    def test_an_idle_resolve_does_not_render(self, reader: SessionReader) -> None:
        assert reader.rendering() is False

    def test_a_started_job_is_a_render_in_progress(self, live: Live, reader: SessionReader) -> None:
        queue_job(live, start=True)

        assert reader.rendering() is True

    def test_a_queued_job_that_never_started_is_no_render(
        self, live: Live, reader: SessionReader
    ) -> None:
        queue_job(live)

        assert reader.rendering() is False

    @pytest.mark.parametrize(("answer", "expected"), [(1, True), (0, False), (None, False)])
    def test_any_answer_is_made_a_bool(
        self,
        live: Live,
        reader: SessionReader,
        monkeypatch: pytest.MonkeyPatch,
        answer: object,
        expected: bool,
    ) -> None:
        monkeypatch.setattr(live.project, "IsRenderingInProgress", lambda: answer)

        assert reader.rendering() is expected

    def test_no_open_project_cannot_say(self, live: Live, reader: SessionReader) -> None:
        live.fake.manager.current = None

        with pytest.raises(NoProjectError):
            reader.rendering()


class TestPurity:
    def test_reading_everything_calls_only_getters_and_changes_nothing(self, live: Live) -> None:
        add_cut(live.project, "second", frames=48)
        job = queue_job(live)
        live.project.current = live.cut
        page = live.fake.GetCurrentPage()
        settings = dict(live.project.settings)
        spy, calls = spied(live.fake)
        reader = SessionReader(spy)

        reader.project_name()
        reader.timeline("second")
        reader.volumes()
        reader.rendering()
        reader.records()
        reader.jobs()
        reader.status_of(job)

        assert calls
        assert only_getters(calls)
        assert live.project.current is live.cut
        assert live.fake.GetCurrentPage() == page
        assert live.project.settings == settings


class TestDeadHandle:
    @pytest.mark.parametrize(
        ("read", "doing"),
        [
            (lambda reader: reader.project_name(), "reading the project name"),
            (lambda reader: reader.timeline("cut"), "reading timeline 'cut'"),
            (lambda reader: reader.volumes(), "listing the Media Storage volumes"),
            (lambda reader: reader.rendering(), "asking whether Resolve renders"),
            (lambda reader: reader.records(), "reading the render queue"),
            (lambda reader: reader.jobs(), "reading the render queue"),
            (lambda reader: reader.status_of("j"), "reading the status of job 'j'"),
        ],
    )
    def test_every_read_says_what_it_was_doing(
        self, read: Callable[[SessionReader], object], doing: str
    ) -> None:
        reader = SessionReader(DeadResolve())  # type: ignore[arg-type]

        with pytest.raises(ResolveError) as raised:
            read(reader)

        assert str(raised.value) == (
            f"Resolve stopped answering while {doing} "
            "(TypeError: 'NoneType' object is not callable)"
        )
        assert isinstance(raised.value.__cause__, TypeError)

    def test_a_failure_is_logged_as_an_error(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.ERROR), pytest.raises(ResolveError):
            answering("testing", lambda: 1 / 0)

        assert "Resolve broke off while testing: ZeroDivisionError" in caplog.text

    def test_a_resolve_error_passes_through_untouched(self) -> None:
        error = ResolveError("already said")

        def fail() -> None:
            raise error

        with pytest.raises(ResolveError) as raised:
            answering("testing", fail)

        assert raised.value is error

    def test_an_answer_passes_through(self) -> None:
        assert answering("testing", lambda: [1, 2]) == [1, 2]
