"""SHT-026: a cut keeps the camera side and the screen direction, or the later shot says why."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.ledger_flips import FlipKind, axis_flips, find_flips, flips_between, staged_cuts
from dramakit.package import Package
from dramakit.shot_list import in_play_order
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths, skipped
from ledger_docs import (
    BOAT,
    FISHERMAN,
    Edits,
    Json,
    at,
    checks_run,
    finding_of,
    restaged,
    rules_found,
    single_scene,
    staging,
)

MakeSubject = Callable[..., Subject]
MakePackage = Callable[..., Package]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

REASON = "The boat swings round the pier end."
NO_STAGED_CUT = "no cut joins two staged shots of one scene, so no direction is compared"
# A file with no reason leaves the field out; a null in it would break the package contract.
WITHOUT_REASON = {
    "shots[3].staging": lambda kept: {key: value for key, value in kept.items() if key != "reason"}
}


def cut(before: Json, after: Json) -> Edits:
    """Two staged shots in the second scene, the last of them cut to; the others are not staged."""
    return restaged(None, None, before, after)


def sides(first: str, second: str) -> Edits:
    return cut(staging(first, FISHERMAN), staging(second, FISHERMAN))


def turned(before: str, after: str) -> Edits:
    return cut(
        staging("a", at("fisherman", "left", before)), staging("a", at("fisherman", "left", after))
    )


def swapped(before: tuple[Json, ...], after: tuple[Json, ...]) -> Edits:
    return cut(staging("a", *before), staging("a", *after))


class TestTheCameraSide:
    @pytest.mark.parametrize(("before", "after"), [("a", "b"), ("b", "a")])
    def test_a_cut_to_the_other_side_is_flagged_at_the_side_of_the_later_shot(
        self, make_subject: MakeSubject, before: str, after: str
    ) -> None:
        issues = axis_flips(make_subject(sides(before, after)))

        assert paths(issues) == ["shots[3].staging.camera_side"]

    @pytest.mark.parametrize("side", ["a", "b"])
    def test_a_cut_that_keeps_the_side_holds(self, make_subject: MakeSubject, side: str) -> None:
        assert axis_flips(make_subject(sides(side, side))) == []

    def test_the_subjects_mirrored_by_the_new_side_are_not_flagged_again(
        self, make_subject: MakeSubject
    ) -> None:
        edits = cut(
            staging("a", FISHERMAN, BOAT),
            staging("b", at("fisherman", "right", "left"), at("boat", "left", "right")),
        )

        assert paths(axis_flips(make_subject(edits))) == ["shots[3].staging.camera_side"]

    def test_the_issue_names_the_shots_the_sides_and_the_scene(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(axis_flips(make_subject(sides("a", "b"))))

        assert (issue.message, issue.quote) == (
            "'s04' is staged on camera side b after 's03' on side a, which crosses the line of "
            "action, and the cut inside scene 'sc2' gives no reason for it.",
            "shots[3].staging.camera_side is 'b' and shots[2].staging.camera_side is 'a' at a cut "
            "inside scene 'sc2'; shots[3].staging.reason is not set",
        )

    def test_the_fix_is_a_creative_one_that_offers_the_reason(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(axis_flips(make_subject(sides("a", "b"))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Stage 's04' as 's03' is staged, or set shots[3].staging.reason to the cause the "
            "audience sees for it.",
        )


class TestTheOrderOfTheSubjects:
    @pytest.mark.parametrize(
        ("before", "after", "path"),
        [
            pytest.param(
                (FISHERMAN, BOAT),
                (at("fisherman", "right", "right"), at("boat", "left", "left")),
                "shots[3].staging.subjects[0].screen",
                id="left and right swap",
            ),
            pytest.param(
                (at("a", "left", "camera"), at("b", "center", "camera")),
                (at("a", "center", "camera"), at("b", "left", "camera")),
                "shots[3].staging.subjects[0].screen",
                id="left and centre swap",
            ),
            pytest.param(
                (at("a", "center", "away"), at("b", "right", "away")),
                (at("a", "right", "away"), at("b", "center", "away")),
                "shots[3].staging.subjects[0].screen",
                id="centre and right swap",
            ),
            pytest.param(
                (FISHERMAN, BOAT),
                (at("boat", "left", "left"), at("fisherman", "right", "right")),
                "shots[3].staging.subjects[0].screen",
                id="the later shot lists them the other way round",
            ),
            pytest.param(
                (FISHERMAN, BOAT),
                (
                    at("crowd", "center", "camera"),
                    at("fisherman", "right", "right"),
                    at("boat", "left", "left"),
                ),
                "shots[3].staging.subjects[1].screen",
                id="a third subject listed first moves the path to the pair",
            ),
        ],
    )
    def test_two_subjects_that_swap_their_order_across_the_frame_are_flagged(
        self,
        make_subject: MakeSubject,
        before: tuple[Json, ...],
        after: tuple[Json, ...],
        path: str,
    ) -> None:
        assert paths(axis_flips(make_subject(swapped(before, after)))) == [path]

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left")),
                (at("a", "center", "right"), at("b", "right", "left")),
                id="one moves and the order stays",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "center", "left")),
                (at("a", "center", "right"), at("b", "right", "left")),
                id="both move along the frame",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "left", "left")),
                (at("a", "left", "right"), at("b", "right", "left")),
                id="two on one place have no order before",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left")),
                (at("a", "center", "right"), at("b", "center", "left")),
                id="two on one place have no order after",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left")),
                (at("b", "left", "left"), at("c", "right", "left")),
                id="one subject left the frame and another came in",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left")),
                (at("a", "right", "right"),),
                id="only one of the two is left",
            ),
            pytest.param(
                (FISHERMAN, BOAT),
                (BOAT, FISHERMAN),
                id="the same places listed the other way round",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left"), at("a", "right", "left")),
                (at("a", "left", "right"), at("b", "right", "left")),
                id="an id listed twice counts at its first place",
            ),
            pytest.param(
                (at("a", "left", "right"), at("b", "right", "left")),
                (at("a", "left", "right"), at("b", "right", "left"), at("b", "left", "right")),
                id="an id listed twice later counts at its first place",
            ),
        ],
    )
    def test_subjects_that_keep_their_order_or_have_none_hold(
        self, make_subject: MakeSubject, before: tuple[Json, ...], after: tuple[Json, ...]
    ) -> None:
        assert axis_flips(make_subject(swapped(before, after))) == []

    def test_every_pair_that_changes_its_order_is_flagged(self, make_subject: MakeSubject) -> None:
        row = (at("a", "left", "camera"), at("b", "center", "camera"), at("c", "right", "camera"))
        back = (at("a", "right", "camera"), at("b", "center", "camera"), at("c", "left", "camera"))

        issues = axis_flips(make_subject(swapped(row, back)))

        assert [(issue.message.split(" in ")[0], issue.path) for issue in issues] == [
            ("'a' stands left of 'b'", "shots[3].staging.subjects[0].screen"),
            ("'a' stands left of 'c'", "shots[3].staging.subjects[0].screen"),
            ("'b' stands left of 'c'", "shots[3].staging.subjects[1].screen"),
        ]

    def test_the_pair_is_named_in_the_order_the_earlier_shot_lists_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = swapped(
            (FISHERMAN, BOAT), (at("boat", "left", "left"), at("fisherman", "right", "right"))
        )

        issue = one(axis_flips(make_subject(edits)))

        assert issue.message.startswith(
            "'fisherman' stands left of 'boat' in 's03' and right of 'boat' in 's04', "
        )

    def test_the_issue_says_who_stands_on_which_side_of_whom_in_which_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = swapped(
            (FISHERMAN, BOAT), (at("fisherman", "right", "right"), at("boat", "left", "left"))
        )

        issue = one(axis_flips(make_subject(edits)))

        assert (issue.message, issue.quote) == (
            "'fisherman' stands left of 'boat' in 's03' and right of 'boat' in 's04', and the cut "
            "inside scene 'sc2' gives no reason for it.",
            "shots[2].staging.subjects[].screen puts 'fisherman' left of 'boat' and "
            "shots[3].staging.subjects[].screen puts 'fisherman' right of 'boat' at a cut inside "
            "scene 'sc2'; shots[3].staging.reason is not set",
        )


class TestTheFacingOfTheSubjects:
    @pytest.mark.parametrize(("before", "after"), [("right", "left"), ("left", "right")])
    def test_a_subject_that_turns_between_left_and_right_is_flagged(
        self, make_subject: MakeSubject, before: str, after: str
    ) -> None:
        issues = axis_flips(make_subject(turned(before, after)))

        assert paths(issues) == ["shots[3].staging.subjects[0].facing"]

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            ("left", "left"),
            ("right", "right"),
            ("left", "camera"),
            ("camera", "right"),
            ("away", "left"),
            ("right", "away"),
            ("camera", "away"),
            ("camera", "camera"),
        ],
    )
    def test_a_turn_that_is_no_direction_across_the_frame_holds(
        self, make_subject: MakeSubject, before: str, after: str
    ) -> None:
        assert axis_flips(make_subject(turned(before, after))) == []

    def test_the_issue_names_the_subject_where_each_shot_lists_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = cut(
            staging("a", at("fisherman", "left", "right"), at("boat", "right", "left")),
            staging("a", at("boat", "right", "left"), at("fisherman", "left", "left")),
        )

        issue = one(axis_flips(make_subject(edits)))

        assert (issue.path, issue.quote) == (
            "shots[3].staging.subjects[1].facing",
            "shots[3].staging.subjects[1].facing is 'left' and "
            "shots[2].staging.subjects[0].facing is 'right' at a cut inside scene 'sc2'; "
            "shots[3].staging.reason is not set",
        )

    def test_a_subject_that_is_in_one_shot_only_is_not_compared(
        self, make_subject: MakeSubject
    ) -> None:
        edits = cut(
            staging("a", at("fisherman", "left", "right")),
            staging("a", at("boat", "left", "left")),
        )

        assert axis_flips(make_subject(edits)) == []

    def test_the_issue_says_who_turns_and_between_which_shots(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(axis_flips(make_subject(turned("right", "left"))))

        assert (issue.message, issue.quote) == (
            "'fisherman' faces right in 's03' and left in 's04', and the cut inside scene 'sc2' "
            "gives no reason for it.",
            "shots[3].staging.subjects[0].facing is 'left' and "
            "shots[2].staging.subjects[0].facing is 'right' at a cut inside scene 'sc2'; "
            "shots[3].staging.reason is not set",
        )

    def test_a_cut_with_an_order_flip_and_a_turn_flags_both(
        self, make_subject: MakeSubject
    ) -> None:
        edits = swapped(
            (at("a", "left", "right"), at("b", "right", "right")),
            (at("a", "right", "left"), at("b", "left", "right")),
        )

        issues = axis_flips(make_subject(edits))

        assert paths(issues) == [
            "shots[3].staging.subjects[0].screen",
            "shots[3].staging.subjects[0].facing",
        ]


class TestWhichCutsAreJudged:
    def test_a_flip_between_two_scenes_is_not_judged(self, make_subject: MakeSubject) -> None:
        edits = restaged(None, staging("a", FISHERMAN), staging("b", FISHERMAN), None) | {
            "shots[2].transition": "cut"
        }

        assert skipped(lambda: axis_flips(make_subject(edits))) == NO_STAGED_CUT

    def test_a_flip_at_a_continuous_join_is_left_to_the_join_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = sides("a", "b") | {"shots[3].transition": "continuous"}

        assert skipped(lambda: axis_flips(make_subject(edits))) == NO_STAGED_CUT

    def test_a_shot_that_names_no_transition_is_cut_to(self, make_subject: MakeSubject) -> None:
        edits = sides("a", "b") | {"shots[3].transition": None}

        assert paths(axis_flips(make_subject(edits))) == ["shots[3].staging.camera_side"]

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(restaged(None, None, None, staging("b", FISHERMAN)), id="earlier"),
            pytest.param(restaged(None, None, staging("a", FISHERMAN), None), id="later"),
        ],
    )
    def test_a_cut_next_to_a_shot_without_staging_is_not_judged(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        assert skipped(lambda: axis_flips(make_subject(edits))) == NO_STAGED_CUT

    def test_two_staged_shots_with_one_that_is_not_between_them_are_not_compared(
        self, make_subject: MakeSubject
    ) -> None:
        edits = single_scene() | restaged(
            staging("a", FISHERMAN), None, staging("b", FISHERMAN), staging("b", FISHERMAN)
        )

        assert axis_flips(make_subject(edits)) == []

    def test_every_cut_of_a_scene_is_judged(self, make_subject: MakeSubject) -> None:
        edits = single_scene() | restaged(
            staging("a", FISHERMAN),
            staging("b", FISHERMAN),
            staging("a", FISHERMAN),
            staging("a", FISHERMAN),
        )

        assert paths(axis_flips(make_subject(edits))) == [
            "shots[1].staging.camera_side",
            "shots[2].staging.camera_side",
        ]


class TestTheReason:
    def test_a_reason_on_the_later_shot_excuses_the_flip(self, make_subject: MakeSubject) -> None:
        edits = cut(staging("a", FISHERMAN), staging("b", FISHERMAN, reason=REASON))

        assert axis_flips(make_subject(edits)) == []

    @pytest.mark.parametrize("reason", ["", " ", "\n\t "])
    def test_a_blank_reason_is_no_reason(self, make_subject: MakeSubject, reason: str) -> None:
        edits = cut(staging("a", FISHERMAN), staging("b", FISHERMAN, reason=reason))

        assert paths(axis_flips(make_subject(edits))) == ["shots[3].staging.camera_side"]

    def test_a_reason_on_the_earlier_shot_does_not_excuse_the_cut(
        self, make_subject: MakeSubject
    ) -> None:
        edits = cut(staging("a", FISHERMAN, reason=REASON), staging("b", FISHERMAN))

        assert paths(axis_flips(make_subject(edits))) == ["shots[3].staging.camera_side"]

    def test_one_reason_excuses_every_flip_of_its_cut(self, make_subject: MakeSubject) -> None:
        edits = swapped(
            (at("a", "left", "right"), at("b", "right", "right")),
            (at("a", "right", "left"), at("b", "left", "right")),
        )
        reasoned = edits | {"shots[3].staging.reason": REASON}

        assert axis_flips(make_subject(reasoned)) == []

    def test_a_reason_excuses_its_own_cut_only(self, make_subject: MakeSubject) -> None:
        edits = single_scene() | restaged(
            staging("a", FISHERMAN),
            staging("b", FISHERMAN, reason=REASON),
            staging("a", FISHERMAN),
            staging("a", FISHERMAN),
        )

        assert paths(axis_flips(make_subject(edits))) == ["shots[2].staging.camera_side"]


class TestWhatCannotBeJudged:
    def test_a_package_where_no_shot_has_staging_is_not_judged_clean(
        self, make_subject: MakeSubject
    ) -> None:
        edits = restaged(None, None, None, None)

        with pytest.raises(Unavailable, match="no shot of the package carries staging"):
            axis_flips(make_subject(edits))

    def test_a_footage_package_is_not_judged_clean(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="no shot of the package carries staging"):
            axis_flips(make_subject(base="kitchen"))

    def test_staging_on_one_shot_only_leaves_nothing_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        edits = restaged(staging("a", FISHERMAN), None, None, None)

        assert skipped(lambda: axis_flips(make_subject(edits))) == NO_STAGED_CUT

    def test_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert axis_flips(make_subject()) == []


class TestThePlayOrder:
    def test_the_cut_is_the_one_between_neighbours_in_play_not_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = restaged(staging("b", FISHERMAN), staging("a", FISHERMAN), None, None) | {
            "shots[0].order": 2,
            "shots[1].order": 1,
        }

        assert paths(axis_flips(make_subject(edits))) == ["shots[0].staging.camera_side"]

    def test_the_transition_that_counts_is_the_one_of_the_shot_that_plays_later(
        self, make_subject: MakeSubject
    ) -> None:
        edits = restaged(staging("b", FISHERMAN), staging("a", FISHERMAN), None, None) | {
            "shots[0].order": 2,
            "shots[1].order": 1,
            "shots[0].transition": "continuous",
        }

        assert skipped(lambda: axis_flips(make_subject(edits))) == NO_STAGED_CUT


class TestTheFlipsOfAPackage:
    def test_the_kinds_are_named_as_the_ledger_prints_them(self) -> None:
        assert [kind.value for kind in FlipKind] == ["axis", "order", "facing"]

    def test_each_flip_has_its_kind_its_shots_and_its_place(
        self, make_package: MakePackage
    ) -> None:
        edits = single_scene() | restaged(
            staging("a", FISHERMAN, BOAT),
            staging("b", FISHERMAN, BOAT),
            staging("b", at("fisherman", "right", "right"), at("boat", "left", "left")),
            staging("b", at("fisherman", "right", "left"), at("boat", "left", "left")),
        )

        flips = find_flips(make_package(edits))

        assert [(f.kind, f.earlier.shot.id, f.later.shot.id, f.path) for f in flips] == [
            (FlipKind.AXIS, "s01", "s02", "shots[1].staging.camera_side"),
            (FlipKind.ORDER, "s02", "s03", "shots[2].staging.subjects[0].screen"),
            (FlipKind.FACING, "s03", "s04", "shots[3].staging.subjects[0].facing"),
        ]

    def test_a_flip_with_a_reason_is_still_listed_with_it(self, make_package: MakePackage) -> None:
        [flip] = find_flips(make_package(sides("a", "b") | {"shots[3].staging.reason": REASON}))

        assert flip.reason == REASON

    @pytest.mark.parametrize("reason", [None, "", "  "])
    def test_a_flip_without_a_reason_reads_none(
        self, make_package: MakePackage, reason: str | None
    ) -> None:
        [flip] = find_flips(make_package(sides("a", "b") | {"shots[3].staging.reason": reason}))

        assert flip.reason is None

    def test_a_package_without_flips_lists_none(self, make_package: MakePackage) -> None:
        assert find_flips(make_package(sides("a", "a"))) == []

    def test_the_cuts_to_judge_are_the_staged_neighbours_of_a_scene(
        self, make_package: MakePackage
    ) -> None:
        edits = single_scene() | restaged(staging("a"), staging("a"), None, staging("a"))

        cuts = staged_cuts(in_play_order(make_package(edits)))

        assert [(earlier.shot.id, later.shot.id) for earlier, later in cuts] == [("s01", "s02")]

    def test_a_cut_cannot_be_compared_when_a_shot_has_no_staging(
        self, make_package: MakePackage
    ) -> None:
        played = in_play_order(make_package(restaged(None, None, staging("a"), None)))

        with pytest.raises(ValueError, match="the shot 's04' has no staging to compare"):
            flips_between(played[2], played[3])


class TestInTheCheckRun:
    def test_the_example_runs_the_check_and_finds_nothing(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package()

        assert status == 0
        assert "ledger.axis_flips" in checks_run(report)
        assert "SHT-026" not in rules_found(report)

    def test_a_flip_without_a_reason_is_a_warning_that_does_not_block(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(WITHOUT_REASON)

        found = finding_of(report, "SHT-026")
        assert (status, found["severity"], found["path"], found["fix_kind"]) == (
            0,
            "warning",
            "shots[3].staging.camera_side",
            "creative",
        )

    def test_the_footage_example_does_not_run_the_check(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="kitchen")

        assert "ledger.axis_flips" not in checks_run(report)
