"""Captions and on-screen texts: where they start, when they are cut, and when they are left out."""

from __future__ import annotations

from pathlib import Path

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
)
from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import read_manifest
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanRefused
from dvrkit.conform_text import CuePlacer
from dvrkit.conform_values import Caption, Marker
from manifest_docs import cue, manifest, shot

LENGTH = 192


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestCaptions:
    def test_a_caption_is_placed_from_its_start_to_its_end_in_whole_frames(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("c1", text="Hello.", start_s=0.5, end_s=2)])
        assert plan.captions == (Caption("c1", 12, 48, "Hello."),)

    def test_the_text_is_kept_as_written(self, rig: Rig) -> None:
        text = "  Two lines\nand a  gap. "
        assert film(rig, cues=[cue("c1", text=text)]).captions[0].text == text

    @pytest.mark.parametrize(
        ("start_s", "end_s", "start", "end"),
        [(0.35, 0.75, 4, 8), (0.34, 0.74, 3, 7), (0.05, 0.15, 1, 2), (0.04, 0.14, 0, 1)],
    )
    def test_seconds_become_frames_rounded_half_up_exactly(
        self, rig: Rig, start_s: float, end_s: float, start: int, end: int
    ) -> None:
        shots = [rig.ok_shot("a", 1, clip=clip_of(41, fps=10), planned_s=4)]
        plan = film(
            rig, cues=[cue("c1", start_s=start_s, end_s=end_s)], shots=shots, timeline_fps=10
        )
        assert (plan.captions[0].start_frame, plan.captions[0].end_frame) == (start, end)

    @pytest.mark.parametrize(
        ("shot_id", "start", "end"), [(None, 12, 36), ("a", 12, 36), ("b", 108, 132)]
    )
    def test_a_caption_counts_from_its_shot_else_from_the_timeline(
        self, rig: Rig, shot_id: str | None, start: int, end: int
    ) -> None:
        fields: Fields = {} if shot_id is None else {"shot_id": shot_id}
        plan = film(rig, cues=[cue("c1", start_s=0.5, end_s=1.5, **fields)])
        assert (plan.captions[0].start_frame, plan.captions[0].end_frame) == (start, end)

    def test_a_caption_of_a_missing_shot_counts_from_where_the_shot_was_to_be(
        self, rig: Rig
    ) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2)]
        plan = film(rig, cues=[cue("c1", shot_id="b", start_s=0, end_s=1)], shots=shots)
        assert plan.captions == (Caption("c1", 96, 120, "Hello."),)
        assert finding_codes(plan, "fail") == []

    def test_a_caption_of_a_skipped_shot_is_left_out_with_a_warning(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        plan = film(rig, cues=[cue("c1", shot_id="b")], shots=shots)
        warning = finding_of(plan, "cue_dropped")
        assert (warning.level, warning.path) == ("warn", "/cues/0")
        assert warning.message == "cue c1 is left out: its shot b was skipped"
        assert plan.captions == ()

    def test_a_caption_of_a_later_shot_moves_up_with_it(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, fallback="skip"), rig.ok_shot("b", 2)]
        plan = film(rig, cues=[cue("c1", shot_id="b", start_s=1, end_s=2)], shots=shots)
        assert plan.captions[0].start_frame == 24

    def test_a_caption_shorter_than_a_frame_still_shows_for_one(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("c1", start_s=1, end_s=1.001)])
        assert (plan.captions[0].start_frame, plan.captions[0].end_frame) == (24, 25)

    @pytest.mark.parametrize("text", [" ", "\n\t "])
    def test_a_caption_of_blank_text_is_left_out(self, rig: Rig, text: str) -> None:
        plan = film(rig, cues=[cue("c1", text=text)])
        assert finding_of(plan, "cue_dropped").message == "cue c1 is left out: its text is blank"
        assert plan.captions == ()

    def test_a_caption_of_empty_text_is_refused_with_the_manifest(self, rig: Rig) -> None:
        with pytest.raises(PlanRefused, match="at /cues/0/text"):
            film(rig, cues=[cue("c1", text="")])


