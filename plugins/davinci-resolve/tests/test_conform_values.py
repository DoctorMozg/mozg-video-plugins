"""The values of a conform plan refuse what cannot be in a plan, and the message says why."""

from __future__ import annotations

from typing import Any

import pytest
from conform_model_docs import (
    bed_stem,
    caption,
    gap_segment,
    manifest_ref,
    marker,
    music_track,
    picture_file,
    prepared_ref,
    project,
    shot_segment,
    skipped_shot,
    sound_file,
)
from dvrkit.conform_values import (
    FALLBACKS,
    GAP_REASONS,
    MARKER_COLORS,
    STEM_KINDS,
    Totals,
)

# True is a bool and not a count, and a float or a text is not a whole number.
NOT_WHOLE = [True, 1.5, "3"]


class TestVocabularies:
    def test_gap_reasons_are_the_sixteen_of_the_design(self) -> None:
        assert GAP_REASONS == (
            "status_planned",
            "status_missing",
            "status_refused",
            "status_stale",
            "no_file",
            "not_in_report",
            "prepare_failed",
            "source_changed",
            "hash_changed",
            "file_unreadable",
            "image_not_supported",
            "source_range_invalid",
            "no_video",
            "no_frames",
            "frames_off_plan",
            "audio_missing",
        )

    def test_the_stem_kinds_are_listed_in_track_order(self) -> None:
        assert STEM_KINDS == ("voice", "music", "sfx", "ambience")

    def test_the_marker_colours_are_listed_strongest_first(self) -> None:
        assert MARKER_COLORS == ("Red", "Yellow", "Blue")

    def test_a_gap_can_want_black_hold_or_title_but_not_skip(self) -> None:
        assert FALLBACKS == ("black", "hold", "title")


class TestReferences:
    @pytest.mark.parametrize("make", [manifest_ref, prepared_ref])
    @pytest.mark.parametrize("path", ["relative/x.json", "", None, 7])
    def test_a_path_must_be_absolute(self, make: Any, path: object) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="path must be an absolute path"):
            make(path=path)

    @pytest.mark.parametrize("make", [manifest_ref, prepared_ref])
    @pytest.mark.parametrize("sha", ["A" * 64, "a" * 63, "a" * 65, "g" * 64, "", None])
    def test_a_hash_must_be_64_lowercase_hex_digits(self, make: Any, sha: object) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="sha256 must be 64 lowercase hex digits"):
            make(sha256=sha)

    @pytest.mark.parametrize("manifest_id", ["", "-lead", "a b", "x" * 129, 5, None, "ü"])
    def test_a_manifest_id_follows_the_manifest_pattern(self, manifest_id: object) -> None:
        with pytest.raises(ValueError, match="manifest_id must be an id"):
            manifest_ref(manifest_id=manifest_id)

    @pytest.mark.parametrize("manifest_id", ["a", "a.B_c-9", "9", "x" * 128])
    def test_an_id_of_the_allowed_characters_and_length_passes(self, manifest_id: str) -> None:
        assert manifest_ref(manifest_id=manifest_id).manifest_id == manifest_id


class TestProject:
    @pytest.mark.parametrize("field", ["timeline_fps", "width", "height", "audio_rate"])
    @pytest.mark.parametrize("value", [0, -1, None, *NOT_WHOLE])
    def test_rates_and_sizes_are_whole_numbers_of_at_least_one(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a whole number, 1 or more"):
            project(**{field: value})

    def test_a_project_may_have_no_name(self) -> None:
        assert project(name=None).name is None

    @pytest.mark.parametrize("name", ["", "   ", 4])
    def test_a_name_that_is_not_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="name must be a non-empty text"):
            project(name=name)

    @pytest.mark.parametrize("take_sound", ["by_content", "all", "none", None])
    def test_the_take_sound_is_one_the_manifest_knows_or_unknown(self, take_sound: object) -> None:
        assert project(take_sound=take_sound).take_sound == take_sound

    @pytest.mark.parametrize("take_sound", ["mute", "None", "", False])
    def test_another_take_sound_is_refused(self, take_sound: object) -> None:
        with pytest.raises(
            ValueError, match="take_sound must be one of by_content, all, none, got"
        ):
            project(take_sound=take_sound)


