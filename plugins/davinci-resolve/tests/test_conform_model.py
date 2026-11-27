"""The conform plan keeps its parts consistent and reads back only what it wrote."""

from __future__ import annotations

import pytest
from conform_model_docs import (
    bed_stem,
    caption,
    empty_plan,
    finding,
    gap_segment,
    make_plan,
    marker,
    music_track,
    picture_file,
    project,
    shot_segment,
    skipped_shot,
    sound_file,
)


class TestConstruction:
    def test_a_plan_with_only_its_header_is_empty_and_clear_to_apply(self) -> None:
        plan = empty_plan()
        assert (plan.media, plan.segments, plan.stems, plan.findings) == ((), (), (), ())
        assert (plan.length, plan.blocked) == (0, False)

    def test_lists_are_kept_as_tuples(self) -> None:
        plan = make_plan(media=[picture_file(), sound_file()], markers=[marker()])
        assert isinstance(plan.media, tuple)
        assert isinstance(plan.markers, tuple)

    def test_a_plan_does_not_change(self) -> None:
        with pytest.raises(AttributeError):
            make_plan().created_at = "2027-01-01T00:00:00Z"  # type: ignore[misc]

    @pytest.mark.parametrize(
        "stamp",
        [
            "2026-10-19 09:30:00Z",
            "2026-10-19T09:30:00",
            "2026-10-19T09:30:00+00:00",
            "2026-10-19T09:30:00.5Z",
            "2026-10-19T09:30Z",
            "",
            None,
            1_800_000_000,
        ],
    )
    def test_created_at_is_utc_to_the_second(self, stamp: object) -> None:
        with pytest.raises(ValueError, match="created_at must look like 2026-10-19T09:30:00Z"):
            make_plan(created_at=stamp)

    @pytest.mark.parametrize(
        "stamp",
        [
            "2026-02-30T00:00:00Z",
            "2026-13-01T00:00:00Z",
            "2026-10-19T24:00:00Z",
            "2026-00-10T00:00:00Z",
        ],
    )
    def test_created_at_must_be_a_real_moment(self, stamp: str) -> None:
        with pytest.raises(ValueError, match="is not a real date and time"):
            make_plan(created_at=stamp)

    @pytest.mark.parametrize("name", ["manifest", "prepared", "project"])
    def test_the_references_and_the_project_must_be_the_right_kind_of_value(
        self, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{name} has the wrong type"):
            make_plan(**{name: "somewhere"})

    def test_there_may_be_no_prepare_report(self) -> None:
        assert make_plan(prepared=None).prepared is None

    @pytest.mark.parametrize("name", ["media", "segments", "stems", "captions", "markers"])
    def test_a_section_must_be_a_list_of_its_values(self, name: str) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a list of"):
            make_plan(**{name: "not a list"})

    @pytest.mark.parametrize(
        "name", ["media", "segments", "skipped", "stems", "captions", "markers"]
    )
    def test_every_item_of_a_section_must_be_its_kind_of_value(self, name: str) -> None:
        items = (getattr(make_plan(), name)[0], "stray")
        with pytest.raises(ValueError, match=rf"{name}\[1\] must be a"):
            make_plan(**{name: items})

    def test_findings_must_be_findings(self) -> None:
        with pytest.raises(ValueError, match=r"findings\[0\] must be a Finding"):
            make_plan(findings=({"level": "warn"},))


class TestPictureChecks:
    def test_the_same_media_key_cannot_be_listed_twice(self) -> None:
        with pytest.raises(ValueError, match="media key 'shot:s01' appears twice"):
            make_plan(media=(picture_file(), picture_file(), sound_file()))

    def test_a_shot_has_one_segment(self) -> None:
        twice = (shot_segment(), shot_segment(start_frame=96))
        with pytest.raises(ValueError, match="shot 's01' appears twice"):
            make_plan(segments=twice, skipped=())

    def test_a_shot_is_skipped_once(self) -> None:
        with pytest.raises(ValueError, match="skipped shot 's03' appears twice"):
            make_plan(skipped=(skipped_shot(), skipped_shot()))

    def test_a_shot_with_a_segment_cannot_also_be_skipped(self) -> None:
        with pytest.raises(ValueError, match="shot 's01' has a segment and is also skipped"):
            make_plan(skipped=(skipped_shot(shot_id="s01"),))

    def test_a_segment_cannot_start_inside_the_one_ahead_of_it(self) -> None:
        with pytest.raises(ValueError, match=r"segment 1 .*starts at frame 95, before .* frame 96"):
            make_plan(segments=(shot_segment(), gap_segment(start_frame=95)))

    def test_segments_may_follow_each_other_exactly(self) -> None:
        plan = make_plan(segments=(shot_segment(), gap_segment(start_frame=96)))
        assert plan.length == 192

    def test_segments_may_leave_empty_time_between_them(self) -> None:
        plan = make_plan(segments=(shot_segment(), gap_segment(start_frame=100)), stems=())
        assert plan.length == 196

    def test_segments_must_come_in_time_order(self) -> None:
        with pytest.raises(ValueError, match=r"segment 1 .*starts at frame 0, before"):
            make_plan(segments=(gap_segment(), shot_segment(start_frame=0)))

    def test_a_placed_shot_needs_its_file_in_media(self) -> None:
        with pytest.raises(
            ValueError, match="shot 's01' names 'shot:s01', which media does not list"
        ):
            make_plan(media=(sound_file(),))

    def test_a_placed_shot_cannot_read_past_the_end_of_its_file(self) -> None:
        with pytest.raises(
            ValueError, match="reads up to frame 98 of 'shot:s01', which has 97 frames"
        ):
            make_plan(segments=(shot_segment(frames=98, source_out=98),), skipped=(), stems=())

    def test_a_placed_shot_may_read_exactly_to_the_end_of_its_file(self) -> None:
        segments = (shot_segment(frames=97, source_out=97),)
        plan = make_plan(segments=segments, skipped=(), stems=(), markers=())
        assert plan.length == 97


class TestStemChecks:
    def test_audio_tracks_come_once_each_lowest_first(self) -> None:
        tracks = (music_track(index=3, lane=1), music_track(index=2, lane=0))
        with pytest.raises(ValueError, match="audio_tracks must list each track once, the lowest"):
            make_plan(audio_tracks=tracks, stems=())

    def test_a_track_index_cannot_repeat(self) -> None:
        tracks = (music_track(index=2, lane=0), music_track(index=2, lane=1))
        with pytest.raises(ValueError, match="audio_tracks must list each track once"):
            make_plan(audio_tracks=tracks, stems=())

    def test_one_kind_and_lane_is_one_track(self) -> None:
        tracks = (music_track(index=2, lane=0), music_track(index=3, lane=0))
        with pytest.raises(ValueError, match=r"track lane \('music', 0\) appears twice"):
            make_plan(audio_tracks=tracks, stems=())

    def test_a_stem_is_listed_once_at_a_frame(self) -> None:
        stems = (bed_stem(), bed_stem(start_frame=0))
        with pytest.raises(ValueError, match=r"stem at frame \('bed', 0\) appears twice"):
            make_plan(stems=stems)

    def test_a_bed_of_scenes_is_listed_once_a_run_reading_on_in_its_file(self) -> None:
        runs = (bed_stem(source_out=96), bed_stem(start_frame=120, source_in=96, source_out=168))

        assert make_plan(stems=runs).stems == runs

    def test_a_later_run_of_a_bed_that_does_not_read_on_is_refused(self) -> None:
        runs = (bed_stem(source_out=96), bed_stem(start_frame=120, source_in=0, source_out=72))
        with pytest.raises(ValueError, match="reads its file from frame 0, not on from frame 96"):
            make_plan(stems=runs)

    def test_a_stem_needs_a_listed_track(self) -> None:
        with pytest.raises(ValueError, match="stem 'bed' is on track 3, which is not listed"):
            make_plan(stems=(bed_stem(track=3),))

    def test_a_stem_needs_a_track_of_its_own_kind(self) -> None:
        with pytest.raises(ValueError, match="stem 'bed' is a music on a voice track"):
            make_plan(audio_tracks=(music_track(kind="voice"),))

    def test_a_stem_needs_its_file_in_media(self) -> None:
        with pytest.raises(
            ValueError, match="stem 'bed' names 'stem:zz', which media does not list"
        ):
            make_plan(stems=(bed_stem(media_key="stem:zz"),))

    def test_a_stem_cannot_run_past_the_last_picture(self) -> None:
        with pytest.raises(ValueError, match="stem 'bed' ends at frame 193, after the pictures at"):
            make_plan(stems=(bed_stem(source_out=193),))

    def test_a_stem_may_end_exactly_with_the_last_picture(self) -> None:
        assert make_plan(stems=(bed_stem(source_out=192),)).stems[0].end_frame == 192

    def test_two_stems_cannot_overlap_on_a_track(self) -> None:
        stems = (bed_stem(source_out=100), bed_stem(stem_id="b", start_frame=99, source_out=10))
        with pytest.raises(ValueError, match="stem 'b' overlaps another stem on track 2"):
            make_plan(stems=stems)

    def test_a_stem_may_start_where_the_one_before_it_ends(self) -> None:
        stems = (bed_stem(source_out=100), bed_stem(stem_id="b", start_frame=100, source_out=10))
        assert len(make_plan(stems=stems).stems) == 2

    def test_stems_on_different_tracks_may_overlap(self) -> None:
        tracks = (music_track(), music_track(index=3, lane=1))
        stems = (bed_stem(), bed_stem(stem_id="b", track=3))
        assert len(make_plan(audio_tracks=tracks, stems=stems).stems) == 2

    def test_the_overlap_is_judged_in_time_order_not_list_order(self) -> None:
        stems = (bed_stem(stem_id="late", start_frame=50, source_out=10), bed_stem(source_out=60))
        with pytest.raises(ValueError, match="stem 'late' overlaps"):
            make_plan(stems=stems)


class TestTextChecks:
    def test_a_caption_id_is_used_once(self) -> None:
        with pytest.raises(ValueError, match="caption 'line' appears twice"):
            make_plan(captions=(caption(), caption(start_frame=20, end_frame=30)))

    def test_captions_come_by_start(self) -> None:
        captions = (caption(), caption(cue_id="early", start_frame=5, end_frame=9))
        with pytest.raises(ValueError, match="caption 'early' is out of order"):
            make_plan(captions=captions)

    def test_captions_that_start_together_are_in_order(self) -> None:
        captions = (caption(), caption(cue_id="same", start_frame=10, end_frame=20))
        assert len(make_plan(captions=captions).captions) == 2

    def test_a_caption_may_start_with_the_first_picture(self) -> None:
        assert (
            make_plan(captions=(caption(start_frame=0, end_frame=5),)).captions[0].start_frame == 0
        )

    def test_a_caption_cannot_end_after_the_last_picture(self) -> None:
        with pytest.raises(
            ValueError, match="caption 'line' ends at frame 193, after the pictures"
        ):
            make_plan(captions=(caption(end_frame=193),))

    def test_a_caption_may_end_with_the_last_picture(self) -> None:
        assert make_plan(captions=(caption(end_frame=192),)).captions[0].end_frame == 192

    def test_two_markers_cannot_share_a_frame(self) -> None:
        with pytest.raises(ValueError, match="two markers share frame 96, and Resolve takes one"):
            make_plan(markers=(marker(), marker(color="Blue", name="s01")))

    def test_markers_come_by_frame(self) -> None:
        markers = (marker(), marker(frame=5, duration=1))
        with pytest.raises(ValueError, match="marker at frame 5 is out of order"):
            make_plan(markers=markers)

    def test_a_marker_cannot_end_after_the_last_picture(self) -> None:
        with pytest.raises(ValueError, match="marker at frame 100 ends at frame 197, after"):
            make_plan(markers=(marker(frame=100, duration=97),))

    def test_a_marker_may_end_with_the_last_picture(self) -> None:
        assert make_plan(markers=(marker(frame=100, duration=92),)).markers[0].end_frame == 192


class TestDerivedValues:
    def test_settings_are_in_the_order_resolve_needs_as_texts(self) -> None:
        assert make_plan(project=project(fit="fill")).settings == (
            ("useCustomSettings", "1"),
            ("timelineResolutionWidth", "720"),
            ("timelineResolutionHeight", "1280"),
            ("timelineFrameRate", "24"),
            ("timelineInputResMismatchBehavior", "scaleToCrop"),
        )

    @pytest.mark.parametrize(
        ("fit", "scaling"),
        [("fill", "scaleToCrop"), ("fit", "scaleToFit"), ("crop", "centerCrop")],
    )
    def test_the_fit_names_the_scaling_resolve_knows(self, fit: str, scaling: str) -> None:
        assert make_plan(project=project(fit=fit)).settings[-1] == (
            "timelineInputResMismatchBehavior",
            scaling,
        )

    def test_a_plan_without_a_fit_leaves_the_scaling_to_resolve(self) -> None:
        assert [key for key, _ in make_plan().settings] == [
            "useCustomSettings",
            "timelineResolutionWidth",
            "timelineResolutionHeight",
            "timelineFrameRate",
        ]

    @pytest.mark.parametrize("fit", ["stretch", "Fill", "", 1])
    def test_a_fit_resolve_has_no_scaling_for_is_refused(self, fit: object) -> None:
        with pytest.raises(ValueError, match="fit must be one of fill, fit, crop, got"):
            project(fit=fit)

    def test_a_plan_without_a_failure_is_not_blocked(self) -> None:
        plan = make_plan(findings=(finding(), finding(code="stale_used")))
        assert (plan.blocked, plan.blockers) == (False, ())

    def test_a_plan_with_one_failure_is_blocked_and_names_it(self) -> None:
        stop = finding("fail", code="must_unavailable")
        plan = make_plan(findings=(finding(), stop, finding()))
        assert (plan.blocked, plan.blockers) == (True, (stop,))

    def test_the_length_is_where_the_last_segment_ends(self) -> None:
        assert (make_plan().length, empty_plan().length) == (192, 0)

    def test_the_totals_count_placed_gaps_and_skipped_shots(self) -> None:
        totals = make_plan().totals
        assert (totals.frames, totals.seconds, totals.placed, totals.gaps, totals.skipped) == (
            192,
            8.0,
            1,
            1,
            1,
        )

    @pytest.mark.parametrize(
        ("fps", "frames", "seconds"),
        [(24, 100, 4.167), (30, 1, 0.033), (25, 2, 0.08), (24, 1, 0.042)],
    )
    def test_seconds_are_rounded_to_milliseconds(
        self, fps: int, frames: int, seconds: float
    ) -> None:
        segments = (shot_segment(frames=frames, source_out=frames),)
        plan = make_plan(
            project=project(timeline_fps=fps),
            segments=segments,
            skipped=(),
            stems=(),
            captions=(),
            markers=(),
            media=(picture_file(frames=200), sound_file()),
        )
        assert plan.totals.seconds == seconds

    def test_an_empty_plan_has_zero_totals(self) -> None:
        totals = empty_plan().totals
        assert (totals.frames, totals.seconds, totals.placed, totals.gaps) == (0, 0.0, 0, 0)
