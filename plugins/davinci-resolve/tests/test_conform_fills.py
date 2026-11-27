"""The plan names a shot whose kept picture, and the fills after it, fall short of what it plans
or of the voice line over it."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, film, finding_codes, finding_of, segment_of
from manifest_docs import Doc, shot

LEAD = "falkit plan fill PLAN --after REQUEST --seconds N"


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestAShotThatPlaysItsPlan:
    def test_a_picture_as_long_as_the_plan_needs_no_fill(self, rig: Rig) -> None:
        assert "fill_needed" not in finding_codes(film(rig))

    def test_a_voice_line_inside_the_picture_needs_none(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v", shot_id="a", seconds=3.5)])

        assert "fill_needed" not in finding_codes(plan)

    def test_a_voice_line_with_no_shot_is_not_held_to_one(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v", seconds=9.0)])

        assert "fill_needed" not in finding_codes(plan)


class TestAPictureKeptShort:
    def short(self, rig: Rig, *more: Doc) -> list[Doc]:
        trimmed = rig.ok_shot("a", 1, frames=97, in_s=0, out_s=2, planned_s=4)
        return [trimmed, *more, rig.ok_shot("b", 9)]

    def test_the_gap_is_told_with_its_length_and_the_fill_to_plan(self, rig: Rig) -> None:
        plan = film(rig, shots=self.short(rig))

        found = finding_of(plan, "fill_needed")
        assert found.level == "warn"
        assert found.path == "/shots/0"
        assert "shot a has 2.00 s of picture and the shot plans 4 s, so 2.00 s are missing" in (
            found.message
        )
        assert LEAD in found.message

    def test_it_says_that_a_hold_a_slow_down_or_a_push_in_is_not_a_fill(self, rig: Rig) -> None:
        found = finding_of(film(rig, shots=self.short(rig)), "fill_needed")

        assert "a hold, slow-down or push-in is no fill" in found.message

    def test_a_fill_after_the_shot_covers_the_gap(self, rig: Rig) -> None:
        fill = rig.ok_shot("a-fill", 2, frames=49, in_s=0, out_s=2, planned_s=2, fills="a")

        plan = film(rig, shots=self.short(rig, fill))

        assert "fill_needed" not in finding_codes(plan)

    def test_a_fill_that_falls_short_leaves_the_rest_to_plan(self, rig: Rig) -> None:
        fill = rig.ok_shot("a-fill", 2, frames=25, in_s=0, out_s=1, planned_s=2, fills="a")

        found = finding_of(film(rig, shots=self.short(rig, fill)), "fill_needed")

        assert "has 3.00 s of picture" in found.message
        assert "1.00 s are missing" in found.message

    def test_a_fill_of_another_shot_does_not_count(self, rig: Rig) -> None:
        trimmed = rig.ok_shot("a", 1, frames=97, in_s=0, out_s=2, planned_s=4)
        elsewhere = rig.ok_shot("c", 3, frames=49, in_s=0, out_s=2, planned_s=2, fills="b")

        plan = film(rig, shots=[trimmed, rig.ok_shot("b", 2), elsewhere])

        assert "fill_needed" in finding_codes(plan)


class TestAVoiceLineThatRunsLong:
    def test_the_voice_line_sets_the_length_the_shot_needs(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("v", shot_id="a", seconds=6.0)])

        found = finding_of(plan, "fill_needed")
        assert "the voice line over it runs 6.00 s" in found.message
        assert "2.00 s are missing" in found.message

    def test_a_fill_that_reaches_the_end_of_the_line_covers_it(self, rig: Rig) -> None:
        fill = rig.ok_shot("a-fill", 2, frames=73, planned_s=3, fills="a")
        shots = [rig.ok_shot("a", 1), fill, rig.ok_shot("b", 9)]

        plan = film(rig, [rig.ok_stem("v", shot_id="a", seconds=6.0)], shots=shots)

        assert "fill_needed" not in finding_codes(plan)


class TestWhatCountsAsAGap:
    def test_a_frame_short_is_rounding(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, frames=97, in_s=0, out_s=3.96, planned_s=4)]

        assert "fill_needed" not in finding_codes(film(rig, shots=shots))

    def test_two_frames_short_is_a_gap(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, frames=97, in_s=0, out_s=3.9, planned_s=4)]

        assert "fill_needed" in finding_codes(film(rig, shots=shots))

    def test_footage_is_not_held_to_a_plan_the_way_a_take_is(self, rig: Rig) -> None:
        footage = rig.ok_shot("a", 1, frames=97, origin="footage", in_s=0, out_s=2, planned_s=4)

        assert "fill_needed" not in finding_codes(film(rig, shots=[footage]))

    def test_a_music_stem_over_the_shot_is_no_voice_line(self, rig: Rig) -> None:
        plan = film(rig, [rig.ok_stem("m", kind="music", shot_id="a", seconds=6.0)])

        assert "fill_needed" not in finding_codes(plan)

    def test_the_longest_of_two_voice_lines_sets_the_need(self, rig: Rig) -> None:
        stems = [rig.ok_stem("v1", shot_id="a", seconds=6.0), rig.ok_stem("v2", shot_id="a")]

        found = finding_of(film(rig, stems), "fill_needed")

        assert "runs 6.00 s" in found.message

    def test_a_short_voice_line_over_a_trimmed_shot_leaves_the_plan_as_the_reason(
        self, rig: Rig
    ) -> None:
        trimmed = rig.ok_shot("a", 1, frames=97, in_s=0, out_s=2, planned_s=4)
        stems = [rig.ok_stem("v", shot_id="a", seconds=3.0)]

        found = finding_of(film(rig, stems, shots=[trimmed, rig.ok_shot("b", 2)]), "fill_needed")

        assert "the shot plans 4 s" in found.message

    def test_a_fill_of_an_earlier_shot_between_does_not_cover_this_one(self, rig: Rig) -> None:
        trimmed = rig.ok_shot("a", 2, frames=97, in_s=0, out_s=2, planned_s=4)
        elsewhere = rig.ok_shot("c", 3, frames=49, in_s=0, out_s=2, planned_s=2, fills="b")
        shots = [rig.ok_shot("b", 1), trimmed, elsewhere]

        found = finding_of(film(rig, shots=shots), "fill_needed")

        assert found.path == "/shots/1"


class TestAPlannedFillBeforeItsTake:
    """A fill added to the plan after the export has no take yet; black of its length keeps the
    shots after it where a cut with full-length windows puts them."""

    def short_cut(self, rig: Rig, **fill: object) -> list[Doc]:
        trimmed = rig.ok_shot("a", 1, frames=97, in_s=0, out_s=2, planned_s=4, song_sync=True)
        planned = {"fills": "a", "planned_s": 2, **fill}
        return [
            trimmed,
            shot("a-fill", 2, **planned),
            rig.ok_shot("b", 3, song_sync=True),
            rig.ok_shot("c", 4, song_sync=True),
        ]

    def full_cut(self, rig: Rig) -> list[Doc]:
        return [
            rig.ok_shot("a", 1, frames=97, planned_s=4, song_sync=True),
            rig.ok_shot("b", 3, song_sync=True),
            rig.ok_shot("c", 4, song_sync=True),
        ]

    def test_the_shots_after_it_keep_the_places_a_full_window_gives_them(self, rig: Rig) -> None:
        short = film(rig, shots=self.short_cut(rig))
        (rig.folder / "full").mkdir()
        other = Rig(rig.folder / "full")
        full = film(other, shots=self.full_cut(other))

        for shot_id in ("b", "c"):
            assert segment_of(short, shot_id).start_frame == segment_of(full, shot_id).start_frame

    def test_black_of_the_planned_length_stands_in_for_it(self, rig: Rig) -> None:
        plan = film(rig, shots=self.short_cut(rig))

        gap = segment_of(plan, "a-fill")
        assert (gap.kind, gap.frames, gap.wanted_fallback) == ("gap", 48, "black")

    def test_the_shots_stay_in_place_whatever_fallback_the_fill_names(self, rig: Rig) -> None:
        plan = film(rig, shots=self.short_cut(rig, fallback="skip"))

        assert segment_of(plan, "a-fill").kind == "gap"
        assert segment_of(plan, "b").start_frame == 96

    def test_the_warning_names_the_shot_and_the_seconds_of_black(self, rig: Rig) -> None:
        plan = film(rig, shots=self.short_cut(rig))

        found = finding_of(plan, "fill_pending")
        assert found.level == "warn"
        assert found.path == "/shots/1"
        assert "shot a-fill" in found.message
        assert "2.00 s of black" in found.message
        assert not plan.blocked

    def test_the_gap_is_no_shortfall_to_report_again(self, rig: Rig) -> None:
        assert "fill_needed" not in finding_codes(film(rig, shots=self.short_cut(rig)))

    def test_a_take_bound_to_the_fill_replaces_the_black(self, rig: Rig) -> None:
        shots = self.short_cut(rig)
        shots[1] = rig.ok_shot("a-fill", 2, frames=49, in_s=0, out_s=2, planned_s=2, fills="a")

        plan = film(rig, shots=shots)

        assert segment_of(plan, "a-fill").kind == "shot"
        assert "fill_pending" not in finding_codes(plan)
        assert segment_of(plan, "b").start_frame == 96
