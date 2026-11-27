"""Suggested fades: out of and into silence, at a cut on the same track, into the timeline end."""

from __future__ import annotations

import logging

import pytest
from conform_model_docs import (
    bed_stem,
    gap_segment,
    insert_lane,
    insert_placement,
    insert_plan,
    make_plan,
    music_track,
    project,
    shot_segment,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.mix_fades import RULE, suggest_fades

LOGGER = "dvrkit.mix_fades"


def fades_of(plan: ConformPlan) -> dict[str, tuple[int, int]]:
    return {each.label: (each.fades.fade_in, each.fades.fade_out) for each in suggest_fades(plan)}


def two_shots(**first: object) -> ConformPlan:
    """s01 and s02 back to back on A1, the bed under both."""
    return make_plan(segments=(shot_segment(**first), shot_segment(shot_id="s02", start_frame=96)))


class TestSuggestFades:
    def test_a_take_before_a_gap_and_a_bed_to_the_end(self) -> None:
        assert fades_of(make_plan()) == {"A1@0:s01": (6, 6), "A2@0:bed": (6, 24)}

    def test_two_takes_back_to_back_meet_at_a_short_cut(self) -> None:
        assert fades_of(two_shots()) == {
            "A1@0:s01": (6, 2),
            "A1@96:s02": (2, 24),
            "A2@0:bed": (6, 24),
        }

    def test_a_muted_take_gets_no_fade_and_its_neighbour_fades_out_of_silence(self) -> None:
        assert fades_of(two_shots(muted=True)) == {"A1@96:s02": (6, 24), "A2@0:bed": (6, 24)}

    def test_sounds_on_other_tracks_make_no_cut(self) -> None:
        plan = make_plan(stems=(bed_stem(start_frame=96, source_out=96),))

        assert fades_of(plan) == {"A1@0:s01": (6, 6), "A2@96:bed": (6, 24)}

    def test_a_stem_that_stops_before_the_end_fades_into_silence(self) -> None:
        plan = make_plan(stems=(bed_stem(source_out=120),))

        assert fades_of(plan)["A2@0:bed"] == (6, 6)

    def test_the_end_fade_is_one_second_at_the_timeline_rate(self) -> None:
        plan = make_plan(project=project(timeline_fps=30))

        assert fades_of(plan)["A2@0:bed"] == (6, 30)

    @pytest.mark.parametrize(
        ("frames", "fades"),
        [(12, (6, 6)), (11, (5, 6)), (5, (2, 3)), (1, (0, 1))],
        ids=["exact-fit", "one-short", "short", "one-frame"],
    )
    def test_on_a_short_item_the_fades_never_cross(
        self, frames: int, fades: tuple[int, int]
    ) -> None:
        plan = make_plan(
            segments=(
                shot_segment(frames=frames, source_out=frames),
                gap_segment(start_frame=frames, frames=192 - frames),
            )
        )

        assert fades_of(plan)["A1@0:s01"] == fades

    def test_the_sound_an_insert_adds_fades_on_its_lane(self) -> None:
        plan = insert_plan(
            inserts=(insert_placement(sound="add", sound_track=3),),
            audio_tracks=(music_track(), insert_lane()),
        )

        assert fades_of(plan)["A3@24:i01"] == (6, 6)

    def test_a_plan_without_sound_suggests_nothing(self) -> None:
        plan = make_plan(segments=(gap_segment(start_frame=0, frames=192),), stems=())

        assert suggest_fades(plan) == ()

    def test_the_suggestion_is_logged_as_untested(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)

        suggest_fades(make_plan())

        assert [record.getMessage() for record in caplog.records] == [
            "suggested fades for 2 sound item(s), UNTESTED taste values"
        ]

    def test_the_rule_reads_as_the_page_shows_it(self) -> None:
        assert RULE == (
            "6 frames out of or into silence, 2 at a cut against the next sound on the track, "
            "1 s into the end of the timeline"
        )

    def test_only_a_plan_is_read(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            suggest_fades("plan")  # type: ignore[arg-type]
