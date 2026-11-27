"""SHT-044: two footage shots do not cut the same moment of one clip."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_OK
from dramakit.findings import FixKind, Issue
from dramakit.package_clip_overlaps import clip_overlaps
from footage_docs import cut
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

# The kitchen example cuts f01 from A001_C003 at 12 to 17 s and f02 from A001_C007 at 3 to 8 s.
SECOND_ON_FIRST_CLIP: Json = {"shots[1].clip_id": "A001_C003"}
NOTHING_TO_COMPARE = "no clip is cut by two footage shots, so no stretch can overlap another"


def second_cut(in_s: float, out_s: float) -> Json:
    """The edit that cuts the second shot from the clip of the first, at these points."""
    return SECOND_ON_FIRST_CLIP | cut(1, in_s, out_s)


def judged(make_subject: MakeSubject, edits: Json | None = None) -> list[Issue]:
    return clip_overlaps(make_subject(edits, base="kitchen"))


class TestStretchesThatDoNotOverlap:
    @pytest.mark.parametrize(
        ("in_s", "out_s"),
        [
            pytest.param(17, 22, id="the second starts where the first ends"),
            pytest.param(7, 12, id="the second ends where the first starts"),
            pytest.param(20, 25, id="a gap between them"),
            pytest.param(0, 5, id="the second before the first"),
        ],
    )
    def test_stretches_that_only_touch_or_lie_apart_are_no_repeat(
        self, make_subject: MakeSubject, in_s: float, out_s: float
    ) -> None:
        assert judged(make_subject, second_cut(in_s, out_s)) == []


class TestStretchesThatOverlap:
    def test_the_shot_that_starts_inside_the_other_is_the_finding(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, second_cut(14, 19)))

        assert (issue.path, issue.message) == (
            "shots[1].in_s",
            "The clip A001_C003 shows one moment twice, in shot f01 (12-17 s) and in shot f02 "
            "(14-19 s).",
        )

    def test_the_finding_says_what_was_compared_and_what_to_do(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, second_cut(14, 19)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[0] cuts 12 to 17 s of 'A001_C003' and shots[1] cuts 14 to 19 s of it; the two "
            "stretches share a moment",
            FixKind.CREATIVE,
            "Cut shot 'f02' from another part of the clip, or keep the repeat if the same moment "
            "is meant to be seen twice.",
        )

    @pytest.mark.parametrize(
        ("in_s", "out_s"),
        [
            pytest.param(12, 17, id="the same stretch twice"),
            pytest.param(13, 15, id="one inside the other"),
            pytest.param(16.5, 21.5, id="a half second shared"),
        ],
    )
    def test_any_shared_moment_is_a_repeat(
        self, make_subject: MakeSubject, in_s: float, out_s: float
    ) -> None:
        assert paths(judged(make_subject, second_cut(in_s, out_s))) == ["shots[1].in_s"]

    def test_the_shot_that_lies_later_in_the_clip_is_named_whatever_its_place_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = second_cut(8, 13) | cut(0, 12, 17)

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message) == (
            "shots[0].in_s",
            "The clip A001_C003 shows one moment twice, in shot f02 (8-13 s) and in shot f01 "
            "(12-17 s).",
        )

    def test_a_third_stretch_that_reaches_into_the_second_is_a_second_finding(
        self, make_subject: MakeSubject
    ) -> None:
        edits = second_cut(14, 19) | {
            "shots[2].origin": "footage",
            "shots[2].clip_id": "A001_C003",
            **cut(2, 16, 21),
        }

        assert paths(judged(make_subject, edits)) == ["shots[1].in_s", "shots[2].in_s"]

    def test_a_shot_that_overlaps_the_stretch_that_reaches_furthest_is_the_one_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (
            cut(0, 10, 30)
            | second_cut(12, 14)
            | {
                "shots[2].origin": "footage",
                "shots[2].clip_id": "A001_C003",
                **cut(2, 20, 25),
            }
        )

        issues = judged(make_subject, edits)

        assert [issue.message for issue in issues] == [
            "The clip A001_C003 shows one moment twice, in shot f01 (10-30 s) and in shot f02 "
            "(12-14 s).",
            "The clip A001_C003 shows one moment twice, in shot f01 (10-30 s) and in shot f03 "
            "(20-25 s).",
        ]


class TestWhatIsNotACandidate:
    def test_stretches_of_different_clips_are_not_compared(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject, cut(1, 12, 17))) == NOTHING_TO_COMPARE

    def test_a_shot_whose_points_are_wrong_in_themselves_cuts_no_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: judged(make_subject, second_cut(14, 14))) == NOTHING_TO_COMPARE

    def test_a_shot_that_names_no_clip_of_the_footage_cuts_no_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].clip_id": "NO_SUCH_CLIP"} | cut(1, 14, 19)

        assert skipped(lambda: judged(make_subject, edits)) == NOTHING_TO_COMPARE

    def test_a_still_that_holds_a_range_is_no_stretch_of_the_clip(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[2].clip_id": "A001_C003"} | cut(2, 14, 19)

        assert skipped(lambda: judged(make_subject, edits)) == NOTHING_TO_COMPARE


class TestWhenThereIsNothingToRead:
    def test_the_kitchen_example_cuts_each_clip_once(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject)) == NOTHING_TO_COMPARE

    def test_two_clips_with_one_id_leave_the_shots_without_a_clip_to_name(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"footage[1].id": "A001_C003"}

        assert "the clip id 'A001_C003' is on two clips" in skipped(
            lambda: judged(make_subject, edits)
        )

    def test_a_piece_made_by_generation_has_no_footage_to_cover(
        self, make_subject: MakeSubject
    ) -> None:
        assert "the brief is generated" in skipped(lambda: clip_overlaps(make_subject()))


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_shots_warns_without_failing(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", base="kitchen", edits=second_cut(14, 19))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-044")) == (
            EXIT_OK,
            [("shots[1].in_s", "warning")],
        )

    def test_the_whole_package_is_told_the_same_repeat(self, write_cut: WriteCut) -> None:
        package = write_cut(None, base="kitchen", edits=second_cut(14, 19))

        _, report, _ = check_at(package)

        assert findings_of(report, "SHT-044") == [("shots[1].in_s", "warning")]

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible", base="kitchen"), "--stage", "bible")

        assert ("SHT-044" in due(at), "SHT-044" in earlier["later"]) == (True, True)

    def test_a_generated_package_is_outside_the_rule(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut("shots"), "--stage", "shots")

        assert "SHT-044" not in due(report)
