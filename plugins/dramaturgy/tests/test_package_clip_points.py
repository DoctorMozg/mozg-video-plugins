"""SHT-043: a footage shot names its clip and both points; a generated shot may name a window."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind, Issue
from dramakit.package_clip_points import clip_points
from dramakit.subject import Unavailable
from footage_docs import cut
from issue_docs import one, paths
from package_docs import Json, MakeSubject
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

# The kitchen example cuts f01 and f02 from footage; f03 is a still and f04 a title.
FOOTAGE, STILL, TITLE = 0, 2, 3
WHOLE_RANGE = {"clip_id": "A001_C003", "in_s": 12, "out_s": 17}


def lacking(place: int, *members: str) -> Json:
    """The edit that takes these members out of a shot."""
    return {f"shots[{place}].{member}": None for member in members}


def holding(place: int, **members: object) -> Json:
    """The edit that gives a shot these members."""
    return {f"shots[{place}].{member}": value for member, value in members.items()}


def judged(
    make_subject: MakeSubject, edits: Json | None = None, base: str = "kitchen"
) -> list[Issue]:
    return clip_points(make_subject(edits, base=base))


class TestShotsThatHold:
    @pytest.mark.parametrize("base", ["kitchen", "harbour"])
    def test_the_examples_keep_their_ranges_where_they_have_them(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert judged(make_subject, base=base) == []

    def test_an_in_point_at_zero_is_a_point(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, cut(FOOTAGE, 0, 5)) == []

    def test_a_range_that_is_wrong_in_itself_is_left_to_the_range_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, cut(FOOTAGE, 12, 12)) == []

    def test_a_clip_that_the_inventory_lacks_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, {"shots[0].clip_id": "NO_SUCH_CLIP"}) == []


class TestAFootageShotThatLacksAMember:
    @pytest.mark.parametrize(
        ("members", "said"),
        [
            pytest.param(("clip_id",), "no clip", id="the clip"),
            pytest.param(("in_s",), "no in point", id="the in point"),
            pytest.param(("out_s",), "no out point", id="the out point"),
            pytest.param(("clip_id", "in_s"), "no clip and no in point", id="clip and in point"),
            pytest.param(("in_s", "out_s"), "no in point and no out point", id="both points"),
            pytest.param(
                ("clip_id", "in_s", "out_s"), "no clip, no in point and no out point", id="all"
            ),
        ],
    )
    def test_the_shot_is_told_what_it_names_no_more(
        self, make_subject: MakeSubject, members: tuple[str, ...], said: str
    ) -> None:
        issue = one(judged(make_subject, lacking(FOOTAGE, *members)))

        assert (issue.path, issue.message) == ("shots[0]", f"The footage shot 'f01' names {said}.")

    def test_the_finding_says_what_the_shot_is_held_to_and_what_to_do(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, lacking(FOOTAGE, "in_s", "out_s")))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[0].origin is footage and shots[0] lacks in_s and out_s; a footage shot is cut "
            "from the stretch of a clip that these name",
            FixKind.CREATIVE,
            "Set in_s and out_s to the stretch of footage the shot is cut from, or give the shot "
            "another origin if no footage is cut for it.",
        )

    def test_the_second_footage_shot_is_judged_at_its_own_place(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(judged(make_subject, lacking(1, "out_s"))) == ["shots[1]"]


class TestAShotOfAnotherOriginThatHoldsAMember:
    @pytest.mark.parametrize(
        ("place", "origin", "shot_id"),
        [
            pytest.param(STILL, "still", "f03", id="a still"),
            pytest.param(TITLE, "title", "f04", id="a title"),
        ],
    )
    @pytest.mark.parametrize(
        ("members", "said"),
        [
            pytest.param({"clip_id": "A001_C003"}, "a clip", id="a clip"),
            pytest.param({"in_s": 3}, "an in point", id="an in point"),
            pytest.param({"out_s": 8}, "an out point", id="an out point"),
            pytest.param({"in_s": 0}, "an in point", id="an in point at zero"),
            pytest.param(WHOLE_RANGE, "a clip, an in point and an out point", id="the range"),
        ],
    )
    def test_the_shot_is_told_that_only_footage_is_cut_from_a_clip(
        self,
        make_subject: MakeSubject,
        place: int,
        origin: str,
        shot_id: str,
        members: Json,
        said: str,
    ) -> None:
        issue = one(judged(make_subject, holding(place, **members)))

        assert (issue.path, issue.message) == (
            f"shots[{place}]",
            f"The {origin} shot '{shot_id}' names {said}, and only a footage shot is cut from "
            "a clip.",
        )

    def test_a_generated_shot_may_show_a_window_of_its_take(
        self, make_subject: MakeSubject
    ) -> None:
        edits = holding(0, in_s=1, out_s=4) | {"shots[0].take_s": 6}

        assert judged(make_subject, edits, base="harbour") == []

    def test_a_generated_shot_that_names_a_clip_with_its_window_is_told_only_of_the_clip(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            judged(make_subject, holding(0, clip_id="A001_C003", in_s=1, out_s=4), base="harbour")
        )

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The generated shot 's01' names a clip, and only a footage shot is cut from a clip.",
            "shots[0].origin is generated and shots[0] holds clip_id; a generated shot holds "
            "in_s and out_s, the window of its take, and never a clip",
            "Take clip_id out of the shot, or set its origin to footage if it is cut from the "
            "clip.",
        )

    def test_a_generated_shot_is_held_to_it_too(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, holding(0, clip_id="A001_C003"), base="harbour"))

        assert issue.message == (
            "The generated shot 's01' names a clip, and only a footage shot is cut from a clip."
        )

    def test_the_finding_says_what_the_shot_is_held_to_and_what_to_do(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, holding(STILL, **WHOLE_RANGE)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].origin is still and shots[2] holds clip_id, in_s and out_s; a shot of any "
            "origin but footage holds none of them",
            FixKind.CREATIVE,
            "Take clip_id, in_s and out_s out of the shot, or set its origin to footage if it is "
            "cut from the clip.",
        )

    def test_a_clip_id_that_is_no_clip_is_told_here_and_by_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, holding(STILL, clip_id="NO_SUCH_CLIP")))

        assert issue.path == "shots[2]"


class TestSeveralShots:
    def test_each_shot_that_breaks_the_rule_is_a_finding_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = holding(TITLE, out_s=3) | lacking(1, "out_s") | lacking(FOOTAGE, "clip_id")

        assert paths(judged(make_subject, edits)) == ["shots[0]", "shots[1]", "shots[3]"]

    def test_a_shot_that_holds_what_it_should_between_two_that_do_not_is_not_told(
        self, make_subject: MakeSubject
    ) -> None:
        edits = lacking(FOOTAGE, "in_s") | holding(STILL, in_s=1)

        assert paths(judged(make_subject, edits)) == ["shots[0]", "shots[2]"]


class TestWhenThereIsNothingToRead:
    def test_a_package_with_no_shot_has_nothing_to_judge(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="the package has no shot"):
            judged(make_subject, {"shots": []})


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_shots_tells_the_fault(self, write_cut: WriteCut) -> None:
        package = write_cut("shots", base="kitchen", edits=lacking(FOOTAGE, "clip_id"))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-043")) == (EXIT_FAILED, [("shots[0]", "error")])

    def test_a_still_with_a_range_is_told_at_that_stage_too(self, write_cut: WriteCut) -> None:
        package = write_cut("shots", base="kitchen", edits=holding(STILL, **WHOLE_RANGE))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-043")) == (EXIT_FAILED, [("shots[2]", "error")])

    def test_the_whole_package_is_told_the_fault_once_by_this_rule_and_the_export_says_nothing(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut(None, base="kitchen", edits=lacking(FOOTAGE, "clip_id"))

        _, report, _ = check_at(package)

        assert (findings_of(report, "SHT-043"), findings_of(report, "PKG-006")) == (
            [("shots[0]", "error")],
            [],
        )

    def test_the_contract_check_still_tells_the_member_it_misses(self, write_cut: WriteCut) -> None:
        package = write_cut(None, base="kitchen", edits=lacking(FOOTAGE, "clip_id"))

        _, report, _ = check_at(package)

        assert findings_of(report, "PKG-001") == [("shots[0].clip_id", "error")]

    def test_a_package_that_keeps_its_ranges_passes_the_stage(self, write_cut: WriteCut) -> None:
        status, report, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (status, findings_of(report, "SHT-043"), "SHT-043" in ran) == (EXIT_OK, [], True)

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible", base="kitchen"), "--stage", "bible")

        assert ("SHT-043" in due(at), "SHT-043" in earlier["later"]) == (True, True)
