"""The clip planner: the clips that hold the beats of each scene, and the time of a scene."""

from __future__ import annotations

import pytest
from clip_docs import (
    NO_TIME_NOTE,
    PlanOf,
    beat,
    beats_of_parts,
    counted_scene,
    layout,
    lone,
    parts_of,
    scene,
)


class TestExample:
    def test_each_scene_of_the_example_is_one_clip_as_long_as_the_scene(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of()

        assert (
            [scene.scene_id for scene in plan.scenes],
            parts_of(plan, 0),
            parts_of(plan, 1),
        ) == (
            ["sc1", "sc2"],
            [[8]],
            [[8]],
        )

    def test_the_plan_names_the_package_the_mode_and_the_runtime(self, plan_of: PlanOf) -> None:
        plan = plan_of()

        assert (plan.package_id, plan.mode.value, plan.runtime_s) == (
            "harbour-morning",
            "generated",
            16,
        )

    def test_the_totals_are_those_of_the_clips(self, plan_of: PlanOf) -> None:
        plan = plan_of()

        assert (plan.clip_count, plan.planned_s, plan.note_count) == (2, 16, 0)

    def test_the_scenes_keep_their_titles_and_come_in_the_order_of_the_package(
        self, plan_of: PlanOf
    ) -> None:
        assert [(each.scene_id, each.title) for each in plan_of().scenes] == [
            ("sc1", "The pier at dawn"),
            ("sc2", "The boat leaves"),
        ]


class TestClips:
    @pytest.mark.parametrize(
        ("beats", "seconds", "expected"),
        [
            (3, 12, [[12]]),
            (0, 10, [[10]]),
            (7, 30, [[30]]),
            (8, 40, [[20, 20]]),
            (0, 60, [[30, 30]]),
            (15, 60, [[20, 20, 20]]),
        ],
    )
    def test_a_scene_within_the_scene_limit_is_laid_over_the_fewest_clips(
        self, plan_of: PlanOf, beats: int, seconds: float, expected: list[list[int]]
    ) -> None:
        plan = plan_of(layout(counted_scene("a", beats, seconds)))

        assert lone(plan) == expected

    def test_the_beats_are_shared_among_the_clips_of_a_scene(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 9, 40)))

        assert (parts_of(plan), beats_of_parts(plan)) == ([[20, 20]], [[5, 4]])

    def test_every_beat_of_the_scene_is_in_a_clip(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 11, 90)))

        assert sum(sum(counts) for counts in beats_of_parts(plan)) == 11

    def test_the_beats_of_a_scene_count_though_the_package_lists_none_of_them(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of(layout(counted_scene("a", 4, 20)))

        assert (plan.scenes[0].beats, beats_of_parts(plan)) == (4, [[4]])

    def test_two_scenes_never_share_a_clip(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 5), counted_scene("b", 0, 5)))

        assert (parts_of(plan, 0), parts_of(plan, 1)) == ([[5]], [[5]])

    def test_a_scene_with_no_beats_is_laid_over_clips_by_its_time(self, plan_of: PlanOf) -> None:
        assert lone(plan_of(layout(scene("a", (), 61)))) == [[16, 15], [30]]


class TestSceneTime:
    def test_the_duration_of_the_scene_is_its_time(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 2, 20)))

        time = plan.scenes[0].time
        assert time is not None
        assert (time.given_s, time.source, time.whole_s) == (20, "duration_s", 20)

    def test_a_scene_with_no_duration_takes_the_span_of_its_beats(self, plan_of: PlanOf) -> None:
        edits = layout(scene("a", ("b1", "b2")), beats=[beat("b1", 3, 8), beat("b2", 8, 14.5)])

        plan = plan_of(edits)

        time = plan.scenes[0].time
        assert time is not None
        assert ((time.given_s, time.source, time.whole_s), lone(plan)) == (
            (11.5, "beats", 12),
            [[12]],
        )

    def test_the_duration_wins_over_the_beats(self, plan_of: PlanOf) -> None:
        edits = layout(scene("a", ("b1",), 20), beats=[beat("b1", 0, 5)])

        assert lone(plan_of(edits)) == [[20]]

    def test_the_span_of_the_beats_does_not_depend_on_their_order(self, plan_of: PlanOf) -> None:
        edits = layout(scene("a", ("b2", "b1")), beats=[beat("b1", 3, 8), beat("b2", 8, 14.5)])

        time = plan_of(edits).scenes[0].time

        assert time is not None
        assert (time.given_s, time.whole_s) == (11.5, 12)

    def test_a_beat_the_package_does_not_hold_is_left_out_of_the_span(
        self, plan_of: PlanOf
    ) -> None:
        edits = layout(scene("a", ("b1", "b9")), beats=[beat("b1", 2, 6)])

        time = plan_of(edits).scenes[0].time

        assert time is not None
        assert (time.given_s, time.source) == (4, "beats")

    def test_a_scene_with_no_beats_and_no_duration_has_no_time(self, plan_of: PlanOf) -> None:
        scene_plan = plan_of(layout(scene("a"))).scenes[0]

        assert (scene_plan.time, scene_plan.planned, scene_plan.notes) == (
            None,
            False,
            (NO_TIME_NOTE,),
        )

    def test_beats_the_package_does_not_hold_give_no_time(self, plan_of: PlanOf) -> None:
        edits = layout(scene("a", ("b1",), None), beats=[beat("b9", 0, 5)])

        assert plan_of(edits).scenes[0].time is None

    @pytest.mark.parametrize(
        ("given", "whole", "expected"),
        [
            (41.4, 41, [[21, 20]]),
            (41.5, 42, [[21, 21]]),
            (41.6, 42, [[21, 21]]),
            (30.0, 30, [[30]]),
            (30.4, 30, [[30]]),
            (0.5, 1, [[4]]),
        ],
    )
    def test_the_time_is_rounded_to_the_nearest_whole_second_halves_up(
        self, plan_of: PlanOf, given: float, whole: int, expected: list[list[int]]
    ) -> None:
        plan = plan_of(layout(scene("a", (), given)))

        time = plan.scenes[0].time
        assert time is not None
        assert ((time.given_s, time.whole_s), lone(plan)) == ((given, whole), expected)
