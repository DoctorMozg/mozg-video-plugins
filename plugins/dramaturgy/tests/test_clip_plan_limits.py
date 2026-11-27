"""The clip planner: the scene limit, the seconds a scene lacks, and the scenes left out."""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from clip_docs import NO_TIME_NOTE, PlanOf, beats_of_parts, counted_scene, layout, lone, parts_of
from dramakit.catalog import Catalog
from dramakit.clip_plan import MAX_CLIPS


class TestSceneLimit:
    def test_a_scene_at_the_limit_is_one_scene(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 60)))

        assert (len(plan.scenes[0].parts), plan.scenes[0].notes) == (1, ())

    def test_a_scene_a_second_over_the_limit_is_cut_in_two(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 61)))

        assert parts_of(plan) == [[16, 15], [30]]

    def test_the_beats_are_cut_with_the_seconds(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 10, 100)))

        assert (parts_of(plan), beats_of_parts(plan)) == (
            [[25, 25], [25, 25]],
            [[3, 2], [3, 2]],
        )

    def test_a_scene_over_the_limit_says_how_it_was_cut(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 61)))

        assert plan.scenes[0].notes == (
            "lasts 61 s, past the 60 s a scene may last; planned as 2 scenes joined by "
            "continuous transitions, cut between beats",
        )

    def test_the_scene_limit_of_another_profile_cuts_elsewhere(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        plan = plan_of(
            layout(counted_scene("a", 3, 50)),
            catalog=with_generator(shipped_catalog, scene_limit_s=20.0),
        )

        assert (parts_of(plan), beats_of_parts(plan)) == ([[17], [17], [16]], [[1], [1], [1]])

    def test_a_limit_that_is_not_whole_gives_the_whole_seconds_below_it(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, scene_limit_s=45.5)

        assert parts_of(plan_of(layout(counted_scene("a", 0, 46)), catalog=catalog)) == [[23], [23]]

    def test_a_limit_shorter_than_the_shortest_clip_is_refused(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, scene_limit_s=3.0)

        with pytest.raises(ValueError, match=r"scene limit of seedance-2\.5@1, 3 s, is shorter"):
            plan_of(catalog=catalog)


class TestNotEnoughTime:
    def test_beats_that_cost_more_than_the_scene_has_take_what_they_cost(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of(layout(counted_scene("a", 5, 12)))

        assert (lone(plan), plan.scenes[0].notes) == (
            [[20]],
            (
                "lasts 12 s, 8 s short of the 20 s needed for 5 beats at 4 s a beat in clips of "
                "4 to 30 s",
            ),
        )

    def test_a_shortage_for_one_beat_names_the_beat_in_the_singular(self, plan_of: PlanOf) -> None:
        assert plan_of(layout(counted_scene("a", 1, 3))).scenes[0].notes == (
            "lasts 3 s, 1 s short of the 4 s needed for 1 beat at 4 s a beat in clips of 4 to 30 s",
        )

    def test_a_scene_with_no_beats_shorter_than_the_shortest_clip_says_so(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 3)))

        assert (lone(plan), plan.scenes[0].notes) == (
            [[4]],
            ("lasts 3 s, 1 s short of the 4 s that the shortest clip takes",),
        )

    def test_the_shortage_of_the_parts_of_a_scene_is_added_up(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 40, 70)))

        assert (
            plan.scenes[0]
            .notes[-1]
            .startswith("lasts 70 s, 90 s short of the 160 s needed for 40 beats")
        )

    def test_a_scene_with_just_enough_seconds_has_no_note(self, plan_of: PlanOf) -> None:
        assert plan_of(layout(counted_scene("a", 5, 20))).scenes[0].notes == ()


class TestSceneLeftOut:
    def test_a_scene_with_no_time_at_all_is_left_out(self, plan_of: PlanOf) -> None:
        scene_plan = plan_of(layout(counted_scene("a", 2, None))).scenes[0]

        assert (scene_plan.planned, scene_plan.time, scene_plan.notes) == (
            False,
            None,
            (NO_TIME_NOTE,),
        )

    def test_a_scene_that_rounds_to_no_second_is_left_out(self, plan_of: PlanOf) -> None:
        scene_plan = plan_of(layout(counted_scene("a", 1, 0.3))).scenes[0]

        assert (scene_plan.planned, scene_plan.notes) == (
            False,
            ("lasts 0.3 s, which rounds to no whole second",),
        )

    def test_a_scene_left_out_adds_no_clip(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 2, None), counted_scene("b", 0, 10)))

        assert (plan.clip_count, plan.planned_s, plan.note_count) == (1, 10, 1)

    def test_a_scene_left_out_does_not_stop_the_scenes_after_it(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 2, None), counted_scene("b", 0, 10)))

        assert [each.planned for each in plan.scenes] == [False, True]


class TestGuards:
    def test_a_duration_that_would_take_more_clips_than_the_plan_lays_out_is_left_out(
        self, plan_of: PlanOf
    ) -> None:
        scene_plan = plan_of(layout(counted_scene("a", 0, 30 * MAX_CLIPS + 1))).scenes[0]

        assert (scene_plan.planned, scene_plan.notes) == (
            False,
            ("would take the plan past 1000 clips; check its beats and its duration_s",),
        )

    def test_a_scene_that_fills_the_plan_to_its_last_clip_is_planned(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 30 * MAX_CLIPS)))

        assert plan.clip_count == MAX_CLIPS

    def test_the_scenes_after_a_full_plan_are_left_out(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 0, 30 * MAX_CLIPS), counted_scene("b", 0, 10)))

        assert [each.planned for each in plan.scenes] == [True, False]

    def test_beats_that_would_take_more_clips_than_the_plan_lays_out_are_left_out(
        self, plan_of: PlanOf
    ) -> None:
        scene_plan = plan_of(layout(counted_scene("a", 7 * MAX_CLIPS + 1, 60))).scenes[0]

        assert (scene_plan.planned, scene_plan.notes) == (
            False,
            ("would take the plan past 1000 clips; check its beats and its duration_s",),
        )

    def test_beats_that_fill_the_plan_to_its_last_clip_are_planned(self, plan_of: PlanOf) -> None:
        plan = plan_of(layout(counted_scene("a", 7 * MAX_CLIPS, 60)))

        assert plan.clip_count == MAX_CLIPS

    def test_an_absurd_duration_is_left_out_without_trying_to_lay_it_out(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of(layout(counted_scene("a", 3, 1e300)))

        assert (plan.scenes[0].planned, plan.clip_count) == (False, 0)