class TestEndOfThePictures:
    def test_a_caption_that_ends_with_the_pictures_is_not_cut(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("c1", start_s=7, end_s=8)])
        assert plan.captions == (Caption("c1", 168, LENGTH, "Hello."),)
        assert findings_with(plan, "cue_trimmed") == []

    def test_a_caption_that_runs_past_the_last_picture_is_cut_there_with_a_warning(
        self, rig: Rig
    ) -> None:
        plan = film(rig, cues=[cue("c1", start_s=7, end_s=9)])
        warning = finding_of(plan, "cue_trimmed")
        assert (warning.level, warning.path) == ("warn", "/cues/0")
        assert warning.message == "cue c1 runs past the last picture and is cut at frame 192"
        assert plan.captions == (Caption("c1", 168, LENGTH, "Hello."),)

    def test_a_caption_that_starts_on_the_last_frame_keeps_it(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("c1", start_s=191 / 24, end_s=9)])
        assert plan.captions == (Caption("c1", 191, LENGTH, "Hello."),)

    @pytest.mark.parametrize("start_s", [8, 8.5, 1000])
    def test_a_caption_that_starts_at_or_after_the_end_is_left_out(
        self, rig: Rig, start_s: float
    ) -> None:
        plan = film(rig, cues=[cue("c1", start_s=start_s, end_s=start_s + 1)])
        message = finding_of(plan, "cue_dropped").message
        assert message.startswith("cue c1 is left out: it starts at frame ")
        assert message.endswith("at or after the end of the pictures at 192")
        assert plan.captions == ()

    def test_a_shot_relative_caption_is_cut_at_the_end_of_all_pictures_and_not_of_its_shot(
        self, rig: Rig
    ) -> None:
        plan = film(rig, cues=[cue("c1", shot_id="a", start_s=3, end_s=6)])
        assert plan.captions[0].end_frame == 144
        assert findings_with(plan, "cue_trimmed") == []

    def test_a_cue_is_cut_against_the_pictures_that_are_left_after_a_skip(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        plan = film(rig, cues=[cue("c1", start_s=3, end_s=6)], shots=shots)
        assert plan.captions == (Caption("c1", 72, 96, "Hello."),)
        assert finding_of(plan, "cue_trimmed").message.endswith("cut at frame 96")

    def test_a_plan_without_pictures_keeps_no_cue(self, rig: Rig) -> None:
        shots = [missing_shot("a", 1, fallback="skip")]
        plan = film(rig, cues=[cue("c1")], shots=shots)
        assert plan.captions == ()
        assert {"empty_plan", "cue_dropped"} <= set(finding_codes(plan))

    @pytest.mark.parametrize(
        ("start_s", "end_s", "named"), [(0, 86401, "end_s"), (86401, 86402, "start_s")]
    )
    def test_a_cue_of_more_than_a_day_is_refused_by_name(
        self, rig: Rig, start_s: int, end_s: int, named: str
    ) -> None:
        with pytest.raises(PlanRefused, match=rf"{named} of cue 'c1' is 864\d\d s, longer than"):
            film(rig, cues=[cue("c1", start_s=start_s, end_s=end_s)])

    def test_a_layout_that_lacks_the_shot_of_a_cue_is_refused_by_name(self) -> None:
        view = read_manifest(manifest([shot("a", 1)], cues=[cue("c1", shot_id="a")]))
        placer = CuePlacer(run_context(), PictureLayout((), (), {}))
        with pytest.raises(ValueError, match="cue 'c1' names the shot 'a', which the layout lacks"):
            placer.place(view.cues)


class TestOverlapAndOrder:
    @staticmethod
    def spans(plan: ConformPlan) -> list[tuple[str, int, int]]:
        return [(item.cue_id, item.start_frame, item.end_frame) for item in plan.captions]

    def test_captions_are_listed_by_start_and_not_by_the_order_of_the_manifest(
        self, rig: Rig
    ) -> None:
        cues = [cue("late", start_s=3, end_s=4), cue("early", start_s=1, end_s=2)]
        assert self.spans(film(rig, cues=cues)) == [("early", 24, 48), ("late", 72, 96)]

    def test_captions_that_start_together_keep_the_order_of_the_manifest(self, rig: Rig) -> None:
        cues = [cue("z", start_s=1, end_s=2), cue("a", start_s=1, end_s=3)]
        plan = film(rig, cues=cues)
        assert [item.cue_id for item in plan.captions] == ["z", "a"]

    def test_captions_that_follow_each_other_exactly_do_not_overlap(self, rig: Rig) -> None:
        cues = [cue("a", start_s=0, end_s=1), cue("b", start_s=1, end_s=2)]
        assert findings_with(film(rig, cues=cues), "cue_overlap") == []

    def test_a_caption_that_starts_a_frame_early_is_kept_with_a_warning(self, rig: Rig) -> None:
        cues = [cue("a", start_s=0, end_s=1), cue("b", start_s=23 / 24, end_s=2)]
        plan = film(rig, cues=cues)
        warning = finding_of(plan, "cue_overlap")
        assert (warning.level, warning.path) == ("warn", "/cues/1")
        assert warning.message == (
            "caption b starts at frame 23, before a caption ahead of it ends at frame 24"
        )
        assert len(plan.captions) == 2

    def test_the_longest_caption_so_far_counts_and_not_only_the_one_before(self, rig: Rig) -> None:
        cues = [
            cue("long", start_s=0, end_s=4),
            cue("inner", start_s=1, end_s=2),
            cue("after_inner", start_s=2, end_s=3),
        ]
        plan = film(rig, cues=cues)
        assert [item.path for item in findings_with(plan, "cue_overlap")] == ["/cues/1", "/cues/2"]

    def test_the_first_caption_overlaps_nothing(self, rig: Rig) -> None:
        assert findings_with(film(rig, cues=[cue("a")]), "cue_overlap") == []

    def test_an_overlap_is_judged_after_the_cuts(self, rig: Rig) -> None:
        cues = [cue("a", start_s=7, end_s=20), cue("b", start_s=8.5, end_s=9)]
        plan = film(rig, cues=cues)
        assert [item.cue_id for item in plan.captions] == ["a"]
        assert findings_with(plan, "cue_overlap") == []


class TestTextMarkers:
    # ffmpeg-render alone draws an ad's end card and legal super; Resolve marks where they go.
    @pytest.mark.parametrize("kind", ["title", "on_screen_text", "end_card", "legal"])
    def test_a_text_on_screen_is_a_yellow_marker_and_no_caption(self, rig: Rig, kind: str) -> None:
        plan = film(rig, cues=[cue("t1", kind=kind, text="NIGHT MARKET", start_s=1, end_s=3)])
        assert plan.captions == ()
        assert plan.markers == (Marker(24, "Yellow", "TEXT t1", "NIGHT MARKET", 48),)

    def test_a_marker_lasts_a_frame_at_least(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("t1", kind="title", start_s=1, end_s=1.001)])
        assert plan.markers[0].duration == 1

    def test_a_marker_of_a_shot_counts_from_its_shot(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("t1", kind="title", shot_id="b", start_s=0.5, end_s=1)])
        assert (plan.markers[0].frame, plan.markers[0].duration) == (108, 12)

    def test_a_marker_is_cut_like_a_caption(self, rig: Rig) -> None:
        plan = film(rig, cues=[cue("t1", kind="title", start_s=7, end_s=9)])
        assert plan.markers[0].duration == 24
        assert "cue_trimmed" in finding_codes(plan)

    def test_a_text_of_a_skipped_shot_leaves_no_marker(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, fallback="skip")]
        plan = film(rig, cues=[cue("t1", kind="title", shot_id="b")], shots=shots)
        assert plan.markers == ()
        assert "cue_dropped" in finding_codes(plan)

    def test_titles_on_one_frame_become_one_marker_with_both_names_and_notes(
        self, rig: Rig
    ) -> None:
        cues = [
            cue("t1", kind="title", text="ONE", start_s=1, end_s=2),
            cue("t2", kind="on_screen_text", text="TWO", start_s=1, end_s=4),
        ]
        plan = film(rig, cues=cues)
        assert plan.markers == (Marker(24, "Yellow", "TEXT t1 / TEXT t2", "ONE\nTWO", 72),)

    def test_a_title_on_the_frame_of_a_gap_joins_its_red_marker(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), missing_shot("b", 2, planned_s=2), rig.ok_shot("c", 3)]
        cues = [cue("t1", kind="title", text="ONE", shot_id="b", end_s=3)]
        marker = film(rig, cues=cues, shots=shots).markers[0]
        assert (marker.frame, marker.color, marker.name) == (96, "Red", "GAP b / TEXT t1")
        assert marker.note.endswith("\nONE")
        assert marker.duration == 72, "the longer of the two"

    def test_a_title_on_the_frame_of_a_shot_marker_wins_the_colour(self, rig: Rig) -> None:
        plan = film(
            rig, cues=[cue("t1", kind="title", text="ONE", start_s=0, end_s=1)], shot_markers=True
        )
        first = plan.markers[0]
        assert (first.frame, first.color, first.name) == (0, "Yellow", "TEXT t1 / a")
        assert first.duration == 96
        assert [item.frame for item in plan.markers] == [0, 96]

    def test_markers_are_listed_by_frame(self, rig: Rig) -> None:
        cues = [
            cue("late", kind="title", start_s=5, end_s=6),
            cue("early", kind="title", start_s=1, end_s=2),
        ]
        assert [item.name for item in film(rig, cues=cues).markers] == ["TEXT early", "TEXT late"]

    def test_a_text_cue_never_warns_about_overlap(self, rig: Rig) -> None:
        cues = [
            cue("c1", start_s=0, end_s=2),
            cue("t1", kind="title", start_s=1, end_s=3),
            cue("t2", kind="on_screen_text", start_s=1.5, end_s=2.5),
        ]
        assert findings_with(film(rig, cues=cues), "cue_overlap") == []
