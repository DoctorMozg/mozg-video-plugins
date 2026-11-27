"""SHT-061: the shots in which a face performs are not all framed the same way."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.vocab_performance import MIN_SHOTS
from face_source_docs import Edits, framed, lip_synced, synced
from face_view_docs import combined
from issue_docs import one, paths, skipped
from take_docs import reuse_of
from vocab_docs import MakeSubject, found

VARIETY = "vocab.performance_variety"
TOO_FEW = f"fewer than {MIN_SHOTS} generated shots are song-synced or lip-synced"
SIZE = "shots[0].camera.size"
ANGLE = "shots[0].camera.angle"


def alike(*shots: int, size: str = "medium close-up", **staging: str) -> Edits:
    """Edits that frame these shots the same way, each from a different angle."""
    angles = ("eye level", "low angle", "high angle", "eye level")
    return combined(*(framed(shot, size=size, angle=angles[shot], **staging) for shot in shots))


def lone(shot: int, size: str, angle: str = "eye level", **staging: str) -> Edits:
    return framed(shot, size=size, angle=angle, **staging)


class TestTooFewToCompare:
    def test_a_package_with_no_performance_shot_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: found(VARIETY, make_subject())) == TOO_FEW

    def test_two_performance_shots_are_too_few(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(lip_synced(0, 1), alike(0, 1)))

        assert skipped(lambda: found(VARIETY, subject)) == TOO_FEW

    def test_shots_that_perform_nothing_do_not_count(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(lip_synced(0, 1), alike(0, 1, 2)))

        assert skipped(lambda: found(VARIETY, subject)) == TOO_FEW

    def test_a_reuse_of_a_take_is_not_another_performance(self, make_subject: MakeSubject) -> None:
        window = {f"shots[3].{field}": value for field, value in reuse_of("s01", 0, 2).items()}
        subject = make_subject(combined(lip_synced(0, 1, 3), alike(0, 1), window))

        assert skipped(lambda: found(VARIETY, subject)) == TOO_FEW

    def test_both_kinds_of_performance_count_together(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(lip_synced(0), synced(1, 2), alike(0, 1, 2)))

        assert paths(found(VARIETY, subject)) == [SIZE]


class TestFramedAlike:
    def test_the_example_with_three_different_framings_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide", "low angle"),
            lone(1, "medium", "eye level"),
            lone(2, "close-up", "high angle"),
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_three_shots_framed_alike_are_flagged_at_the_first_of_them(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(VARIETY, make_subject(combined(lip_synced(0, 1, 2), alike(0, 1, 2)))))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            SIZE,
            "3 of the 3 shots in which a face performs ('s01', 's02', 's03') share the size "
            "'medium close-up' and the same facing and turn (facing camera, front).",
            f"{SIZE} is 'medium close-up'; the staging of the 3 shots reads alike",
            FixKind.CREATIVE,
            "Vary the size, or the facing and turn, of some of these shots, or keep them with "
            "a reason if the sameness is the point.",
        )

    def test_more_than_half_is_enough_and_half_is_not(self, make_subject: MakeSubject) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            alike(0, 1),
            lone(2, "wide", "high angle"),
            lone(3, "close-up", "low angle", facing="left"),
        )
        two_of_four = make_subject(edits)
        three_of_four = make_subject(combined(edits, alike(0, 1, 2)))

        assert found(VARIETY, two_of_four) == []
        assert paths(found(VARIETY, three_of_four)) == [SIZE]

    def test_the_largest_group_is_the_one_told(self, make_subject: MakeSubject) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            lone(0, "wide", "low angle"),
            alike(1, 2, 3),
        )

        issue = one(found(VARIETY, make_subject(edits)))

        assert issue.path == "shots[1].camera.size"
        assert "3 of the 4 shots" in issue.message

    @pytest.mark.parametrize("other", ["Medium Close-Up", "medium-close-up"])
    def test_a_size_is_the_same_whatever_the_case_or_hyphens(
        self, make_subject: MakeSubject, other: str
    ) -> None:
        edits = combined(lip_synced(0, 1, 2), alike(0, 1, 2), lone(2, other, "high angle"))

        assert paths(found(VARIETY, make_subject(edits))) == [SIZE]

    def test_a_different_facing_makes_a_different_framing(self, make_subject: MakeSubject) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            alike(0, 1),
            lone(2, "medium close-up", "high angle", facing="left"),
            lone(3, "wide", "low angle"),
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_a_different_turn_makes_a_different_framing(self, make_subject: MakeSubject) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            alike(0, 1),
            lone(2, "medium close-up", "high angle", turn="profile"),
            lone(3, "wide", "low angle"),
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_a_turn_the_facing_implies_is_the_same_as_no_turn(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            alike(0, 1),
            lone(2, "medium close-up", "high angle", turn="front"),
        )

        assert paths(found(VARIETY, make_subject(edits))) == [SIZE]

    def test_the_staging_is_said_for_every_character_staged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(lip_synced(0, 1, 2), alike(0, 1, 2, facing="left", turn="three_quarter"))

        [issue] = found(VARIETY, make_subject(edits))

        assert "(facing left, three_quarter)" in issue.message

    def test_a_shot_that_tells_no_size_or_no_staging_counts_but_joins_no_group(
        self, make_subject: MakeSubject
    ) -> None:
        base = combined(lip_synced(0, 1, 2, 3), alike(0, 1, 2))
        no_size = {"shots[3].camera.size": None}
        no_staging = {"shots[3].staging": None}

        assert paths(found(VARIETY, make_subject(combined(base, no_size)))) == [SIZE]
        assert paths(found(VARIETY, make_subject(combined(base, no_staging)))) == [SIZE]

    def test_shots_that_tell_too_little_are_not_blamed_for_sameness(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            alike(0, 1),
            {"shots[2].camera.size": None, "shots[3].staging": None},
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_a_shot_with_nothing_staged_is_a_framing_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2, 3),
            alike(0, 1),
            {"shots[2].camera.size": "medium close-up", "shots[2].staging.subjects": []},
            lone(3, "wide", "low angle"),
        )

        assert found(VARIETY, make_subject(edits)) == []


class TestOneAngle:
    def test_shots_framed_differently_but_shot_from_one_angle_are_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide"),
            lone(1, "medium"),
            lone(2, "close-up"),
        )

        issue = one(found(VARIETY, make_subject(edits)))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            ANGLE,
            "All 3 shots in which a face performs ('s01', 's02', 's03') are shot from one "
            "camera angle, 'eye level'.",
            f"{ANGLE} is 'eye level', and so is the angle of every other performance shot",
            FixKind.CREATIVE,
            "Shoot some of these shots from another angle, or keep them with a reason if the "
            "single angle is the point.",
        )

    @pytest.mark.parametrize("other", ["Eye Level", "eye-level", " eye  level "])
    def test_an_angle_is_the_same_whatever_the_case_hyphens_or_spacing(
        self, make_subject: MakeSubject, other: str
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide"),
            lone(1, "medium", other),
            lone(2, "close-up"),
        )

        assert paths(found(VARIETY, make_subject(edits))) == [ANGLE]

    def test_one_other_angle_is_enough_variety(self, make_subject: MakeSubject) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide"),
            lone(1, "medium", "low angle"),
            lone(2, "close-up"),
        )

        assert found(VARIETY, make_subject(edits)) == []

    @pytest.mark.parametrize("where", [0, 2])
    def test_a_shot_that_tells_no_angle_is_not_taken_for_the_same(
        self, make_subject: MakeSubject, where: int
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide"),
            lone(1, "medium"),
            lone(2, "close-up"),
            {f"shots[{where}].camera.angle": None},
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_a_shot_with_no_camera_at_all_is_not_taken_for_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            lone(0, "wide"),
            lone(1, "medium"),
            lone(2, "close-up"),
            {"shots[1].camera": None},
        )

        assert found(VARIETY, make_subject(edits)) == []

    def test_framing_and_angle_are_both_told_when_both_fail(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            lip_synced(0, 1, 2),
            *(lone(shot, "medium close-up") for shot in (0, 1, 2)),
        )

        assert paths(found(VARIETY, make_subject(edits))) == [SIZE, ANGLE]
