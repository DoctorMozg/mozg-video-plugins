"""Which stems a plan places, on which tracks, from where to where, and which of them block it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conform_docs import (
    Fields,
    Rig,
    clip_of,
    film,
    finding_codes,
    finding_of,
    findings_with,
    missing_shot,
    run_context,
    sound_of,
    with_sound,
)
from dvrkit.conform_audio import StemPlacer
from dvrkit.conform_files import FileInspector
from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import VocalStem, read_manifest
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanRefused
from dvrkit.conform_values import AudioTrack, StemPlacement
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError
from manifest_docs import Doc, exported_lipsync_stem, fake_sha256, manifest, shot, stem
from rules_docs import empty_file, picture_file

LENGTH = 192


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def tracks_of(plan: ConformPlan) -> dict[str, int]:
    return {item.stem_id: item.track for item in plan.stems}


def spans_of(plan: ConformPlan) -> dict[str, tuple[int, int]]:
    return {item.stem_id: (item.start_frame, item.end_frame) for item in plan.stems}


class TestTracks:
    def test_the_kinds_take_tracks_from_a2_up_in_a_fixed_order(self, rig: Rig) -> None:
        stems = [
            rig.ok_stem("m", kind="music"),
            rig.ok_stem("f", kind="sfx"),
            rig.ok_stem("v", kind="voice"),
            rig.ok_stem("a", kind="ambience"),
        ]
        plan = film(rig, stems)
        assert plan.audio_tracks == (
            AudioTrack(2, "voice", 0),
            AudioTrack(3, "music", 0),
            AudioTrack(4, "sfx", 0),
            AudioTrack(5, "ambience", 0),
        )
        assert tracks_of(plan) == {"v": 2, "m": 3, "f": 4, "a": 5}

    def test_a_kind_without_stems_gets_no_track(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("m", kind="music"), rig.ok_stem("a", kind="ambience")])
        assert plan.audio_tracks == (AudioTrack(2, "music", 0), AudioTrack(3, "ambience", 0))

    def test_no_stems_make_no_tracks(self, rig: Rig) -> None:
        plan = film(rig, [])
        assert (plan.audio_tracks, plan.stems) == ((), ())

    def test_a_stem_that_starts_where_another_ends_shares_its_track(self, rig: Rig) -> None:
        first = rig.ok_stem("a", offset_s=0, duration_s=2)
        second = rig.ok_stem("b", offset_s=2, duration_s=2)
        plan = film(rig, [first, second])
        assert spans_of(plan) == {"a": (0, 48), "b": (48, 96)}
        assert plan.audio_tracks == (AudioTrack(2, "voice", 0),)

    def test_a_stem_that_starts_a_frame_before_another_ends_needs_a_second_track(
        self, rig: Rig
    ) -> None:
        first = rig.ok_stem("a", offset_s=0, duration_s=2)
        second = rig.ok_stem("b", offset_s=47 / 24, duration_s=2)
        plan = film(rig, [first, second])
        assert tracks_of(plan) == {"a": 2, "b": 3}
        assert plan.audio_tracks == (AudioTrack(2, "voice", 0), AudioTrack(3, "voice", 1))

    def test_a_second_lane_of_one_kind_comes_before_the_next_kind(self, rig: Rig) -> None:
        stems = [
            rig.ok_stem("m", kind="music"),
            rig.ok_stem("a", offset_s=0, duration_s=2.5),
            rig.ok_stem("b", offset_s=1, duration_s=2.5),
        ]
        plan = film(rig, stems)
        assert tracks_of(plan) == {"a": 2, "b": 3, "m": 4}

    def test_a_track_that_has_become_free_is_used_again(self, rig: Rig) -> None:
        stems = [
            rig.ok_stem("a", offset_s=0, duration_s=2),
            rig.ok_stem("b", offset_s=1, duration_s=2),
            rig.ok_stem("c", offset_s=2, duration_s=2),
        ]
        assert tracks_of(film(rig, stems)) == {"a": 2, "b": 3, "c": 2}

    def test_stems_that_overlap_in_equal_spans_take_tracks_in_manifest_order(
        self, rig: Rig
    ) -> None:
        plan = film(rig, [rig.ok_stem("z", duration_s=2), rig.ok_stem("a", duration_s=2)])
        assert tracks_of(plan) == {"z": 2, "a": 3}

    def test_a_stem_that_starts_earlier_has_the_first_track_whatever_the_list_says(
        self, rig: Rig
    ) -> None:
        late = rig.ok_stem("late", offset_s=1, duration_s=2)
        early = rig.ok_stem("early", offset_s=0, duration_s=2)
        assert tracks_of(film(rig, [late, early])) == {"early": 2, "late": 3}

    def test_kinds_do_not_share_tracks_even_when_they_never_overlap(self, rig: Rig) -> None:
        voice = rig.ok_stem("v", offset_s=0, duration_s=1)
        music = rig.ok_stem("m", kind="music", offset_s=2, duration_s=1)
        assert tracks_of(film(rig, [voice, music])) == {"v": 2, "m": 3}


class TestPlacementRecord:
    def test_a_placement_has_its_track_span_range_gain_and_duck_priority(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1", offset_s=0.4, gain_db=-6.5, duck_priority=2)
        plan = film(rig, [voice])
        assert plan.stems == (
            StemPlacement(
                stem_id="v1",
                kind="voice",
                media_key="stem:v1",
                track=2,
                start_frame=10,
                source_in=0,
                source_out=96,
                gain_db=-6.5,
                duck_priority=2,
            ),
        )

    def test_gain_and_duck_priority_are_carried_as_they_are_and_absent_ones_stay_absent(
        self, rig: Rig
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", gain_db=0, duck_priority=0), rig.ok_stem("v2")])
        by_id = {item.stem_id: item for item in plan.stems}
        assert (by_id["v1"].gain_db, by_id["v1"].duck_priority) == (0.0, 0)
        assert (by_id["v2"].gain_db, by_id["v2"].duck_priority) == (None, None)

    def test_a_stem_file_is_recorded_after_the_shots_as_it_was_probed(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1")
        plan = film(rig, [voice])
        record = plan.media[-1]
        assert [item.key for item in plan.media] == ["shot:a", "shot:b", "stem:v1"]
        assert (record.path, record.sha256) == (str(rig.path("v1.wav")), voice["sha256"])
        assert (record.kind, record.bytes, record.frames, record.fps) == ("audio", 1000, None, None)
        assert (record.width, record.height) == (None, None)
        assert (record.has_audio, record.audio_codec, record.audio_rate) == (
            True,
            "pcm_s24le",
            48000,
        )

    def test_stems_are_recorded_in_manifest_order(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("z", kind="music"), rig.ok_stem("a")])
        assert [item.key for item in plan.media[2:]] == ["stem:z", "stem:a"]


class TestStart:
    @pytest.mark.parametrize(
        ("shot_id", "offset_s", "start"),
        [
            (None, 0, 0),
            (None, 1.5, 36),
            ("a", 0, 0),
            ("b", 0, 96),
            ("b", 0.5, 108),
            ("a", 0.0625, 2),
            ("a", 0.02, 0),
        ],
    )
    def test_a_stem_starts_at_its_shot_plus_its_offset_in_whole_frames(
        self, rig: Rig, shot_id: str | None, offset_s: float, start: int
    ) -> None:
        fields: Fields = {} if shot_id is None else {"shot_id": shot_id}
        plan = film(rig, [rig.ok_stem("v1", offset_s=offset_s, duration_s=1, **fields)])
        assert plan.stems[0].start_frame == start

    def test_a_stem_over_a_missing_shot_still_plays_from_where_the_shot_was_to_be(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2)]
        plan = film(rig, [rig.ok_stem("v1", shot_id="b", duration_s=2)], shots=shots)
        assert spans_of(plan) == {"v1": (96, 144)}
        assert finding_codes(plan, "fail") == []

    def test_a_stem_of_a_skipped_shot_is_dropped_with_a_warning(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        plan = film(rig, [rig.ok_stem("v1", shot_id="b")], shots=shots)
        warning = finding_of(plan, "stem_dropped")
        assert (warning.level, warning.path) == ("warn", "/stems/0")
        assert warning.message == "stem v1 is left out: its shot b was skipped"
        assert (plan.stems, plan.audio_tracks) == ((), ())
        assert [item.key for item in plan.media] == ["shot:a"]
        assert not plan.blocked

    def test_a_stem_of_a_later_shot_follows_it_up_when_an_earlier_one_is_skipped(
        self, rig: Rig
    ) -> None:
        shots = [missing_shot("a", 1, fallback="skip"), rig.ok_shot("b", 2)]
        plan = film(rig, [rig.ok_stem("v1", shot_id="b", duration_s=1)], shots=shots)
        assert plan.stems[0].start_frame == 0

    def test_a_layout_that_lacks_the_shot_of_a_stem_is_refused_by_name(self, rig: Rig) -> None:
        view = read_manifest(manifest([shot("a", 1)], [rig.ok_stem("v1", shot_id="a")]))
        inspector = FileInspector(rig.prober, rig.hasher, rig.path, None)
        placer = StemPlacer(run_context(), inspector, PictureLayout((), (), {}), view.shots)
        with pytest.raises(
            ValueError, match="stem 'v1' names the shot 'a', which the layout lacks"
        ):
            placer.place(view.stems)

    def test_a_stem_of_a_shot_nobody_made_is_refused_with_the_manifest(self, rig: Rig) -> None:
        with pytest.raises(PlanRefused, match="shot_id 'ghost' names no shot of this manifest"):
            film(rig, [rig.ok_stem("v1", shot_id="ghost")])


class TestTypedView:
    def test_a_bed_reads_its_scenes_lead_and_tail(self) -> None:
        bed = stem("b1", kind="ambience", bed_for=["sc1", "sc3"], lead_s=0.5, tail_s=1.25)

        (found,) = read_manifest(manifest(stems=[bed])).stems

        assert (found.bed_for, found.lead_s, found.tail_s, found.is_bed) == (
            ("sc1", "sc3"),
            0.5,
            1.25,
            True,
        )

    def test_a_stem_without_them_has_no_scenes_and_no_carry_over(self) -> None:
        (found,) = read_manifest(manifest(stems=[stem("v1", shot_id="s1")])).stems

        assert (found.bed_for, found.lead_s, found.tail_s, found.is_bed) == ((), 0.0, 0.0, False)

    def test_the_vocal_stem_of_the_project_is_read_when_given(self) -> None:
        digest = fake_sha256("e")
        given = read_manifest(manifest(vocal_stem={"file": "song/vocals.wav", "sha256": digest}))
        absent = read_manifest(manifest())

        assert given.project.vocal_stem == VocalStem("song/vocals.wav", digest)
        assert absent.project.vocal_stem is None


class TestLead:
    def test_a_one_second_lead_starts_30_frames_early_at_30_fps(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, frames=121), rig.ok_shot("b", 2, frames=121)]
        stems = [rig.ok_stem("v1", shot_id="b", lead_s=1, duration_s=2)]

        plan = film(rig, stems, shots=shots, timeline_fps=30)

        (stem,) = plan.stems
        assert (stem.start_frame, stem.source_in, stem.source_out) == (90, 0, 60)

    def test_a_lead_cut_at_frame_0_plays_the_file_from_30_frames_in(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", shot_id="a", lead_s=1, duration_s=2)], timeline_fps=30)

        (stem,) = plan.stems
        assert (stem.start_frame, stem.source_in, stem.source_out) == (0, 30, 60)

    def test_a_stem_whose_sound_ends_before_frame_0_is_left_out(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", lead_s=1, duration_s=0.5)])

        warning = finding_of(plan, "stem_dropped")
        assert warning.message == "stem v1 is left out: its sound ends before frame 0 with its lead"
        assert plan.stems == ()

    def test_a_voice_led_into_a_lip_sync_shot_runs_over_its_speech(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, audio_content="speech_lipsync"), rig.ok_shot("b", 2)]

        plan = film(rig, [rig.ok_stem("v1", shot_id="b", lead_s=1, duration_s=1)], shots=shots)

        assert finding_codes(plan, "fail") == ["voice_over_lipsync"]


class TestLength:
    @pytest.mark.parametrize(
        ("seconds", "duration_s", "frames"),
        [
            (4, None, 96),
            (4, 2, 48),
            (4, 4, 96),
            (0.5, None, 12),
            (4, 1 / 48, 1),
            (0.01, None, 1),
        ],
    )
    def test_a_stem_lasts_its_duration_else_its_whole_file_and_a_frame_at_least(
        self, rig: Rig, seconds: float, duration_s: float | None, frames: int
    ) -> None:
        fields: Fields = {} if duration_s is None else {"duration_s": duration_s}
        plan = film(rig, [rig.ok_stem("v1", seconds=seconds, **fields)])
        assert plan.stems[0].frames == frames
        assert "stem_trimmed" not in finding_codes(plan)

    def test_a_stem_longer_than_its_file_is_cut_to_the_file_with_a_warning(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", seconds=4, duration_s=5)])
        warning = finding_of(plan, "stem_trimmed")
        assert (warning.level, warning.path) == ("warn", "/stems/0")
        assert "stem v1 asks for 120 frames and its file holds 96: it is cut to the file" in (
            warning.message
        )
        assert plan.stems[0].frames == 96

    def test_a_stem_a_frame_longer_than_its_file_is_cut_and_one_of_the_files_length_is_not(
        self, rig: Rig
    ) -> None:
        longer = rig.ok_stem("a", seconds=4, duration_s=97 / 24)
        same = rig.ok_stem("b", kind="music", seconds=4, duration_s=96 / 24)
        plan = film(rig, [longer, same])
        assert finding_of(plan, "stem_trimmed").path == "/stems/0"

    def test_the_length_of_the_sound_stream_wins_over_the_containers(self, rig: Rig) -> None:
        clip = with_sound(sound_of(4), duration_s=3)
        assert film(rig, [rig.ok_stem("v1", clip=clip)]).stems[0].frames == 72

    def test_the_container_gives_the_length_when_the_stream_does_not(self, rig: Rig) -> None:
        clip = with_sound(sound_of(4), duration_s=None)
        assert film(rig, [rig.ok_stem("v1", clip=clip)]).stems[0].frames == 96

    @pytest.mark.parametrize(
        ("field", "named"),
        [("offset_s", "offset_s of stem 'v1'"), ("duration_s", "duration_s of stem 'v1'")],
    )
    def test_a_stem_of_more_than_a_day_is_refused_by_name(
        self, rig: Rig, field: str, named: str
    ) -> None:
        fields: Fields = {field: 100000}
        with pytest.raises(PlanRefused, match=f"{named} is 100000 s, longer than the 86400 s"):
            film(rig, [rig.ok_stem("v1", **fields)])

    def test_a_file_that_does_not_say_how_long_it_is_leaves_the_stem_out(self, rig: Rig) -> None:
        clip = replace(with_sound(sound_of(4), duration_s=None), duration_s=None)
        plan = film(rig, [rig.ok_stem("v1", clip=clip)])
        message = finding_of(plan, "stem_unavailable").message
        assert message == "stem v1 is left out: its file does not say how long the sound is"
        assert plan.stems == ()


class TestEndOfThePictures:
    def test_a_stem_that_runs_past_the_last_picture_is_cut_there_with_a_warning(
        self, rig: Rig
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", offset_s=5)])
        warning = finding_of(plan, "stem_trimmed")
        assert "stem v1 runs past the last picture and is cut at frame 192" in warning.message
        assert spans_of(plan) == {"v1": (120, 192)}

    def test_a_stem_that_ends_exactly_with_the_pictures_is_not_cut(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", offset_s=4)])
        assert spans_of(plan) == {"v1": (96, 192)}
        assert "stem_trimmed" not in finding_codes(plan)

    def test_a_stem_that_starts_on_the_last_frame_keeps_that_frame(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", offset_s=191 / 24)])
        assert spans_of(plan) == {"v1": (191, 192)}
        assert "stem_trimmed" in finding_codes(plan)

    @pytest.mark.parametrize("offset_s", [8, 8.5, 100])
    def test_a_stem_that_starts_at_or_after_the_end_is_dropped_with_a_warning(
        self, rig: Rig, offset_s: float
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", offset_s=offset_s)])
        warning = finding_of(plan, "stem_dropped")
        assert "it starts at frame" in warning.message
        assert "at or after the end of the pictures at frame 192" in warning.message
        assert (plan.stems, plan.media[-1].key) == ((), "shot:b")

    def test_a_sound_of_many_days_is_cut_to_the_pictures_and_costs_no_refusal(
        self, rig: Rig
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", seconds=10 * 86400)])
        assert spans_of(plan) == {"v1": (0, 192)}
        assert finding_of(plan, "stem_trimmed").level == "warn"

    def test_without_any_picture_no_stem_has_room(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, fallback="skip")]
        plan = film(rig, [rig.ok_stem("v1")], shots=shots)
        assert plan.stems == ()
        assert {"empty_plan", "stem_dropped"} <= set(finding_codes(plan))


class TestWhichStemsArePlaced:
    def test_a_native_stem_is_skipped_without_a_word(self, rig: Rig) -> None:
        native = rig.ok_stem("n", kind="native")
        plan = film(rig, [native])
        assert (plan.stems, plan.audio_tracks, finding_codes(plan)) == ((), (), [])
        assert [item.key for item in plan.media] == ["shot:a", "shot:b"]

    def test_a_native_stem_needs_no_file(self, rig: Rig) -> None:
        plan = film(rig, [stem("n", kind="native", status="planned")])
        assert finding_codes(plan) == []

    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    def test_a_stem_that_is_not_ok_is_left_out_with_its_status_in_the_words(
        self, rig: Rig, status: str
    ) -> None:
        plan = film(rig, [stem("v1", status=status)])
        warning = finding_of(plan, "stem_unavailable")
        assert (warning.level, warning.path) == ("warn", "/stems/0")
        assert warning.message == f"stem v1 is left out: its status is {status}"
        assert (plan.stems, plan.blocked) == ((), False)

    def test_a_stale_stem_is_left_out_unless_stale_files_are_to_be_used(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", status="stale")])
        assert plan.stems == ()
        assert "its status is stale" in finding_of(plan, "stem_unavailable").message

    def test_a_stale_stem_is_placed_with_a_warning_when_stale_files_are_to_be_used(
        self, rig: Rig
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", status="stale")], stale="use")
        warning = finding_of(plan, "stale_used")
        assert (warning.level, warning.path) == ("warn", "/stems/0")
        assert warning.message == "stem v1 is stale and used as asked"
        assert len(plan.stems) == 1

    def test_a_stale_stem_whose_file_changed_is_not_called_used(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1", status="stale", sha256=fake_sha256("b"))
        plan = film(rig, [voice], stale="use")
        assert plan.stems == ()
        assert "stale_used" not in finding_codes(plan)

    def test_a_file_that_is_not_there_leaves_the_stem_out_with_the_reason(self, rig: Rig) -> None:
        ghost = stem("v1", status="ok", file="ghost.wav", sha256=fake_sha256("a"))
        message = finding_of(film(rig, [ghost]), "stem_unavailable").message
        assert message.startswith("stem v1 is left out: file_unreadable (")
        assert "ghost.wav" in message

    def test_a_file_that_changed_leaves_the_stem_out_with_the_reason(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", sha256=fake_sha256("b"))])
        assert "stem v1 is left out: hash_changed (" in finding_of(plan, "stem_unavailable").message

    def test_a_file_the_prober_cannot_read_leaves_the_stem_out(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1", clip=ProbeError("ffprobe could not read 'v1.wav'"))
        plan = film(rig, [voice])
        assert "file_unreadable" in finding_of(plan, "stem_unavailable").message
        assert not plan.blocked

    def test_a_missing_ffprobe_ends_the_run_at_a_stem_as_well(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1", clip=FfprobeUnavailableError("ffprobe could not be started"))
        with pytest.raises(PlanRefused, match="could not be started"):
            film(rig, [voice])

    @pytest.mark.parametrize(
        ("clip", "kind"),
        [
            (clip_of(), "a video file"),
            (picture_file(), "a picture file"),
            (empty_file(), "a file with neither picture nor sound"),
        ],
    )
    def test_a_file_that_is_not_sound_leaves_the_stem_out(
        self, rig: Rig, clip: MediaFacts, kind: str
    ) -> None:
        plan = film(rig, [rig.ok_stem("v1", clip=clip)])
        warning = finding_of(plan, "stem_not_audio")
        assert warning.message == f"stem v1 is left out: its file is {kind}"
        assert plan.stems == ()

    def test_stems_that_share_a_file_hash_and_probe_it_once(self, rig: Rig) -> None:
        first = rig.ok_stem("v1", duration_s=1)
        second = stem("v2", status="ok", file=first["file"], sha256=first["sha256"], offset_s=2)
        plan = film(rig, [first, second])
        assert len(plan.stems) == 2
        assert rig.hasher.asked.count(rig.path("v1.wav")) == 1
        assert rig.prober.asked.count(rig.path("v1.wav")) == 1


class TestSoundOfAStem:
    def test_aac_sound_is_a_blocker_and_the_stem_is_still_placed(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", clip=sound_of(codec="aac"))])
        blocker = finding_of(plan, "aac_audio")
        assert (blocker.level, blocker.path) == ("fail", "/stems/0")
        assert "media-pool-aac-input-silent" in blocker.message
        assert len(plan.stems) == 1
        assert plan.blocked

    def test_a_stem_at_another_sample_rate_than_the_project_is_a_warning(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", clip=sound_of(rate=44100))])
        warning = finding_of(plan, "audio_rate")
        assert (warning.level, warning.path) == ("warn", "/stems/0")
        assert warning.message == "stem v1 has 44100 Hz sound and the project 48000 Hz"
        assert (len(plan.stems), plan.blocked) == (1, False)

    def test_the_project_rate_is_what_the_stem_is_measured_against(self, rig: Rig) -> None:
        voice = rig.ok_stem("v1", clip=sound_of(rate=44100))
        plan = film(rig, [voice], audio_rate=44100)
        assert [item.path for item in findings_with(plan, "audio_rate")] == ["/shots/0", "/shots/1"]


class TestVoiceOverLipsync:
    @staticmethod
    def shots(rig: Rig, **second: Any) -> list[Doc]:  # noqa: ANN401
        return [rig.ok_shot("a", 1, audio_content="speech_lipsync"), rig.ok_shot("b", 2, **second)]

    def test_a_voice_on_a_lip_sync_shot_blocks_the_plan_and_is_still_placed(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", shot_id="a")], shots=self.shots(rig))
        blocker = finding_of(plan, "voice_over_lipsync")
        assert (blocker.level, blocker.path) == ("fail", "/stems/0")
        assert "voice stem v1 runs over the lip-sync shot a" in blocker.message
        assert "assemble-ai-media-lipsync-speech-baked-in" in blocker.message
        assert (len(plan.stems), plan.blocked) == (1, True)

    def test_a_voice_on_another_shot_is_no_trouble(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", shot_id="b", duration_s=2)], shots=self.shots(rig))
        assert finding_codes(plan, "fail") == []

    @pytest.mark.parametrize("kind", ["music", "sfx", "ambience"])
    def test_other_kinds_may_play_under_a_lip_sync_shot(self, rig: Rig, kind: str) -> None:
        plan = film(rig, [rig.ok_stem("s1", kind=kind, shot_id="a")], shots=self.shots(rig))
        assert finding_codes(plan, "fail") == []

    @pytest.mark.parametrize(
        ("offset_s", "duration_s", "blocked"),
        [
            (2, 1, True),
            (95 / 24, 1, True),
            (4, 1, False),
            (3, 1, True),
            (5, 1, False),
        ],
    )
    def test_a_voice_with_no_shot_is_blocked_by_the_time_it_shares_with_the_clip(
        self, rig: Rig, offset_s: float, duration_s: float, blocked: bool
    ) -> None:
        voice = rig.ok_stem("v1", offset_s=offset_s, duration_s=duration_s)
        plan = film(rig, [voice], shots=self.shots(rig))
        assert bool(findings_with(plan, "voice_over_lipsync")) is blocked

    def test_the_end_of_a_voice_may_touch_the_start_of_the_clip_but_not_pass_it(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2, audio_content="speech_lipsync")]
        touching = rig.ok_stem("t", offset_s=3, duration_s=1)
        passing = rig.ok_stem("p", offset_s=3, duration_s=1 + 1 / 24)
        assert finding_codes(film(rig, [touching], shots=shots), "fail") == []
        assert finding_codes(film(rig, [passing], shots=shots), "fail") == ["voice_over_lipsync"]

    def test_a_lip_sync_shot_that_is_a_gap_has_no_sound_to_protect(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, audio_content="speech_lipsync"), rig.ok_shot("b", 2)]
        plan = film(rig, [rig.ok_stem("v1", shot_id="a", duration_s=2)], shots=shots)
        assert finding_codes(plan, "fail") == []

    def test_a_shot_with_ambience_is_no_lip_sync_shot(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, audio_content="ambience"), rig.ok_shot("b", 2)]
        plan = film(rig, [rig.ok_stem("v1", shot_id="a")], shots=shots)
        assert finding_codes(plan, "fail") == []

    def test_a_voice_that_was_left_out_blocks_nothing(self, rig: Rig) -> None:
        plan = film(rig, [stem("v1", status="missing", shot_id="a")], shots=self.shots(rig))
        assert not plan.blocked


class TestLipSyncStem:
    @staticmethod
    def shots(rig: Rig, **first: Any) -> list[Doc]:  # noqa: ANN401
        return [
            rig.ok_shot("a", 1, **{"audio_content": "speech_lipsync", **first}),
            rig.ok_shot("b", 2),
        ]

    def test_the_speech_of_a_lip_sync_clip_is_neither_placed_nor_failing(self, rig: Rig) -> None:
        line = rig.ok_stem("line", shot_id="a", lip_sync=True)

        plan = film(rig, [line], shots=self.shots(rig))

        assert (plan.stems, plan.audio_tracks, plan.blocked) == ((), (), False)
        assert finding_codes(plan) == []
        assert [item.key for item in plan.media] == ["shot:a", "shot:b"]

    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    def test_a_lip_sync_stem_without_a_file_is_not_missed(self, rig: Rig, status: str) -> None:
        plan = film(
            rig, [stem("line", status=status, shot_id="a", lip_sync=True)], shots=self.shots(rig)
        )

        assert (finding_codes(plan), plan.blocked) == ([], False)

    def test_the_clip_may_be_a_gap_and_the_stem_still_blocks_nothing(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, audio_content="speech_lipsync"), rig.ok_shot("b", 2)]

        plan = film(rig, [rig.ok_stem("line", shot_id="a", lip_sync=True)], shots=shots)

        assert plan.stems == ()
        assert finding_codes(plan, "fail") == []
        assert findings_with(plan, "stem_dropped") == []

    def test_a_stem_that_says_lip_sync_false_is_an_ordinary_stem(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v1", shot_id="b", lip_sync=False)], shots=self.shots(rig))

        assert [item.stem_id for item in plan.stems] == ["v1"]

    def test_the_stem_an_exporter_writes_for_a_lip_sync_line_does_not_block_the_plan(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2, audio_content="speech_lipsync")]

        plan = film(rig, [exported_lipsync_stem("line_b1", "b")], shots=shots)

        assert (plan.blocked, plan.stems, finding_codes(plan)) == (False, (), [])

    def test_the_same_stem_with_the_file_that_bind_joined_is_not_laid_either(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2, audio_content="speech_lipsync")]
        filed = rig.ok_stem("line_b1")
        found = {key: filed[key] for key in ("status", "file", "sha256")}
        joined = {**exported_lipsync_stem("line_b1", "b"), **found}

        plan = film(rig, [joined], shots=shots)

        assert (plan.blocked, plan.stems, finding_codes(plan)) == (False, (), [])

    def test_another_voice_on_the_same_clip_still_blocks_the_plan(self, rig: Rig) -> None:
        stems = [
            rig.ok_stem("line", shot_id="a", lip_sync=True),
            rig.ok_stem("extra", shot_id="a"),
        ]

        plan = film(rig, stems, shots=self.shots(rig))

        blocker = finding_of(plan, "voice_over_lipsync")
        assert (blocker.path, plan.blocked) == ("/stems/1", True)
        assert [item.stem_id for item in plan.stems] == ["extra"]

    def test_another_voice_over_the_clip_in_time_still_blocks_the_plan(self, rig: Rig) -> None:
        stems = [rig.ok_stem("line", shot_id="a", lip_sync=True), rig.ok_stem("extra", offset_s=1)]

        plan = film(rig, stems, shots=self.shots(rig))

        assert finding_of(plan, "voice_over_lipsync").path == "/stems/1"

    @pytest.mark.parametrize("audio_content", ["none", "ambience"])
    def test_a_shot_that_carries_no_speech_makes_the_stem_a_contradiction(
        self, rig: Rig, audio_content: str
    ) -> None:
        shots = self.shots(rig, audio_content=audio_content)

        plan = film(rig, [rig.ok_stem("line", shot_id="a", lip_sync=True)], shots=shots)

        blocker = finding_of(plan, "lip_sync_contradiction")
        assert (blocker.level, blocker.path) == ("fail", "/stems/0")
        assert blocker.message == (
            f"stem line says lip_sync, but its shot a has audio_content {audio_content}, "
            "not speech_lipsync"
        )
        assert (plan.stems, plan.blocked) == ((), True)

    def test_a_stem_with_no_shot_is_a_contradiction(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("line", lip_sync=True)], shots=self.shots(rig))

        assert finding_of(plan, "lip_sync_contradiction").message == (
            "stem line says lip_sync, but it names no shot_id, "
            "so there is no clip whose speech it could be"
        )
        assert plan.blocked

    @pytest.mark.parametrize("kind", ["music", "sfx", "ambience", "native"])
    def test_only_a_voice_can_be_the_speech_of_a_clip(self, rig: Rig, kind: str) -> None:
        plan = film(
            rig, [rig.ok_stem("bed", kind=kind, shot_id="a", lip_sync=True)], shots=self.shots(rig)
        )

        assert finding_of(plan, "lip_sync_contradiction").message == (
            f"stem bed says lip_sync, but it is a {kind} stem, "
            "and only a voice stem can be the speech of a clip"
        )
        assert plan.stems == ()

    def test_a_contradiction_stands_for_a_stem_that_has_no_file_yet(self, rig: Rig) -> None:
        plan = film(rig, [stem("line", lip_sync=True)], shots=self.shots(rig))

        assert finding_codes(plan, "fail") == ["lip_sync_contradiction"]

    def test_every_contradiction_is_reported_and_the_sound_of_others_is_still_planned(
        self, rig: Rig
    ) -> None:
        stems = [
            rig.ok_stem("line", lip_sync=True),
            rig.ok_stem("bed", kind="music", lip_sync=True),
            rig.ok_stem("v1", shot_id="b"),
        ]

        plan = film(rig, stems, shots=self.shots(rig))

        assert [item.path for item in findings_with(plan, "lip_sync_contradiction")] == [
            "/stems/0",
            "/stems/1",
        ]
        assert [item.stem_id for item in plan.stems] == ["v1"]
