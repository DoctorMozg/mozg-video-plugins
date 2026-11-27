"""SHT-086 and SHT-087: a scene is seen from far and from close, and a cut moves the size."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from catalog_edits import with_params
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_coverage import scene_coverage, size_steps
from dramakit.subject import Subject
from insert_docs import insert_of
from issue_docs import one, paths, skipped
from plan_docs import (
    ShotSpec,
    checks_run,
    finding_of,
    plan,
    rules_found,
    skipped_because,
)
from take_docs import reusing

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# The sizes of one scene of an advertisement and of the scenes of a music video, in play order;
# a None is a card with no camera.
OFFICE_SCENE = (
    "wide",
    "medium",
    "close-up",
    "close-up",
    "medium close-up",
    "medium",
    "close-up",
    "medium close-up",
    "close-up",
    "medium",
    "wide",
)
SONG_SCENES = (
    (None, "wide", "medium", "close-up", "medium close-up", "wide", None),
    ("medium", "wide", "extreme wide", "extreme wide"),
    ("wide", "close-up", "medium close-up"),
)


def scened(*scenes: tuple[str | None, ...]) -> dict[str, object]:
    """A plan whose shots follow each other scene by scene, the scenes named sc1, sc2 and so on."""
    edits = plan(*(ShotSpec(size=size) for sizes in scenes for size in sizes))
    shots = edits["shots"]
    assert isinstance(shots, list)
    named = [f"sc{number}" for number, sizes in enumerate(scenes, 1) for _ in sizes]
    for shot, scene in zip(shots, named, strict=True):
        shot["scene_id"] = scene
    return edits


def with_coverage(catalog: Catalog, family: str = "social", **changes: object) -> Catalog:
    coverage = catalog.families.params_of(family).coverage
    assert coverage is not None
    return with_params(catalog, family, coverage=replace(coverage, **changes))  # type: ignore[arg-type]


def at(*positions: int) -> list[str]:
    return [f"shots[{position}].camera.size" for position in positions]


class TestSceneCoverage:
    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param(("wide", "medium", "close-up"), id="far, middle and close"),
            pytest.param(("extreme wide", "medium", "extreme close-up"), id="the extremes"),
            pytest.param(("wide", "wide", "medium close-up"), id="a medium close-up is close"),
            pytest.param(("Wide", "MEDIUM", "Close up"), id="spelling ignored"),
            pytest.param(("medium", "wide", "close-up", "medium"), id="a middle shot besides"),
        ],
    )
    def test_a_scene_with_a_far_and_a_close_shot_holds(
        self, make_subject: MakeSubject, sizes: tuple[str, ...]
    ) -> None:
        assert scene_coverage(make_subject(scened(sizes))) == []

    @pytest.mark.parametrize(
        ("sizes", "found", "lacking"),
        [
            pytest.param(("medium",) * 3, at(0), "neither a far size", id="only middle"),
            pytest.param(
                ("medium", "medium close-up", "medium"), at(0), "no far size", id="no far"
            ),
            pytest.param(("wide", "medium", "medium"), at(2), "no close size", id="no close"),
            pytest.param(("wide", "wide", "wide", "medium"), at(3), "no close size", id="long"),
            pytest.param(("dutch",) * 3, at(0), "neither a far size", id="a size of its own"),
        ],
    )
    def test_a_scene_without_both_is_flagged_at_the_shot_to_change(
        self, make_subject: MakeSubject, sizes: tuple[str, ...], found: list[str], lacking: str
    ) -> None:
        issues = scene_coverage(make_subject(scened(sizes)))

        assert paths(issues) == found
        assert lacking in one(issues).message

    def test_a_scene_of_fewer_shots_is_not_asked(self, make_subject: MakeSubject) -> None:
        assert scene_coverage(make_subject(scened(("medium", "medium"), ("wide",)))) == []

    def test_a_shot_with_no_size_is_not_counted_towards_the_scene(
        self, make_subject: MakeSubject
    ) -> None:
        assert scene_coverage(make_subject(scened(("medium", "medium", None)))) == []

    def test_an_insert_over_the_scene_is_a_close_shot_but_not_a_far_one(
        self, make_subject: MakeSubject
    ) -> None:
        edits = scened(("wide", "medium", "medium"), ("medium", "medium", "medium"))
        shots = edits["shots"]
        assert isinstance(shots, list)
        for number, over in ((1, "s02"), (2, "s05")):
            shots.append(
                {**shots[0], "id": f"i{number}", "order": 6 + number, "scene_id": f"sc{number}"}
                | insert_of(over, 0)
            )

        issues = scene_coverage(make_subject(edits))

        assert paths(issues) == at(3)
        assert "no far size" in one(issues).message

    def test_an_insert_is_no_shot_of_the_count(self, make_subject: MakeSubject) -> None:
        edits = scened(("medium", "medium"))
        shots = edits["shots"]
        assert isinstance(shots, list)
        shots.append({**shots[0], "id": "i1", "order": 3} | insert_of("s01", 0))

        assert scene_coverage(make_subject(edits)) == []

    def test_each_scene_is_judged_alone(self, make_subject: MakeSubject) -> None:
        edits = scened(("wide", "medium", "close-up"), ("medium", "medium", "medium"))

        assert paths(scene_coverage(make_subject(edits))) == at(3)

    def test_a_window_of_a_take_counts_at_the_size_of_its_take(
        self, make_subject: MakeSubject
    ) -> None:
        edits = reusing(scened(("close-up", "medium", "medium")), 2, "s01", 0, 4)

        assert paths(scene_coverage(make_subject(edits))) == at(0)

    @pytest.mark.parametrize("family", ["narrative", "social", "ad", "explainer", "music-video"])
    def test_every_family_is_asked(self, make_subject: MakeSubject, family: str) -> None:
        edits = scened(("medium",) * 3) | {"brief.family": family}

        assert len(scene_coverage(make_subject(edits))) == 1

    def test_the_numbers_are_those_of_the_family(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        longer = with_coverage(shipped_catalog, scene_shots=4)
        stricter = with_coverage(shipped_catalog, far_sizes=("extreme wide",))
        edits = scened(("medium", "medium", "close-up"), ("wide", "wide", "close-up"))

        assert paths(scene_coverage(make_subject(edits, catalog=longer))) == []
        assert paths(scene_coverage(make_subject(edits, catalog=stricter))) == at(0, 3)

    def test_the_issue_says_what_the_scene_holds_and_what_it_lacks(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(scene_coverage(make_subject(scened(("medium", "medium close-up", "medium")))))

        assert (
            issue.message
            == "Scene 'sc1' holds 3 shots and shows no far size ('extreme wide', 'wide')."
        )
        assert issue.quote == (
            "shots[].camera.size is 'medium', 'medium close-up' in scene 'sc1'; from 3 shots on a "
            "scene shows a far size ('extreme wide', 'wide') and a close one ('medium close-up', "
            "'close-up', 'extreme close-up', or an insert over it)"
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == "Give 's01' a far size ('extreme wide', 'wide')."

    def test_a_scene_lacking_both_gets_one_issue_naming_both_fixes(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(scene_coverage(make_subject(scened(("medium",) * 3))))

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Give 's01' a far size")
        assert "Give 's03' a close size" in issue.suggested_fix

    def test_the_office_scene_of_an_advertisement_holds(self, make_subject: MakeSubject) -> None:
        assert scene_coverage(make_subject(scened(OFFICE_SCENE))) == []

    def test_the_scene_of_a_music_video_with_no_close_shot_is_the_one_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = scened(*SONG_SCENES)

        assert paths(scene_coverage(make_subject(edits))) == at(10)

    def test_a_plan_without_sizes_cannot_be_checked(self, make_subject: MakeSubject) -> None:
        reason = skipped(lambda: scene_coverage(make_subject(scened((None,) * 3))))

        assert reason == "no shot of the plan names a camera size"

    def test_a_table_without_a_coverage_row_cannot_be_checked(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        bare = with_params(shipped_catalog, "social", coverage=None)

        reason = skipped(
            lambda: scene_coverage(make_subject(scened(("medium",) * 3), catalog=bare))
        )

        assert reason == "the family table holds no coverage row"


class TestSizeSteps:
    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param(("wide", "medium", "close-up", "medium"), id="every cut moves"),
            pytest.param(("wide", "extreme close-up"), id="a long way"),
            pytest.param(("wide",), id="one shot"),
        ],
    )
    def test_cuts_that_move_the_size_hold(
        self, make_subject: MakeSubject, sizes: tuple[str, ...]
    ) -> None:
        assert size_steps(make_subject(scened(sizes))) == []

    @pytest.mark.parametrize(
        ("sizes", "found"),
        [
            pytest.param(("wide", "wide"), at(1), id="the second of two is flagged"),
            pytest.param(("wide", "medium", "medium", "close-up", "close-up"), at(2, 4), id="two"),
            pytest.param(("Close-up", "close up"), at(1), id="spelling ignored"),
        ],
    )
    def test_a_cut_that_keeps_the_size_is_flagged_at_the_shot_after_it(
        self, make_subject: MakeSubject, sizes: tuple[str, ...], found: list[str]
    ) -> None:
        assert paths(size_steps(make_subject(scened(sizes)))) == found

    def test_a_cut_between_two_scenes_may_keep_the_size(self, make_subject: MakeSubject) -> None:
        assert size_steps(make_subject(scened(("wide", "close-up"), ("close-up", "wide")))) == []

    def test_a_card_between_two_shots_of_one_size_cuts_nothing_together(
        self, make_subject: MakeSubject
    ) -> None:
        assert size_steps(make_subject(scened(("wide", None, "wide")))) == []

    def test_an_insert_does_not_stand_between_the_shots_under_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = scened(("wide", "close-up", "wide"))
        shots = edits["shots"]
        assert isinstance(shots, list)
        shots.append({**shots[0], "id": "i1", "order": 4} | insert_of("s01", 0))

        assert size_steps(make_subject(edits)) == []

    def test_the_shots_are_taken_in_the_order_they_play(self, make_subject: MakeSubject) -> None:
        edits = scened(("wide", "wide", "close-up"))
        orders = {f"shots[{place}].order": order for place, order in enumerate((1, 3, 2))}

        assert size_steps(make_subject(edits | orders)) == []

    def test_a_size_off_the_ladder_is_left_to_the_vocabulary_rule(
        self, make_subject: MakeSubject
    ) -> None:
        assert size_steps(make_subject(scened(("dutch", "dutch", "dutch")))) == []

    def test_the_step_is_the_one_of_the_family(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        wider = with_coverage(shipped_catalog, size_step=2)
        edits = scened(("wide", "medium", "extreme close-up"))

        assert paths(size_steps(make_subject(edits, catalog=wider))) == at(1)

    def test_a_window_of_a_take_has_the_size_of_its_take_and_the_advice_names_both_shots(
        self, make_subject: MakeSubject
    ) -> None:
        edits = reusing(scened(("wide", "close-up", "medium")), 1, "s01", 0, 4)

        issue = one(size_steps(make_subject(edits)))

        assert issue.path == "shots[0].camera.size"
        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Give 's01', which 's02' shows again, a size")

    def test_the_issue_tells_the_two_shots_and_the_size(self, make_subject: MakeSubject) -> None:
        issue = one(size_steps(make_subject(scened(("wide", "wide")))))

        assert issue.message == "'s01' and 's02' are cut together at the same size 'wide'."
        assert issue.quote == (
            "shots[].camera.size is 'wide' then 'wide' in scene 'sc1'; a cut moves the size at "
            "least 1 step of the size ladder"
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Give 's02' a size 1 step or more from 'wide', or keep the size and record the "
            "reason for it."
        )

    def test_a_cut_short_of_the_step_says_how_far_it_moves(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        wider = with_coverage(shipped_catalog, size_step=3)

        issue = one(size_steps(make_subject(scened(("wide", "medium")), catalog=wider)))

        assert issue.message == (
            "'s01' and 's02' are cut together 1 step apart ('wide', 'medium'); "
            "the social family asks 3."
        )

    def test_the_office_scene_keeps_the_size_once(self, make_subject: MakeSubject) -> None:
        assert paths(size_steps(make_subject(scened(OFFICE_SCENE)))) == at(3)

    def test_the_music_video_keeps_the_size_once_in_a_scene_and_not_across_a_card(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(size_steps(make_subject(scened(*SONG_SCENES)))) == at(10)

    def test_a_plan_without_sizes_cannot_be_checked(self, make_subject: MakeSubject) -> None:
        reason = skipped(lambda: size_steps(make_subject(scened((None,) * 3))))

        assert reason == "no shot of the plan names a camera size"


class TestThroughTheCommand:
    def test_both_are_warnings_that_stand(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(scened(("medium",) * 3))

        first = finding_of(report, "SHT-086")
        second = next(each for each in report["findings"] if each["rule"] == "SHT-087")
        assert (first["severity"], first["tier"], first["path"]) == (
            "warning",
            "craft_default",
            "shots[0].camera.size",
        )
        assert (second["severity"], "waiver" in second) == ("warning", False)

    def test_a_varied_scene_has_neither_finding(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(scened(("wide", "medium", "close-up")))

        assert rules_found(report).isdisjoint({"SHT-086", "SHT-087"})

    def test_both_run_on_a_plan_with_cameras_and_skip_on_a_plan_without(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(scened(("wide", "medium", "close-up")))
        _, bare, _ = check_package(base="kitchen")

        assert {"plan.scene_coverage", "plan.size_steps"} <= checks_run(report)
        assert skipped_because(bare)["plan.scene_coverage"] == (
            "no shot of the plan names a camera size"
        )