class TestMediaFile:
    @pytest.mark.parametrize("key", ["s01", "shot:", "clip:s01", "shot:bad id", "stem:-x", 5, None])
    def test_a_key_names_a_shot_or_a_stem(self, key: object) -> None:
        with pytest.raises(ValueError, match="key must look like shot:<id> or stem:<id>"):
            picture_file(key=key)

    @pytest.mark.parametrize("path", ["relative/s01.mov", "", None, 7])
    def test_a_file_lies_at_an_absolute_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be an absolute path"):
            picture_file(path=path)

    @pytest.mark.parametrize("bytes_", [0, -1, None, *NOT_WHOLE])
    def test_a_file_has_at_least_one_byte(self, bytes_: object) -> None:
        with pytest.raises(ValueError, match="bytes must be a whole number, 1 or more"):
            picture_file(bytes=bytes_)

    @pytest.mark.parametrize("kind", ["image", "Video", None])
    def test_a_file_is_a_video_or_a_sound(self, kind: object) -> None:
        with pytest.raises(ValueError, match="kind must be one of video, audio"):
            picture_file(kind=kind)

    @pytest.mark.parametrize("fps", ["24", "24/0", "0/1", "24/1 ", "-24/1", 24, ""])
    def test_a_rate_is_written_as_numerator_over_denominator(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must look like 24/1"):
            picture_file(fps=fps)

    @pytest.mark.parametrize("field", ["frames", "width", "height", "audio_rate"])
    @pytest.mark.parametrize("value", [0, -2, *NOT_WHOLE])
    def test_counts_are_whole_numbers_of_at_least_one(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a whole number, 1 or more"):
            picture_file(**{field: value})

    def test_whether_there_is_sound_is_true_or_false(self) -> None:
        with pytest.raises(ValueError, match="has_audio must be true or false"):
            picture_file(has_audio=1)

    def test_a_shot_file_that_is_a_sound_is_refused(self) -> None:
        with pytest.raises(ValueError, match="is a shot, so its file must be a video"):
            sound_file(key="shot:s01")

    def test_a_stem_file_that_is_a_video_is_refused(self) -> None:
        with pytest.raises(ValueError, match="is a stem, so its file must be a sound"):
            picture_file(key="stem:bed")

    def test_a_video_must_state_its_frames(self) -> None:
        with pytest.raises(ValueError, match="must state its frames"):
            picture_file(frames=None)

    def test_a_sound_file_must_have_sound(self) -> None:
        with pytest.raises(ValueError, match="must have sound"):
            sound_file(has_audio=False)

    @pytest.mark.parametrize(
        "extra", [{"frames": 10}, {"fps": "24/1"}, {"width": 4}, {"height": 4}]
    )
    def test_a_sound_file_cannot_state_frames_a_rate_or_a_size(self, extra: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="cannot state frames, an fps or a size"):
            sound_file(**extra)

    @pytest.mark.parametrize("codec", ["", "  ", 7])
    def test_a_codec_name_is_a_text_when_it_is_given(self, codec: object) -> None:
        with pytest.raises(ValueError, match="audio_codec must be a non-empty text"):
            picture_file(audio_codec=codec)

    def test_a_video_may_leave_out_its_rate_and_size_and_sound(self) -> None:
        item = picture_file(fps=None, width=None, height=None, has_audio=False, audio_codec=None)
        assert (item.fps, item.width, item.has_audio) == (None, None, False)


class TestSegment:
    def test_a_placed_shot_reads_a_range_of_its_file(self) -> None:
        segment = shot_segment(start_frame=10, frames=5, source_in=3, source_out=8)
        assert (segment.end_frame, segment.reason) == (15, None)

    @pytest.mark.parametrize("field", ["media_key", "source_in", "source_out"])
    def test_a_placed_shot_needs_its_file_and_range(self, field: str) -> None:
        with pytest.raises(ValueError, match="needs media_key, source_in and source_out"):
            shot_segment(**{field: None})

    def test_a_placed_shot_cannot_name_a_stem_file(self) -> None:
        with pytest.raises(ValueError, match="names 'stem:bed', not a shot file"):
            shot_segment(media_key="stem:bed")

    @pytest.mark.parametrize(("source_in", "source_out"), [(5, 5), (6, 5)])
    def test_a_source_range_must_run_forward(self, source_in: int, source_out: int) -> None:
        with pytest.raises(ValueError, match="which is no range"):
            shot_segment(frames=1, source_in=source_in, source_out=source_out)

    @pytest.mark.parametrize(
        ("field", "value", "least"), [("source_in", -1, 0), ("source_out", 0, 1)]
    )
    def test_a_source_range_is_whole_frames_of_the_file(
        self, field: str, value: int, least: int
    ) -> None:
        with pytest.raises(ValueError, match=rf"{field} must be a whole number, {least} or more"):
            shot_segment(**{field: value})

    @pytest.mark.parametrize("frames", [95, 97])
    def test_a_plan_does_not_retime_so_frames_equal_the_source_length(self, frames: int) -> None:
        with pytest.raises(ValueError, match="a plan does not retime"):
            shot_segment(frames=frames)

    @pytest.mark.parametrize("muted", [True, False, None])
    def test_a_placed_shot_says_whether_its_own_sound_is_muted(self, muted: object) -> None:
        assert shot_segment(muted=muted).muted is muted

    @pytest.mark.parametrize("muted", [1, 0, "true", "yes"])
    def test_muted_is_true_or_false(self, muted: object) -> None:
        with pytest.raises(ValueError, match="muted must be true or false, got"):
            shot_segment(muted=muted)

    @pytest.mark.parametrize("extra", [{"muted": True}, {"muted": False}, {"audio_unstated": True}])
    def test_a_gap_has_no_sound_to_mute_or_keep(self, extra: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="gap segment 's02' has no sound to mute or keep"):
            gap_segment(**extra)

    @pytest.mark.parametrize(("muted", "unstated"), [(False, True), (None, True), (True, False)])
    def test_a_take_kept_for_an_unstated_audio_content_is_not_muted(
        self, muted: bool | None, unstated: bool
    ) -> None:
        segment = shot_segment(muted=muted, audio_unstated=unstated)

        assert (segment.muted, segment.audio_unstated) == (muted, unstated)

    def test_a_take_cannot_be_kept_for_an_unstated_audio_content_and_muted(self) -> None:
        with pytest.raises(ValueError, match="cannot keep its sound for an unstated audio content"):
            shot_segment(muted=True, audio_unstated=True)

    @pytest.mark.parametrize("unstated", [None, 1, "yes"])
    def test_audio_unstated_is_true_or_false(self, unstated: object) -> None:
        with pytest.raises(ValueError, match="audio_unstated must be true or false, got"):
            shot_segment(audio_unstated=unstated)

    @pytest.mark.parametrize("extra", [{"reason": "no_file"}, {"wanted_fallback": "hold"}])
    def test_a_placed_shot_has_no_gap_reason_or_fallback(self, extra: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="cannot carry a gap reason or fallback"):
            shot_segment(**extra)

    def test_a_gap_has_a_reason_and_the_fallback_that_was_wanted(self) -> None:
        segment = gap_segment()
        assert (segment.reason, segment.wanted_fallback, segment.end_frame) == (
            "status_missing",
            "hold",
            192,
        )

    @pytest.mark.parametrize(
        "extra", [{"media_key": "shot:s02"}, {"source_in": 0}, {"source_out": 4}]
    )
    def test_a_gap_names_no_file_and_no_range(self, extra: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="cannot name a file or a source range"):
            gap_segment(**extra)

    @pytest.mark.parametrize("reason", ["bogus", "", None, 3])
    def test_a_gap_reason_comes_from_the_closed_list(self, reason: object) -> None:
        with pytest.raises(ValueError, match="reason must be one of status_planned"):
            gap_segment(reason=reason)

    @pytest.mark.parametrize("wanted", ["skip", "", None])
    def test_a_gap_wants_black_hold_or_title(self, wanted: object) -> None:
        with pytest.raises(ValueError, match="wanted_fallback must be one of black, hold, title"):
            gap_segment(wanted_fallback=wanted)

    @pytest.mark.parametrize("kind", ["clip", "", None])
    def test_a_segment_is_a_shot_or_a_gap(self, kind: object) -> None:
        with pytest.raises(ValueError, match="kind must be one of shot, gap"):
            shot_segment(kind=kind)

    @pytest.mark.parametrize("field", ["shot_id", "scene_id"])
    @pytest.mark.parametrize("value", ["", "a b", None, 3])
    def test_ids_follow_the_manifest_pattern(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{field} must be an id"):
            gap_segment(**{field: value})

    @pytest.mark.parametrize("start", [-1, True, 1.0, "0", None])
    def test_a_start_is_a_frame_number(self, start: object) -> None:
        with pytest.raises(ValueError, match="start_frame must be a whole number, 0 or more"):
            gap_segment(start_frame=start)

    @pytest.mark.parametrize("frames", [0, -1, True, 2.0, None])
    def test_a_segment_lasts_at_least_one_frame(self, frames: object) -> None:
        with pytest.raises(ValueError, match="frames must be a whole number, 1 or more"):
            gap_segment(frames=frames)


class TestSkippedAndTracks:
    def test_a_skipped_shot_keeps_the_reason_it_was_unavailable(self) -> None:
        assert skipped_shot().reason == "status_planned"

    @pytest.mark.parametrize("reason", ["bogus", None])
    def test_a_skipped_reason_comes_from_the_closed_list(self, reason: object) -> None:
        with pytest.raises(ValueError, match="reason must be one of"):
            skipped_shot(reason=reason)

    @pytest.mark.parametrize("index", [1, 0, -1, True, 2.0, None])
    def test_a_stem_track_starts_at_a2_because_a1_is_the_pictures(self, index: object) -> None:
        with pytest.raises(ValueError, match="index must be 2 or more"):
            music_track(index=index)

    @pytest.mark.parametrize("kind", ["native", "", None])
    def test_a_track_holds_one_of_the_four_stem_kinds(self, kind: object) -> None:
        with pytest.raises(ValueError, match="kind must be one of voice, music, sfx, ambience"):
            music_track(kind=kind)

    @pytest.mark.parametrize("lane", [-1, True, None])
    def test_a_lane_counts_from_zero(self, lane: object) -> None:
        with pytest.raises(ValueError, match="lane must be a whole number, 0 or more"):
            music_track(lane=lane)


class TestStemPlacement:
    def test_a_placed_stem_knows_its_length_and_its_end(self) -> None:
        stem = bed_stem(start_frame=10, source_in=4, source_out=24)
        assert (stem.frames, stem.end_frame) == (20, 30)

    def test_gain_and_ducking_are_optional(self) -> None:
        stem = bed_stem(gain_db=None, duck_priority=None)
        assert (stem.gain_db, stem.duck_priority) == (None, None)

    def test_a_whole_gain_is_kept_as_a_float(self) -> None:
        gain = bed_stem(gain_db=-6).gain_db
        assert isinstance(gain, float)
        assert gain == -6.0

    @pytest.mark.parametrize("gain", [float("nan"), float("inf"), True, "-3", [1]])
    def test_a_gain_is_a_finite_number(self, gain: object) -> None:
        with pytest.raises(ValueError, match="gain_db must be a finite number"):
            bed_stem(gain_db=gain)

    @pytest.mark.parametrize("duck", [-1, True, 1.5, "1"])
    def test_a_duck_priority_is_a_whole_number(self, duck: object) -> None:
        with pytest.raises(ValueError, match="duck_priority must be a whole number, 0 or more"):
            bed_stem(duck_priority=duck)

    def test_a_stem_plays_its_plain_file_unless_it_is_said_to_be_ducked(self) -> None:
        assert (bed_stem().ducked, bed_stem(duck_priority=1, ducked=True).ducked) == (False, True)

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"duck_priority": 1, "ducked": 1}, "ducked must be true or false, got 1"),
            ({"duck_priority": 1, "ducked": None}, "ducked must be true or false"),
            ({"duck_priority": None, "ducked": True}, "is ducked but has no duck_priority"),
        ],
    )
    def test_only_a_stem_with_a_priority_is_ducked(
        self, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            bed_stem(**changes)

    def test_a_stem_cannot_name_a_shot_file(self) -> None:
        with pytest.raises(ValueError, match="names 'shot:bed', not a stem file"):
            bed_stem(media_key="shot:bed")

    @pytest.mark.parametrize("key", ["bed", "stem:", None])
    def test_a_stem_file_key_has_the_shape_of_a_media_key(self, key: object) -> None:
        with pytest.raises(ValueError, match="media_key must look like shot:<id> or stem:<id>"):
            bed_stem(media_key=key)

    @pytest.mark.parametrize("track", [1, 0, True, None])
    def test_a_stem_is_on_a2_or_above(self, track: object) -> None:
        with pytest.raises(ValueError, match="track must be 2 or more"):
            bed_stem(track=track)

    @pytest.mark.parametrize(("source_in", "source_out"), [(5, 5), (9, 4)])
    def test_a_stem_reads_a_forward_range(self, source_in: int, source_out: int) -> None:
        with pytest.raises(ValueError, match="which is no range"):
            bed_stem(source_in=source_in, source_out=source_out)

    def test_a_stem_starts_on_a_frame_number(self) -> None:
        with pytest.raises(ValueError, match="start_frame must be a whole number, 0 or more"):
            bed_stem(start_frame=-1)

    @pytest.mark.parametrize(
        ("field", "value", "least"), [("source_in", -1, 0), ("source_out", 0, 1)]
    )
    def test_a_stem_reads_whole_frames_of_its_file(
        self, field: str, value: int, least: int
    ) -> None:
        with pytest.raises(ValueError, match=rf"{field} must be a whole number, {least} or more"):
            bed_stem(**{field: value})

    def test_a_stem_has_a_listed_kind(self) -> None:
        with pytest.raises(ValueError, match="kind must be one of voice"):
            bed_stem(kind="native")


class TestCaptionAndMarker:
    @pytest.mark.parametrize("end", [10, 9])
    def test_a_caption_ends_after_it_starts(self, end: int) -> None:
        with pytest.raises(ValueError, match="not after its start at frame 10"):
            caption(start_frame=10, end_frame=end)

    @pytest.mark.parametrize("field", ["start_frame", "end_frame"])
    def test_a_caption_sits_on_frame_numbers(self, field: str) -> None:
        with pytest.raises(ValueError, match=rf"{field} must be a whole number, 0 or more"):
            caption(**{field: -1})

    @pytest.mark.parametrize("text", ["", "  ", None, 1])
    def test_a_caption_has_text(self, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a non-empty text"):
            caption(text=text)

    def test_a_caption_has_an_id(self) -> None:
        with pytest.raises(ValueError, match="cue_id must be an id"):
            caption(cue_id="no good")

    @pytest.mark.parametrize("color", ["Green", "red", "", None])
    def test_a_marker_has_one_of_the_three_colours(self, color: object) -> None:
        with pytest.raises(ValueError, match="color must be one of Red, Yellow, Blue"):
            marker(color=color)

    @pytest.mark.parametrize("duration", [0, -1, True, 1.5])
    def test_a_marker_lasts_at_least_one_frame(self, duration: object) -> None:
        with pytest.raises(ValueError, match="duration must be a whole number, 1 or more"):
            marker(duration=duration)

    def test_a_marker_sits_on_a_frame_number(self) -> None:
        with pytest.raises(ValueError, match="frame must be a whole number, 0 or more"):
            marker(frame=-1)

    @pytest.mark.parametrize("name", ["", " ", None])
    def test_a_marker_has_a_name(self, name: object) -> None:
        with pytest.raises(ValueError, match="name must be a non-empty text"):
            marker(name=name)

    def test_a_marker_note_may_be_empty(self) -> None:
        assert marker(note="").note == ""

    @pytest.mark.parametrize("note", [None, 3])
    def test_a_marker_note_must_be_text(self, note: object) -> None:
        with pytest.raises(ValueError, match="note must be a text"):
            marker(note=note)

    def test_a_marker_knows_where_it_ends(self) -> None:
        assert marker(frame=10, duration=5).end_frame == 15


class TestTotals:
    def test_a_whole_number_of_seconds_is_kept_as_a_float(self) -> None:
        totals = Totals(frames=48, seconds=2, placed=1, gaps=0, skipped=0)
        assert isinstance(totals.seconds, float)

    @pytest.mark.parametrize("field", ["frames", "placed", "gaps", "skipped"])
    def test_counts_are_whole_numbers_from_zero(self, field: str) -> None:
        fields: dict[str, Any] = {"frames": 1, "seconds": 1.0, "placed": 1, "gaps": 0, "skipped": 0}
        fields[field] = -1
        with pytest.raises(ValueError, match=f"{field} must be a whole number, 0 or more"):
            Totals(**fields)

    def test_seconds_cannot_be_negative_or_not_a_number(self) -> None:
        with pytest.raises(ValueError, match="seconds must be a number, 0 or more"):
            Totals(frames=1, seconds=-0.5, placed=1, gaps=0, skipped=0)
