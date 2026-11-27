"""The scene checks: the length a scene declares against its shots, and the scene limit."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, runner, shots_planned
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import one, paths, skipped

NO_DECLARED_LENGTH = "no scene of the package declares its length, so no sum is held to it"
NO_GENERATED_SCENE = "no scene of the package holds a generated shot, so no scene limit applies"


@pytest.fixture
def total(make_subject: MakeSubject) -> Run:
    return runner("budget.scene_sum", make_subject)


@pytest.fixture
def limit(make_subject: MakeSubject) -> Run:
    return runner("budget.scene_max", make_subject)


class TestSceneSum:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_example_scenes_add_up_with_stills_and_titles_counted(
        self, total: Run, base: str
    ) -> None:
        assert total(base=base) == []

    @pytest.mark.parametrize(
        ("declared", "faults"),
        [
            (8, 0),
            (8.0000001, 0),
            (8 + EPSILON, 0),
            (8 - EPSILON / 2, 0),
            (8.00001, 1),
            (7.9, 1),
            (0, 1),
        ],
    )
    def test_the_declared_length_may_differ_by_the_tolerance_only(
        self, total: Run, declared: float, faults: int
    ) -> None:
        assert len(total({"scenes[0].duration_s": declared})) == faults

    def test_a_scene_that_declares_no_length_has_nothing_to_compare(self, total: Run) -> None:
        edits = {"scenes[0].duration_s": None, "shots[0].planned_s": 9}

        assert total(edits) == []

    def test_a_package_whose_scenes_declare_no_length_is_skipped_not_passed(
        self, total: Run
    ) -> None:
        edits = {"scenes[0].duration_s": None, "scenes[1].duration_s": None}

        assert skipped(lambda: total(edits)) == NO_DECLARED_LENGTH

    def test_a_shot_that_grew_is_named_with_the_sum_and_a_mechanical_fix(self, total: Run) -> None:
        issue = one(total({"shots[1].planned_s": 5}))

        assert issue == Issue(
            "scenes[0].duration_s",
            "Scene sc1 declares 8 s, but its shots add up to 9 s (s01 4 s, s02 5 s)",
            "scenes[0].duration_s is 8; the planned_s of the shots of scene sc1 add up to 9",
            FixKind.MECHANICAL,
            "Set the duration of sc1 to 9 s, the sum of its shots.",
        )

    def test_the_shots_of_every_origin_count(self, total: Run) -> None:
        issue = one(total({"shots[2].planned_s": 4}, base="kitchen"))

        assert issue.path == "scenes[1].duration_s"
        assert "(f03 4 s, f04 2 s)" in issue.message

    def test_each_scene_is_judged_by_the_shots_that_name_it(self, total: Run) -> None:
        edits = {"shots[1].scene_id": "sc2"}

        assert paths(total(edits)) == ["scenes[0].duration_s", "scenes[1].duration_s"]

    def test_a_scene_without_any_shot_is_named_and_left_to_the_author(self, total: Run) -> None:
        edits = {"scenes": lambda old: [*old, {**old[0], "id": "sc3", "duration_s": 5}]}

        issue = one(total(edits))

        assert issue == Issue(
            "scenes[2].duration_s",
            "Scene sc3 declares 5 s, but no shot belongs to it",
            "scenes[2].duration_s is 5; no shots[] entry has the scene_id sc3, so its shots add "
            "up to 0",
            FixKind.CREATIVE,
            "Add the shots of sc3, or remove the scene.",
        )

    def test_a_long_list_of_shots_is_cut_in_the_message(self, total: Run) -> None:
        edits = {"shots": shots_planned(*[4] * 30), "scenes[1].duration_s": None}

        issue = one(total(edits))

        assert issue.message == (
            "Scene sc1 declares 8 s, but its shots add up to 120 s (s01 4 s, s02 4 s, s03 4 s, "
            "s04 4 s, s05 4 s, s06 4 s, s07 4 s, s08 4 s, s09 4 s, s10 4 s, s11 4 s...)"
        )


class TestSceneMax:
    @pytest.mark.parametrize("lengths", [(30, 30), (60,), (30, 29), (4,)])
    def test_a_scene_up_to_the_limit_passes(self, limit: Run, lengths: tuple[int, ...]) -> None:
        assert limit({"shots": shots_planned(*lengths)}) == []

    @pytest.mark.parametrize("lengths", [(30, 31), (30, 30, 4), (5,) * 13])
    def test_a_scene_over_the_limit_is_named_by_its_place(
        self, limit: Run, lengths: tuple[int, ...]
    ) -> None:
        assert paths(limit({"shots": shots_planned(*lengths)})) == ["scenes[0]"]

    def test_a_scene_that_runs_over_is_named_in_full(self, limit: Run) -> None:
        issue = one(limit({"shots": shots_planned(30, 30, 30, 30, 10)}))

        assert issue == Issue(
            "scenes[0]",
            "Scene sc1 runs 130 s in 5 shots, over the 60 s scene limit of seedance-2.5@1",
            "scenes[0] runs 130, the sum of shots[].planned_s of scene sc1; the scene_limit_s of "
            "seedance-2.5@1 is 60",
            FixKind.CREATIVE,
            "Cut the event into at least 3 scenes of 60 s or less, joined by continuous "
            "transitions.",
        )

    @pytest.mark.parametrize(("limit_s", "faults"), [(60 - EPSILON, 0), (60 - 2 * EPSILON, 1)])
    def test_a_scene_may_meet_the_limit_to_the_tolerance(
        self, limit: Run, shipped_catalog: Catalog, limit_s: float, faults: int
    ) -> None:
        catalog = with_generator(shipped_catalog, scene_limit_s=limit_s)

        assert len(limit({"shots": shots_planned(30, 30)}, catalog=catalog)) == faults

    def test_a_scene_just_over_the_limit_needs_two_scenes(self, limit: Run) -> None:
        issue = one(limit({"shots": shots_planned(30, 31)}))

        assert "at least 2 scenes of 60 s" in issue.suggested_fix  # type: ignore[operator]

    def test_the_limit_comes_from_the_generator_profile(
        self, limit: Run, shipped_catalog: Catalog
    ) -> None:
        tight = with_generator(shipped_catalog, scene_limit_s=7)
        roomy = with_generator(shipped_catalog, scene_limit_s=8)

        assert paths(limit(catalog=tight)) == ["scenes[0]", "scenes[1]"]
        assert limit(catalog=roomy) == []

    def test_a_scene_of_footage_and_stills_has_no_generator_limit(self, limit: Run) -> None:
        edits = {
            "shots[0].planned_s": 30,
            "shots[0].origin": "footage",
            "shots[1].planned_s": 31,
            "shots[1].origin": "still",
        }

        assert limit(edits) == []

    def test_a_package_without_a_generated_shot_is_skipped_not_passed(self, limit: Run) -> None:
        edits = {
            "shots": shots_planned(30, 31),
            "shots[0].origin": "footage",
            "shots[1].origin": "still",
        }

        assert skipped(lambda: limit(edits)) == NO_GENERATED_SCENE

    def test_footage_in_a_scene_with_a_generated_shot_counts_toward_its_length(
        self, limit: Run
    ) -> None:
        edits = {"shots": shots_planned(30, 31), "shots[0].origin": "footage"}

        assert paths(limit(edits)) == ["scenes[0]"]

    def test_a_scene_without_shots_has_no_length_to_limit(self, limit: Run) -> None:
        edits = {"scenes": lambda old: [*old, {**old[0], "id": "sc3", "duration_s": 500}]}

        assert limit(edits) == []

    def test_a_brief_without_a_generator_profile_skips_the_check(self, limit: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            limit({"brief.generator_profile": None})

    def test_a_footage_brief_names_no_generator_and_skips_the_check(self, limit: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            limit(base="kitchen")
