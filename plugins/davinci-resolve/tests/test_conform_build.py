"""Building a plan in Resolve: the import of its files, the timeline and its audio tracks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from conform_apply_docs import (
    FULL,
    PROJECT_NAME,
    CallLog,
    InsertSpec,
    PlanFiles,
    PlanSpec,
    ShotSpec,
    StemSpec,
    World,
    answer_instead,
    change_answer,
)
from dvrkit.conform_apply import ConformApplier, InputRefused
from dvrkit.conform_build import (
    MAX_AUDIO_TRACKS,
    BuildError,
    ClipImporter,
    LutShelf,
    TimelineBuilder,
    audio_track_problem,
)
from dvrkit.conform_model import SCALING_SETTING, ConformPlan
from dvrkit.manifest_checks import Finding
from dvrkit.names import RunNames
from dvrkit.stage import RunStage
from resolve_fakes import FakePool, FakeTimeline, as_api

GOOD = {"Type": "Video + Audio", "Frames": "24", "FPS": 24.0}
NO_SOUND = ShotSpec("a", 24, sound=False)
TOO_HIGH = "the plan uses audio track 33, and this command adds at most 32"
CUBE = "LUT_3D_SIZE 2\n" + "0 0 0\n1 1 1\n" * 4
LUT_NAME = f"claude_looks/look_{hashlib.sha256(CUBE.encode()).hexdigest()[:10]}.cube"
EPISODE = PlanSpec(
    shots=(ShotSpec("series.intro"), ShotSpec("a"), ShotSpec("series.outro")),
    inserts=(InsertSpec("i", 30),),
    look=CUBE,
    framed=True,
)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@dataclass(frozen=True)
class StubClip:
    properties: dict[str, object]

    def GetClipProperty(self, key: str) -> object:
        return self.properties[key]


class Importing:
    """The importer over a pool that answers each ImportMedia call with the next prepared list."""

    def __init__(self, plan: ConformPlan, *answers: list[StubClip | None] | None) -> None:
        self.findings: list[Finding] = []
        self._answers = iter(answers)
        self.importer = ClipImporter(as_api(self), plan, self.findings)

    def ImportMedia(self, paths: list[str]) -> list[StubClip | None] | None:
        return next(self._answers)

    def run(self) -> dict[str, Any]:
        return self.importer.import_all()


def without_audio_tracks(timeline: FakeTimeline) -> FakeTimeline:
    timeline.tracks["audio"] = 0
    return timeline


def positions(log: CallLog, name: str) -> list[int]:
    return [number for number, called in enumerate(log.names) if called == name]


def with_channels(files: PlanFiles, **channels: int | None) -> PlanFiles:
    """The same plan with these channel counts, by media id (`shot_a`, `stem_v`)."""
    by_key = {name.replace("_", ":", 1): count for name, count in channels.items()}
    media = tuple(
        replace(item, audio_channels=by_key.get(item.key, item.audio_channels))
        for item in files.plan.media
    )
    return replace(files, plan=replace(files.plan, media=media))


@pytest.fixture
def one_shot(world: World) -> PlanFiles:
    return world.plan(PlanSpec(shots=(ShotSpec("a", 24),)))


@pytest.fixture
def with_voice(world: World) -> PlanFiles:
    return world.plan(PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24),)))


class TestImportedFiles:
    def test_each_file_is_imported_on_its_own_as_a_plain_path(self, world: World) -> None:
        plan = world.plan(FULL).plan
        ClipImporter(world.connect(PROJECT_NAME).pool, plan, []).import_all()
        assert world.log.arguments("ImportMedia") == [([item.path],) for item in plan.media]

    def test_the_clips_come_back_by_their_media_key(self, world: World) -> None:
        plan = world.plan(FULL).plan
        clips = ClipImporter(world.connect(PROJECT_NAME).pool, plan, []).import_all()
        names = {key: clip.GetName() for key, clip in clips.items()}
        assert names == {
            "shot:a": "a.mov",
            "shot:b": "b.mov",
            "stem:v": "v.wav",
            "stem:m": "m.wav",
        }

    def test_a_file_that_two_shots_read_is_imported_once(self, world: World) -> None:
        shots = (ShotSpec("a", 24), ShotSpec("b", 24, source_in=24, file="a.mov"))
        plan = world.plan(PlanSpec(shots=shots)).plan
        clips = ClipImporter(world.connect(PROJECT_NAME).pool, plan, []).import_all()
        assert len(world.log.arguments("ImportMedia")) == 1
        assert clips["shot:a"] is clips["shot:b"]

    def test_a_file_resolve_skips_without_a_word_stops_the_build(
        self, world: World, one_shot: PlanFiles
    ) -> None:
        world.project.pool.unreadable.add(one_shot.plan.media[0].path)
        with pytest.raises(BuildError, match=r"Resolve did not import shot:a from '.*a\.mov': it"):
            ClipImporter(world.connect(PROJECT_NAME).pool, one_shot.plan, []).import_all()

    @pytest.mark.parametrize(
        ("answer", "count"),
        [(None, 0), ([], 0), ([None], 1), ([StubClip(GOOD), StubClip(GOOD)], 2)],
        ids=["no-list", "nothing", "a-none", "two-clips"],
    )
    def test_an_answer_that_is_not_exactly_one_clip_names_how_many_came(
        self, one_shot: PlanFiles, answer: list[StubClip | None] | None, count: int
    ) -> None:
        with pytest.raises(BuildError, match=rf"it answered {count} clip\(s\) for one file"):
            Importing(one_shot.plan, answer).run()

    @pytest.mark.parametrize(
        ("properties", "message"),
        [
            ({**GOOD, "Type": "Audio"}, r"is a video, but Resolve made a 'Audio' clip of it"),
            ({**GOOD, "Type": "Subtitle"}, r"is a video, but Resolve made a 'Subtitle' clip"),
            (
                {**GOOD, "Type": "Video"},
                r"has sound in the plan, but Resolve imported it without "
                r"\(ledger media-pool-aac-input-silent\): run dvr-prepare",
            ),
        ],
        ids=["audio", "subtitle", "silent"],
    )
    def test_a_video_that_resolve_took_for_something_else_stops_the_build(
        self, one_shot: PlanFiles, properties: dict[str, object], message: str
    ) -> None:
        with pytest.raises(BuildError, match=message):
            Importing(one_shot.plan, [StubClip(properties)]).run()

    def test_a_video_without_sound_in_the_plan_may_come_in_without_sound(
        self, world: World
    ) -> None:
        plan = world.plan(PlanSpec(shots=(NO_SOUND,))).plan
        clips = Importing(plan, [StubClip({**GOOD, "Type": "Video"})]).run()
        assert list(clips) == ["shot:a"]

    def test_a_sound_file_must_come_in_as_audio_and_nothing_else_is_read(
        self, with_voice: PlanFiles
    ) -> None:
        clips = Importing(with_voice.plan, [StubClip(GOOD)], [StubClip({"Type": "Audio"})]).run()
        assert list(clips) == ["shot:a", "stem:v"]

    def test_a_sound_file_that_came_in_as_a_video_stops_the_build(
        self, with_voice: PlanFiles
    ) -> None:
        importing = Importing(with_voice.plan, [StubClip(GOOD)], [StubClip(GOOD)])
        with pytest.raises(
            BuildError, match=r"stem:v .* is a sound file, but Resolve made a 'Video \+ Audio' clip"
        ):
            importing.run()

    @pytest.mark.parametrize("frames", ["24", "24.0", 24, 24.0, "500"])
    def test_a_clip_with_all_the_frames_the_plan_reads_is_accepted(
        self, one_shot: PlanFiles, frames: object
    ) -> None:
        assert Importing(one_shot.plan, [StubClip({**GOOD, "Frames": frames})]).run()

    @pytest.mark.parametrize(
        ("frames", "shown"),
        [("abc", "'abc'"), (None, "None"), ("inf", "'inf'"), ("nan", "'nan'"), ("", "''")],
    )
    def test_a_frame_count_that_is_no_number_is_named(
        self, one_shot: PlanFiles, frames: object, shown: str
    ) -> None:
        with pytest.raises(BuildError, match=f"Resolve reports {shown} as the frames of shot:a"):
            Importing(one_shot.plan, [StubClip({**GOOD, "Frames": frames})]).run()

    def test_a_clip_shorter_than_the_plan_reads_stops_the_build(self, one_shot: PlanFiles) -> None:
        importing = Importing(one_shot.plan, [StubClip({**GOOD, "Frames": "23"})])
        with pytest.raises(
            BuildError,
            match=r"Resolve counts 23 frames in shot:a .*, but the plan reads up to frame 24",
        ):
            importing.run()

    def test_each_shot_of_a_shared_file_is_held_to_the_frames_it_reads(self, world: World) -> None:
        shots = (ShotSpec("a", 24), ShotSpec("b", 24, source_in=24, file="a.mov"))
        plan = world.plan(PlanSpec(shots=shots)).plan
        with pytest.raises(BuildError, match=r"counts 30 frames in shot:b .*up to frame 48"):
            Importing(plan, [StubClip({**GOOD, "Frames": "30"})]).run()

    def test_a_media_entry_that_two_segments_read_is_held_to_the_furthest_frame(
        self, world: World
    ) -> None:
        plan = world.plan(PlanSpec(shots=(ShotSpec("a", 24, source_in=24), ShotSpec("b", 24)))).plan
        first, second = plan.segments
        shared = replace(plan, segments=(first, replace(second, media_key="shot:a")))
        with pytest.raises(BuildError, match=r"counts 30 frames in shot:a .*up to frame 48"):
            Importing(shared, [StubClip({**GOOD, "Frames": "30"})], [StubClip(GOOD)]).run()

    def test_a_file_no_segment_reads_needs_no_frames(self, one_shot: PlanFiles) -> None:
        unread = replace(one_shot.plan.media[0], key="shot:z", path="/media/z.mov")
        plan = replace(one_shot.plan, media=(*one_shot.plan.media, unread))
        assert Importing(plan, [StubClip(GOOD)], [StubClip({**GOOD, "Frames": "1"})]).run()

    @pytest.mark.parametrize("read", [24.0, "24", 24.005, "n/a", None])
    def test_a_rate_that_matches_or_cannot_be_read_gives_no_finding(
        self, one_shot: PlanFiles, read: object
    ) -> None:
        importing = Importing(one_shot.plan, [StubClip({**GOOD, "FPS": read})])
        importing.run()
        assert importing.findings == []

    def test_a_rate_exactly_at_the_tolerance_gives_no_finding(
        self, one_shot: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 0.5 and 24.5 are exact in binary; a difference of exactly 0.01 cannot be built.
        monkeypatch.setattr("dvrkit.conform_build.RATE_TOLERANCE", 0.5)
        importing = Importing(one_shot.plan, [StubClip({**GOOD, "FPS": 24.5})])
        importing.run()
        assert importing.findings == []

    @pytest.mark.parametrize("read", [23.976, "25", 24.02])
    def test_another_rate_is_a_warning_at_the_place_of_the_file(
        self, one_shot: PlanFiles, read: object
    ) -> None:
        importing = Importing(one_shot.plan, [StubClip({**GOOD, "FPS": read})])
        importing.run()
        assert importing.findings == [
            Finding(
                "warn",
                "clip_rate_differs",
                "/media/0",
                f"Resolve reads {float(str(read)):g} fps for shot:a, the plan says 24",
            )
        ]

    def test_a_fractional_rate_of_the_plan_is_compared_as_the_number_it_is(
        self, one_shot: PlanFiles
    ) -> None:
        media = replace(one_shot.plan.media[0], fps="30000/1001")
        plan = replace(one_shot.plan, media=(media,))
        importing = Importing(plan, [StubClip({**GOOD, "FPS": 29.97})])
        importing.run()
        assert importing.findings == []


class TestBuilderArguments:
    def test_a_plan_that_is_not_a_plan_is_refused(self, world: World) -> None:
        session = world.connect(PROJECT_NAME)
        stage = RunStage(session, RunNames("r1"), ())
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            TimelineBuilder(session, stage, "plan", Path("p.srt"))  # type: ignore[arg-type]

    def test_the_audio_tracks_of_something_that_is_no_plan_cannot_be_asked_for(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            audio_track_problem("plan")  # type: ignore[arg-type]

    def test_a_caption_file_that_is_not_a_path_is_refused(
        self, world: World, one_shot: PlanFiles
    ) -> None:
        session = world.connect(PROJECT_NAME)
        stage = RunStage(session, RunNames("r1"), ())
        with pytest.raises(ValueError, match=r"srt_path must be a Path, got 'p.srt'"):
            TimelineBuilder(session, stage, one_shot.plan, "p.srt")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("tracks", "problem"),
        [
            ((), None),
            ((2,), None),
            ((MAX_AUDIO_TRACKS,), None),
            ((MAX_AUDIO_TRACKS + 1,), TOO_HIGH),
            ((2, MAX_AUDIO_TRACKS + 1), TOO_HIGH),
        ],
    )
    def test_a_plan_that_needs_more_audio_tracks_than_the_limit_is_named(
        self, world: World, tracks: tuple[int, ...], problem: str | None
    ) -> None:
        stems = tuple(StemSpec(f"s{n}", 0, 24, track=track) for n, track in enumerate(tracks))
        spec = PlanSpec(shots=(ShotSpec("a"),), stems=stems)
        assert audio_track_problem(world.plan(spec).plan) == problem

    def test_the_builder_refuses_such_a_plan_before_it_touches_resolve(self, world: World) -> None:
        spec = PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24, track=33),))
        with pytest.raises(ValueError, match="audio track 33"):
            world.builder(world.plan(spec))
        assert world.log.calls == []


class TestTimeline:
    def test_the_settings_are_set_in_the_order_the_plan_lists_them(self, world: World) -> None:
        files = world.plan(FULL)
        world.build(files)
        assert world.log.arguments("SetSetting") == list(files.plan.settings)

    def test_every_setting_is_set_before_the_first_clip_lands(self, world: World) -> None:
        world.build(world.plan(FULL))
        assert max(positions(world.log, "SetSetting")) < min(
            positions(world.log, "AppendToTimeline")
        )

    def test_the_timeline_is_named_for_the_run_and_made_the_current_one(self, world: World) -> None:
        world.build(world.plan(), "k7")
        assert world.project.current is world.timeline("k7")
        assert world.log.arguments("CreateEmptyTimeline") == [("dvr k7 conform",)]
        assert len(world.log.arguments("SetCurrentTimeline")) == 1

    @pytest.mark.parametrize(
        ("key", "value", "message"),
        [
            (
                "timelineResolutionWidth",
                "1920",
                r"Resolve refused the timeline setting timelineResolutionWidth='1920'$",
            ),
            (
                "timelineFrameRate",
                "24",
                r"Resolve refused the timeline setting timelineFrameRate='24': the frame rate of "
                r"a project is fixed by its first timeline \(ledger timeline-frame-rate-fixed\); "
                r"plan again at the rate the project uses$",
            ),
            (
                "timelineInputResMismatchBehavior",
                "scaleToCrop",
                r"Resolve refused the timeline setting "
                r"timelineInputResMismatchBehavior='scaleToCrop'$",
            ),
        ],
    )
    def test_a_refused_setting_is_named_and_the_rate_comes_with_its_reason(
        self,
        world: World,
        monkeypatch: pytest.MonkeyPatch,
        key: str,
        value: str,
        message: str,
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "SetSetting", False, when=lambda k, v: k == key)
        with pytest.raises(BuildError, match=message):
            world.build(world.plan())

    @pytest.mark.parametrize(
        ("key", "planned"),
        [
            ("timelineResolutionWidth", "1920"),
            ("timelineResolutionHeight", "1080"),
            ("timelineFrameRate", "24"),
            ("timelineInputResMismatchBehavior", "scaleToCrop"),
        ],
    )
    def test_a_setting_that_reads_back_differently_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch, key: str, planned: str
    ) -> None:
        answer_instead(
            monkeypatch, FakeTimeline, "GetSetting", "999", when=lambda asked: asked == key
        )
        with pytest.raises(
            BuildError, match=f"the timeline reads {key}='999' after it was set to '{planned}'"
        ):
            world.build(world.plan())

    def test_the_scaling_of_off_size_takes_is_set_and_read_back(self, world: World) -> None:
        world.build(world.plan())

        assert world.log.arguments("SetSetting")[-1] == (SCALING_SETTING, "scaleToCrop")
        assert (SCALING_SETTING,) in world.log.arguments("GetSetting")
        assert world.timeline().format[SCALING_SETTING] == "scaleToCrop"

    def test_a_plan_written_before_the_fit_leaves_the_scaling_alone(self, world: World) -> None:
        world.build(world.plan(PlanSpec(fit=None)))

        assert SCALING_SETTING not in [key for key, _ in world.log.arguments("SetSetting")]
        assert (SCALING_SETTING,) not in world.log.arguments("GetSetting")

    def test_a_timeline_resolve_does_not_make_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(monkeypatch, FakePool, "CreateEmptyTimeline", None)
        builder, error = world.failing_build(world.plan())
        assert str(error) == "Resolve refused to create the timeline 'dvr r1 conform'"
        assert builder.progress.timeline is None

    def test_a_start_frame_that_is_no_number_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "GetStartFrame", None)
        _, error = world.failing_build(world.plan())
        assert str(error) == "Resolve reported None for the start frame of the timeline"


class TestAudioTracks:
    def test_tracks_are_added_up_to_the_highest_one_the_plan_uses(self, world: World) -> None:
        world.build(world.plan(FULL))
        assert world.timeline().GetTrackCount("audio") == 3
        assert world.log.arguments("AddTrack") == [
            ("audio", "mono"),
            ("audio", "mono"),
            ("subtitle",),
        ]

    @pytest.mark.parametrize(
        ("answer", "message"),
        [
            (False, "Resolve refused to add an audio track as mono"),
            (True, "adding an audio track took the count from 1 to 1"),
        ],
        ids=["refused", "no-growth"],
    )
    def test_a_track_that_does_not_come_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch, answer: bool, message: str
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "AddTrack", answer)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == message

    def test_a_call_that_adds_two_tracks_at_once_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = FakeTimeline.AddTrack
        monkeypatch.setattr(
            FakeTimeline,
            "AddTrack",
            lambda self, *args: original(self, *args) and original(self, *args),
        )
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == "adding an audio track took the count from 1 to 3"

    def test_a1_is_made_when_the_new_timeline_comes_without_an_audio_track(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        change_answer(monkeypatch, FakePool, "CreateEmptyTimeline", without_audio_tracks)
        world.build(world.plan())
        assert world.timeline().GetTrackCount("audio") == 1

    @pytest.mark.parametrize(("answer", "shown"), [(None, "None"), ("three", "'three'")])
    def test_a_count_that_is_no_number_stops_the_build(
        self, world: World, monkeypatch: pytest.MonkeyPatch, answer: object, shown: str
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "GetTrackCount", answer)
        _, error = world.failing_build(world.plan(FULL))
        assert str(error) == f"Resolve reported {shown} for the number of audio tracks"


class TestAudioLayouts:
    @pytest.mark.parametrize(("channels", "subtype"), [(1, "mono"), (2, "stereo")])
    def test_a_track_is_added_with_the_layout_of_its_sound(
        self, world: World, with_voice: PlanFiles, channels: int, subtype: str
    ) -> None:
        world.build(with_channels(with_voice, stem_v=channels))
        assert world.log.arguments("AddTrack") == [("audio", subtype)]
        assert world.timeline().GetTrackSubType("audio", 2) == subtype

    def test_every_added_track_is_read_back_right_after_it_comes(self, world: World) -> None:
        world.build(world.plan(FULL))
        assert world.log.arguments("GetTrackSubType") == [("audio", 2), ("audio", 3)]
        assert positions(world.log, "GetTrackSubType")[0] < positions(world.log, "AddTrack")[1]

    def test_a_track_without_sound_is_added_without_a_layout(self, world: World) -> None:
        spec = PlanSpec(shots=(ShotSpec("a"),), stems=(StemSpec("v", 0, 24, track=3),))
        world.build(world.plan(spec))
        assert world.log.arguments("AddTrack") == [("audio",), ("audio", "mono")]
        assert world.log.arguments("GetTrackSubType") == [("audio", 3)]

    def test_a1_made_for_a_timeline_without_audio_tracks_takes_the_layout_of_the_pictures(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        change_answer(monkeypatch, FakePool, "CreateEmptyTimeline", without_audio_tracks)
        world.build(world.plan())
        assert world.log.arguments("AddTrack") == [("audio", "stereo")]

    @pytest.mark.parametrize(("answer", "shown"), [("mono", "'mono'"), (None, "None")])
    def test_a_track_that_reads_another_layout_stops_the_build(
        self,
        world: World,
        with_voice: PlanFiles,
        monkeypatch: pytest.MonkeyPatch,
        answer: object,
        shown: str,
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "GetTrackSubType", answer)
        _, error = world.failing_build(with_channels(with_voice, stem_v=2))
        assert str(error) == (
            f"A2 was added as stereo, but Resolve reads it as {shown}, so its clips would not "
            "play in their own channel layout"
        )

    def test_the_layout_is_read_back_in_any_case(
        self, world: World, with_voice: PlanFiles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer_instead(monkeypatch, FakeTimeline, "GetTrackSubType", "Stereo")
        world.build(with_channels(with_voice, stem_v=2))
        assert world.timeline().GetTrackCount("audio") == 2

    @pytest.mark.parametrize(
        ("channels", "problem"),
        [
            pytest.param(
                {"stem_w": 2},
                "A2 plays sound of 1 and 2 channels (stem:v 1 ch, stem:w 2 ch), and one track "
                "takes one channel layout",
                id="mixed",
            ),
            pytest.param(
                {"shot_a": None},
                "A1 plays shot:a, whose channel count is unknown, so the track cannot be added "
                "as mono or stereo: plan again from a probed file",
                id="unknown",
            ),
        ],
    )
    def test_a_track_no_single_layout_fits_is_refused_before_resolve_is_touched(
        self, world: World, channels: dict[str, int | None], problem: str
    ) -> None:
        stems = (StemSpec("v", 0, 12), StemSpec("w", 12, 12))
        files = with_channels(world.plan(PlanSpec(shots=(ShotSpec("a"),), stems=stems)), **channels)
        assert audio_track_problem(files.plan) == problem
        with pytest.raises(ValueError, match=r"^A\d plays"):
            world.builder(files)
        assert world.log.calls == []


class TestSeriesLook:
    def test_each_picture_and_insert_of_the_episode_carries_the_lut_and_the_series_clips_not(
        self, world: World
    ) -> None:
        builder = world.build(world.plan(EPISODE))

        timeline = world.timeline()
        found = [
            (item.clip, item.lut)
            for track in (1, 2)
            for item in timeline.GetItemListInTrack("video", track)
        ]
        assert found == [
            ("series.intro.mov", ""),
            ("a.mov", LUT_NAME),
            ("series.outro.mov", ""),
            ("i.mov", LUT_NAME),
        ]
        assert (builder.progress.look, builder.progress.graded) == (LUT_NAME, 2)

    def test_a_shot_marked_graded_keeps_its_own_grade_and_the_rest_take_the_lut(
        self, world: World
    ) -> None:
        builder = world.build(world.plan(replace(EPISODE, graded=("a",))))

        timeline = world.timeline()
        found = [
            (item.clip, item.lut)
            for track in (1, 2)
            for item in timeline.GetItemListInTrack("video", track)
        ]
        assert found == [
            ("series.intro.mov", ""),
            ("a.mov", ""),
            ("series.outro.mov", ""),
            ("i.mov", LUT_NAME),
        ]
        assert builder.progress.graded == 1

    def test_the_lut_is_copied_into_resolves_folder_under_a_name_of_its_text(
        self, world: World
    ) -> None:
        world.build(world.plan(EPISODE))

        assert (world.luts.root / LUT_NAME).read_text(encoding="ascii") == CUBE

    def test_the_list_is_refreshed_on_the_colour_page_and_settles_before_the_first_lut(
        self, world: World
    ) -> None:
        world.build(world.plan(EPISODE))

        steps = ["OpenPage", "RefreshLUTList", "pause", "SetLUT"]
        firsts = [positions(world.log, name)[0] for name in steps]
        assert firsts == sorted(firsts)
        assert world.log.arguments("pause") == [(1.0,)]
        assert world.log.arguments("OpenPage") == [("color",), ("edit",)]
        assert world.project.ui.page == "edit"

    def test_a_lut_outside_resolves_folder_is_refused_and_the_apply_reports_it(
        self, world: World
    ) -> None:
        elsewhere = LutShelf(world.folder / "elsewhere", world.pause)
        sources = replace(world.sources, luts=elsewhere)

        result = ConformApplier(sources).apply(world.request(world.plan(EPISODE)))

        assert result.report.status == "failed"
        (failure,) = [f for f in result.report.findings if f.code == "build_failed"]
        assert f"Resolve refused the LUT {LUT_NAME} on V1@24:a" in failure.message
        assert all(item.lut == "" for item in world.timeline().GetItemListInTrack("video", 1))

    def test_a_lut_resolve_answers_true_for_and_does_not_keep_stops_the_build(
        self, world: World
    ) -> None:
        world.on_items(lambda item: item.ignore.add("LUT"), "video", 1)

        builder, error = world.failing_build(world.plan(EPISODE))

        assert str(error) == f"V1@24:a reads the LUT '' back, not {LUT_NAME}"
        assert builder.progress.graded == 0

    def test_a_lut_whose_bytes_changed_after_planning_is_not_copied(self, world: World) -> None:
        files = world.plan(EPISODE)
        Path(files.plan.project.look.path).write_text("LUT_3D_SIZE 2\n")  # type: ignore[union-attr]

        _, error = world.failing_build(files)

        assert "has other content than when planned; plan again" in str(error)
        assert not (world.luts.root / "claude_looks").exists()
        assert "SetLUT" not in world.log.names

    def test_the_apply_refuses_a_changed_lut_before_resolve_is_touched(self, world: World) -> None:
        files = world.plan(EPISODE)
        Path(files.plan.project.look.path).unlink()  # type: ignore[union-attr]

        with pytest.raises(InputRefused, match=r"the series LUT '.*look\.cube' is gone"):
            world.apply(files)
        assert world.connections == []

    def test_a_piece_with_no_look_touches_no_lut_and_no_page(self, world: World) -> None:
        world.build(world.plan(FULL))

        assert {"OpenPage", "RefreshLUTList", "SetLUT", "pause"} & set(world.log.names) == set()

    def test_a_plan_with_a_look_and_no_lut_folder_is_refused(self, world: World) -> None:
        session = world.connect(PROJECT_NAME)
        stage = RunStage(session, RunNames("r1"), ())

        with pytest.raises(ValueError, match="no LUT folder was given"):
            TimelineBuilder(session, stage, world.plan(EPISODE).plan, Path("p.srt"))
