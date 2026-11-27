"""The clip planner: the numbers it takes from the generator profile, and the brief modes."""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from clip_docs import PlanOf, counted_scene, layout, lone
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.clip_plan import PlanLimits, plan_limits
from dramakit.clip_plan_split import SplitLimits
from dramakit.errors import DramaError
from insert_docs import insert_of, with_inserts

FOOTAGE_SCENE_NOTE = (
    "has footage shots, which are cuts from clips and not generated ones, so it is left out"
)


class TestPlanLimits:
    def test_the_limits_of_the_shipped_generator(self, shipped_catalog: Catalog) -> None:
        limits = plan_limits(shipped_catalog.profiles.generator("seedance-2.5", 1))

        assert (limits.generator, limits.clips, limits.scene_limit_s, limits.scene_cap_s) == (
            "seedance-2.5@1",
            SplitLimits(4, 30, 4),
            60,
            60,
        )

    @pytest.mark.parametrize(
        ("limit", "cap"), [(60.0, 60), (45.5, 45), (59.9999999999, 60), (4.0, 4), (3.9999999999, 4)]
    )
    def test_a_scene_may_last_the_whole_seconds_below_the_limit(
        self, limit: float, cap: float
    ) -> None:
        assert PlanLimits("g@1", SplitLimits(4, 30, 4), limit).scene_cap_s == cap

    @pytest.mark.parametrize("limit", [3.0, 3.99, 0.5])
    def test_a_limit_below_the_shortest_clip_is_refused(self, limit: float) -> None:
        with pytest.raises(ValueError, match="is shorter than its shortest clip of 4 s"):
            PlanLimits("g@1", SplitLimits(4, 30, 4), limit)


class TestNumbersFromTheProfile:
    def test_the_plan_carries_the_numbers_it_was_laid_out_with(self, plan_of: PlanOf) -> None:
        limits = plan_of().limits

        assert limits is not None
        assert (limits.generator, limits.as_dict()) == (
            "seedance-2.5@1",
            {"clip_window_s": {"low": 4, "high": 30}, "beat_price_s": 4, "scene_limit_s": 60},
        )

    def test_another_clip_window_gives_other_clips(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, clip_window=Band(2, 8), internal_cut_min_s=None)

        plan = plan_of(layout(counted_scene("a", 0, 20)), catalog=catalog)

        assert lone(plan) == [[7, 7, 6]]

    def test_another_beat_price_gives_other_lengths(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        edits = layout(counted_scene("a", 5, 12))

        cheaper = plan_of(edits, catalog=with_generator(shipped_catalog, beat_price_s=2.0))

        assert (lone(plan_of(edits)), lone(cheaper)) == ([[20]], [[12]])

    def test_a_beat_price_that_is_not_whole_rounds_the_clip_up(
        self, plan_of: PlanOf, shipped_catalog: Catalog
    ) -> None:
        plan = plan_of(
            layout(counted_scene("a", 3, 8)),
            catalog=with_generator(shipped_catalog, beat_price_s=2.5),
        )

        assert (lone(plan), plan.scenes[0].notes) == ([[8]], ())


class TestModes:
    def test_a_footage_brief_has_nothing_to_plan(self, plan_of: PlanOf) -> None:
        plan = plan_of(base="kitchen")

        assert (plan.scenes, plan.limits, plan.clip_count) == ((), None, 0)
        assert plan.notes == (
            "the brief is in footage mode: its shots are cuts from the footage, so there are no "
            "generated clips to plan",
        )

    def test_a_footage_brief_needs_no_generator_profile(self, plan_of: PlanOf) -> None:
        plan = plan_of({"brief.generator_profile": None}, base="kitchen")

        assert plan.limits is None

    def test_a_footage_brief_with_a_profile_is_still_not_planned(self, plan_of: PlanOf) -> None:
        plan = plan_of({"brief.generator_profile": "seedance-2.5@1"}, base="kitchen")

        assert (plan.scenes, plan.limits) == ((), None)

    def test_a_mixed_brief_leaves_out_the_scenes_with_footage_shots(self, plan_of: PlanOf) -> None:
        plan = plan_of({"brief.mode": "mixed", "shots[0].origin": "footage"})

        assert ([each.planned for each in plan.scenes], plan.scenes[0].notes) == (
            [False, True],
            (FOOTAGE_SCENE_NOTE,),
        )

    def test_a_scene_with_footage_in_any_one_of_its_shots_is_left_out(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of({"brief.mode": "mixed", "shots[1].origin": "footage"})

        assert [each.planned for each in plan.scenes] == [False, True]

    @pytest.mark.parametrize("origin", ["title", "still", "generated"])
    def test_shots_that_are_not_footage_leave_the_scene_in_the_plan(
        self, plan_of: PlanOf, origin: str
    ) -> None:
        plan = plan_of({"brief.mode": "mixed", "shots[0].origin": origin})

        assert [each.planned for each in plan.scenes] == [True, True]

    def test_a_footage_insert_over_a_scene_leaves_the_scene_in_the_plan(
        self, plan_of: PlanOf
    ) -> None:
        # The insert adds no time, so the scene it names is still made of the generated shots.
        edits = {"brief.mode": "mixed", **with_inserts(insert_of("s01", 1, origin="footage"))}

        assert [each.planned for each in plan_of(edits).scenes] == [True, True]

    def test_a_generated_brief_leaves_out_a_scene_with_a_footage_shot_too(
        self, plan_of: PlanOf
    ) -> None:
        plan = plan_of({"shots[2].origin": "footage"})

        assert [each.planned for each in plan.scenes] == [True, False]


class TestGeneratorProfile:
    @pytest.mark.parametrize(
        ("ref", "why"),
        [
            (None, "the brief names no generator profile"),
            ("seedance-2.5", "is not written as a name, @ and a revision number"),
            ("seedance-2.5@", "is not written as a name, @ and a revision number"),
            ("seedance-2.5@x", "is not written as a name, @ and a revision number"),
            ("x" * 500, "is not written as a name, @ and a revision number"),
            ("nothing@1", "there is no generator profile 'nothing'"),
            ("seedance-2.5@9", "seedance-2.5 is at revision 1, not 9"),
            ("eleven_v3@1", "there is no generator profile 'eleven_v3'"),
        ],
    )
    def test_a_brief_that_names_no_usable_generator_cannot_be_planned(
        self, plan_of: PlanOf, ref: str | None, why: str
    ) -> None:
        with pytest.raises(DramaError, match=why):
            plan_of({"brief.generator_profile": ref})
