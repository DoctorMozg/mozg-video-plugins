"""The runs of one camera size, SHT-008 for any size and SHT-009 for the close ones, and of one
length, SHT-072."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from catalog_edits import with_generator, with_params
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_runs import (
    close_up_runs,
    length_runs,
    runs_over,
    same_length_run,
    same_size_runs,
)
from dramakit.plan_shots import size_of
from dramakit.shot_list import in_play_order, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT
from issue_docs import one, paths
from plan_docs import (
    Json,
    ShotSpec,
    checks_run,
    finding_of,
    plan,
    rules_found,
    shot_doc,
    sized,
    skipped_because,
    with_close_sizes,
)
from take_docs import reusing

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

WIDE = "wide"
NO_SIZE = None


def at(*positions: int) -> list[str]:
    return [f"shots[{position}].camera.size" for position in positions]


class TestSameSizeRuns:
    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param(("wide", "medium", "wide", "close-up"), id="sizes change"),
            pytest.param(("wide", "wide", "wide", "medium"), id="three in a row is allowed"),
            pytest.param(("wide", "wide", "medium", "wide", "wide"), id="two runs of two"),
            pytest.param(
                ("wide", "wide", "wide", "medium", "wide", "wide", "wide"), id="two runs of three"
            ),
            pytest.param(("wide",), id="a single shot"),
        ],
    )
    def test_a_plan_that_changes_size_in_time_holds(
        self, make_subject: MakeSubject, sizes: tuple[str, ...]
    ) -> None:
        assert same_size_runs(make_subject(sized(*sizes))) == []

    @pytest.mark.parametrize(
        ("sizes", "found"),
        [
            pytest.param((WIDE,) * 4, at(3), id="the fourth shot is the one flagged"),
            pytest.param(("medium", *(WIDE,) * 4), at(4), id="a run after another size"),
            pytest.param((*(WIDE,) * 4, "medium"), at(3), id="a run before another size"),
            pytest.param((WIDE,) * 6, at(3), id="one issue for a run, not for each excess shot"),
            pytest.param(
                (*(WIDE,) * 4, "medium", *("close-up",) * 4), at(3, 8), id="two separate runs"
            ),
            pytest.param(("Wide", "wide ", " WIDE", "wide"), at(3), id="case and spaces ignored"),
            pytest.param(("dutch", "dutch", "dutch", "dutch"), at(3), id="a size of its own"),
        ],
    )
    def test_a_run_longer_than_the_family_allows_is_flagged_at_the_shot_that_breaks_it(
        self, make_subject: MakeSubject, sizes: tuple[str, ...], found: list[str]
    ) -> None:
        assert paths(same_size_runs(make_subject(sized(*sizes)))) == found

    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param((WIDE, WIDE, NO_SIZE, WIDE, WIDE), id="a shot without size"),
            pytest.param((WIDE, WIDE, WIDE, NO_SIZE, WIDE), id="the run ends at an unknown size"),
            pytest.param((WIDE, WIDE, "", WIDE, WIDE, WIDE), id="a blank size is no size"),
            pytest.param((WIDE, WIDE, "  ", WIDE, WIDE), id="a size of spaces is no size"),
        ],
    )
    def test_a_shot_that_names_no_size_ends_the_run_before_it(
        self, make_subject: MakeSubject, sizes: tuple[str | None, ...]
    ) -> None:
        assert same_size_runs(make_subject(sized(*sizes))) == []

    def test_a_shot_without_a_camera_ends_the_run_too(self, make_subject: MakeSubject) -> None:
        bare = ShotSpec(size=NO_SIZE, movement=None)
        edits = plan(ShotSpec(), ShotSpec(), bare, ShotSpec(), ShotSpec())

        assert same_size_runs(make_subject(edits)) == []

    def test_the_shots_are_taken_in_the_order_they_play_not_the_order_they_are_listed(
        self, make_subject: MakeSubject
    ) -> None:
        orders = {f"shots[{place}].order": order for place, order in enumerate((1, 4, 5, 2, 3))}
        edits = sized(WIDE, WIDE, "medium", WIDE, WIDE) | orders

        assert paths(same_size_runs(make_subject(edits))) == at(1)

    @pytest.mark.parametrize(
        ("limit", "sizes", "found"),
        [
            (1, (WIDE, WIDE), at(1)),
            (1, (WIDE, "medium", WIDE), []),
            (2, (WIDE, WIDE, WIDE), at(2)),
            (5, (WIDE,) * 5, []),
            (5, (WIDE,) * 6, at(5)),
        ],
    )
    def test_the_limit_is_the_one_of_the_family(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        limit: int,
        sizes: tuple[str, ...],
        found: list[str],
    ) -> None:
        catalog = with_params(shipped_catalog, "social", same_size_run=limit)

        assert paths(same_size_runs(make_subject(sized(*sizes), catalog=catalog))) == found

    def test_the_issue_says_how_long_the_run_is_where_it_lies_and_what_is_allowed(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(same_size_runs(make_subject(sized(*(WIDE,) * 4))))

        assert (issue.message, issue.quote) == (
            "4 shots in a row keep the size 'wide'; the social family allows 3.",
            "shots[].camera.size is 'wide' from 's01' to 's04' in play order; at most 3 in a row",
        )

    def test_the_fix_is_a_creative_one_naming_the_shot_to_change(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(same_size_runs(make_subject(sized(*(WIDE,) * 4))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give 's04' a size other than 'wide', so the run stops at 3.",
        )

    def test_the_family_is_named_in_the_message(self, make_subject: MakeSubject) -> None:
        issue = one(same_size_runs(make_subject(sized(*(WIDE,) * 4) | {"brief.family": "ad"})))

        assert "the ad family allows" in issue.message

    def test_a_size_that_is_very_long_is_cut_in_the_message(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(same_size_runs(make_subject(sized(*("x" * 500,) * 4))))

        assert f"'{'x' * (SHOWN_LIMIT - 3)}...'" in issue.message
        assert "x" * SHOWN_LIMIT not in issue.message

    def test_the_base_plan_of_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert same_size_runs(make_subject()) == []

    @pytest.mark.parametrize("edits", [{"shots": []}, sized(NO_SIZE, NO_SIZE, NO_SIZE, NO_SIZE)])
    def test_a_plan_where_no_shot_names_a_size_cannot_be_checked(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the plan names a camera size"):
            same_size_runs(make_subject(edits))

    def test_a_footage_plan_without_cameras_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="camera size"):
            same_size_runs(make_subject(base="kitchen"))


class TestShotsThatShowAWindow:
    def test_a_window_of_a_take_keeps_the_size_of_the_take_so_the_run_goes_on(
        self, make_subject: MakeSubject
    ) -> None:
        edits = reusing(sized(*(WIDE,) * 4), 3, "s01", 0, 4)

        issue = one(same_size_runs(make_subject(edits)))

        assert issue.message == "4 shots in a row keep the size 'wide'; the social family allows 3."

    def test_the_size_is_told_where_it_is_written_and_the_advice_names_both_shots(
        self, make_subject: MakeSubject
    ) -> None:
        edits = reusing(sized(*(WIDE,) * 4), 3, "s01", 0, 4)

        issue = one(same_size_runs(make_subject(edits)))

        assert (issue.path, issue.quote, issue.suggested_fix) == (
            "shots[0].camera.size",
            "shots[].camera.size is 'wide' from 's01' to 's04' in play order; at most 3 in a row",
            "Give 's01', which 's04' shows again, a size other than 'wide', so the run stops at 3.",
        )

    def test_a_window_of_a_take_of_another_size_ends_the_run(
        self, make_subject: MakeSubject
    ) -> None:
        edits = reusing(sized(WIDE, WIDE, "close-up", WIDE, WIDE), 3, "s03", 0, 4)

        assert same_size_runs(make_subject(edits)) == []

    def test_a_window_of_a_close_take_counts_as_a_close_up(self, make_subject: MakeSubject) -> None:
        plain = sized("close-up", WIDE, WIDE, WIDE)
        edits = reusing(reusing(plain, 1, "s01", 0, 4), 2, "s01", 0, 4)

        assert (close_up_runs(make_subject(plain)), paths(close_up_runs(make_subject(edits)))) == (
            [],
            at(0),
        )

    def test_a_window_of_a_take_with_no_size_ends_the_run(self, make_subject: MakeSubject) -> None:
        edits = reusing(sized(WIDE, WIDE, NO_SIZE, WIDE, WIDE), 3, "s03", 0, 4)

        assert same_size_runs(make_subject(edits)) == []


class TestCloseUpRuns:
    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param(("close-up", "close-up", "wide"), id="two in a row is allowed"),
            pytest.param(("close-up", "wide", "close-up", "wide"), id="close-ups apart"),
            pytest.param(
                ("close-up", "medium close-up", "close-up"), id="a medium close-up is no close-up"
            ),
            pytest.param(("wide", "wide", "wide", "wide"), id="no close-up at all"),
            pytest.param(("extreme close-up", "close-up", "wide"), id="a pair of both kinds"),
            pytest.param(("close-up",), id="a single shot"),
        ],
    )
    def test_a_plan_that_leaves_the_close_up_in_time_holds(
        self, make_subject: MakeSubject, sizes: tuple[str, ...]
    ) -> None:
        assert close_up_runs(make_subject(sized(*sizes))) == []

    @pytest.mark.parametrize(
        ("sizes", "found"),
        [
            pytest.param(("close-up",) * 3, at(2), id="the third close-up is the one flagged"),
            pytest.param(("wide", *("close-up",) * 3, "wide"), at(3), id="inside a plan"),
            pytest.param(
                ("close-up", "extreme close-up", "close-up"), at(2), id="both kinds count together"
            ),
            pytest.param(("extreme close-up",) * 3, at(2), id="extreme close-ups alone"),
            pytest.param(("close-up",) * 5, at(2), id="one issue for a run"),
            pytest.param(
                (*("close-up",) * 3, "wide", *("close-up",) * 3), at(2, 6), id="two separate runs"
            ),
            pytest.param(
                ("Close-Up", " CLOSE-UP", "extreme  close-up "), at(2), id="case and spaces ignored"
            ),
        ],
    )
    def test_a_run_of_close_ups_longer_than_the_family_allows_is_flagged_at_the_shot_that_breaks_it(
        self, make_subject: MakeSubject, sizes: tuple[str, ...], found: list[str]
    ) -> None:
        assert paths(close_up_runs(make_subject(sized(*sizes)))) == found

    @pytest.mark.parametrize(
        "sizes",
        [
            pytest.param(("close-up", "close-up", NO_SIZE, "close-up"), id="a shot without size"),
            pytest.param(("close-up", "close-up", "", "close-up"), id="a blank size"),
            pytest.param(("close-up", "close-up", "medium close-up", "close-up"), id="a neighbour"),
        ],
    )
    def test_a_shot_that_is_not_a_close_up_ends_the_run_before_it(
        self, make_subject: MakeSubject, sizes: tuple[str | None, ...]
    ) -> None:
        assert close_up_runs(make_subject(sized(*sizes))) == []

    def test_the_shots_are_taken_in_the_order_they_play(self, make_subject: MakeSubject) -> None:
        orders = {f"shots[{place}].order": order for place, order in enumerate((1, 4, 2, 3))}
        edits = sized("close-up", "wide", "close-up", "close-up") | orders

        assert paths(close_up_runs(make_subject(edits))) == at(3)

    @pytest.mark.parametrize(
        ("limit", "sizes", "found"),
        [
            (1, ("close-up", "close-up"), at(1)),
            (3, ("close-up",) * 3, []),
            (3, ("close-up",) * 4, at(3)),
        ],
    )
    def test_the_limit_is_the_one_of_the_family(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        limit: int,
        sizes: tuple[str, ...],
        found: list[str],
    ) -> None:
        catalog = with_params(shipped_catalog, "social", close_up_run=limit)

        assert paths(close_up_runs(make_subject(sized(*sizes), catalog=catalog))) == found

    def test_the_close_sizes_are_those_of_the_camera_vocabulary(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_close_sizes(shipped_catalog, "medium close-up", "close-up")
        edits = sized("medium close-up", "close-up", "medium close-up")

        assert paths(close_up_runs(make_subject(edits, catalog=catalog))) == at(2)

    def test_a_close_size_written_in_capitals_in_the_data_still_matches(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_close_sizes(shipped_catalog, "Close-Up")
        edits = sized(*("close-up",) * 3)

        assert paths(close_up_runs(make_subject(edits, catalog=catalog))) == at(2)

    def test_the_issue_says_how_long_the_run_is_what_counts_and_what_is_allowed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = sized("close-up", "extreme close-up", "close-up")

        issue = one(close_up_runs(make_subject(edits)))

        assert (issue.message, issue.quote) == (
            "3 close-ups in a row ('close-up', 'extreme close-up'); the social family allows 2.",
            "shots[].camera.size is a close size ('close-up', 'extreme close-up') "
            "from 's01' to 's03' in play order; at most 2 in a row",
        )

    def test_the_message_lists_the_sizes_of_the_run_in_the_order_they_play(
        self, make_subject: MakeSubject
    ) -> None:
        edits = sized("extreme close-up", "close-up", "extreme close-up")

        issue = one(close_up_runs(make_subject(edits)))

        assert issue.message == (
            "3 close-ups in a row ('extreme close-up', 'close-up'); the social family allows 2."
        )

    def test_a_run_of_one_size_names_only_that_size(self, make_subject: MakeSubject) -> None:
        issue = one(close_up_runs(make_subject(sized(*("close-up",) * 3))))

        assert issue.message == "3 close-ups in a row ('close-up'); the social family allows 2."

    def test_the_close_sizes_of_the_vocabulary_are_listed_in_alphabetical_order(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_close_sizes(shipped_catalog, "tight", "extreme close-up", "insert", "macro")
        edits = sized(*("macro",) * 3)

        issue = one(close_up_runs(make_subject(edits, catalog=catalog)))

        assert "('extreme close-up', 'insert', 'macro', 'tight')" in issue.quote

    def test_the_fix_is_a_creative_one_naming_the_shot_to_change(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(close_up_runs(make_subject(sized(*("close-up",) * 3))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give 's03' a size that is not a close one, so the run stops at 2.",
        )

    def test_the_base_plan_of_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert close_up_runs(make_subject()) == []

    @pytest.mark.parametrize("edits", [{"shots": []}, sized(NO_SIZE, NO_SIZE, NO_SIZE)])
    def test_a_plan_where_no_shot_names_a_size_cannot_be_checked(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the plan names a camera size"):
            close_up_runs(make_subject(edits))

    def test_a_footage_plan_without_cameras_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="camera size"):
            close_up_runs(make_subject(base="kitchen"))


class TestRunsOver:
    @pytest.mark.parametrize("limit", [0, -1, 2.5, True, "3", None])
    def test_a_limit_that_is_not_a_whole_number_of_one_or_more_is_refused(
        self, make_subject: MakeSubject, limit: object
    ) -> None:
        played = in_play_order(make_subject().package)

        with pytest.raises(ValueError, match="the limit of a run must be a whole number"):
            runs_over(played, size_of, limit)  # type: ignore[arg-type]

    def test_no_shots_make_no_run(self) -> None:
        assert runs_over([], size_of, 1) == []

    def test_a_run_holds_the_shots_that_make_it_with_their_places(
        self, make_subject: MakeSubject
    ) -> None:
        played = in_play_order(make_subject(sized(*(WIDE,) * 4)).package)

        [run] = runs_over(played, size_of, 2)

        assert [(member.position, member.shot.id) for member in run.members] == [
            (0, "s01"),
            (1, "s02"),
            (2, "s03"),
            (3, "s04"),
        ]


def lengths(*seconds: float) -> Json:
    """A plan of shots that differ only in their planned length, fractions allowed."""
    return {
        "shots": [
            {**shot_doc(position, ShotSpec()), "planned_s": length}
            for position, length in enumerate(seconds)
        ]
    }


def planned_at(*positions: int) -> list[str]:
    return [f"shots[{position}].planned_s" for position in positions]


class TestSameLengthRuns:
    """At 24 fps, the frame of both shipped generators, one frame is 1/24 s, about 0.042 s."""

    @pytest.mark.parametrize(
        ("seconds", "found"),
        [
            pytest.param((2.0, 2.0, 2.04), planned_at(2), id="three within a frame"),
            pytest.param((2.0, 2.0, 2.1), [], id="the third a frame and more apart"),
            pytest.param((4, 4, 5, 5), [], id="two pairs"),
            pytest.param((4, 4, 4, 4, 4), planned_at(2), id="a run of five is one finding"),
            pytest.param(
                (2.0, 2.04, 2.08, 2.08), planned_at(3), id="three within a frame after the first"
            ),
            pytest.param(
                (2.0, 2.02, 2.04, 2.06, 2.08, 2.1),
                planned_at(2, 5),
                id="a drift starts a new run after the first",
            ),
        ],
    )
    def test_three_lengths_in_a_row_within_one_frame_are_flagged_at_the_third(
        self, make_subject: MakeSubject, seconds: tuple[float, ...], found: list[str]
    ) -> None:
        assert paths(same_length_run(make_subject(lengths(*seconds)))) == found

    def test_a_main_line_of_two_shots_has_no_run_to_check(self, make_subject: MakeSubject) -> None:
        with pytest.raises(
            Unavailable, match=r"^the main line holds 2 shots, too few for a run of 3$"
        ):
            same_length_run(make_subject(lengths(4, 4)))

    def test_the_frame_is_the_one_of_the_generator_of_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        plan_of_three = lengths(2.0, 2.0, 2.08)
        slow = with_generator(shipped_catalog, output_fps=12)

        assert (
            paths(same_length_run(make_subject(plan_of_three))),
            paths(same_length_run(make_subject(plan_of_three, catalog=slow))),
        ) == ([], planned_at(2))

    def test_an_insert_adds_no_length_to_the_run(self, make_subject: MakeSubject) -> None:
        edits = {
            **lengths(4, 4, 5, 4),
            "shots[2].insert_over": "s02",
            "shots[2].at_s": 1,
            "shots[2].planned_s": 1,
        }

        assert paths(same_length_run(make_subject(edits))) == planned_at(3)

    def test_the_issue_says_the_lengths_where_they_lie_and_what_is_allowed(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(same_length_run(make_subject(lengths(2.0, 2.0, 2.04))))

        assert (issue.message, issue.quote) == (
            "3 shots in a row last the same to one frame (2 s, 2 s, 2.04 s), so the cut ticks at "
            "one beat.",
            "shots[].planned_s is 2 s, 2 s, 2.04 s from 's01' to 's03' in play order; lengths "
            "within one frame (0.04167 s) count as one, and at most 2 in a row",
        )

    def test_the_fix_is_a_creative_one_naming_the_shot_to_change(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(same_length_run(make_subject(lengths(4, 4, 4))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give 's03' the length its beat needs, longer or shorter, so the run stops at 2.",
        )

    def test_the_example_of_four_shots_of_4_s_is_one_run(self, make_subject: MakeSubject) -> None:
        assert paths(same_length_run(make_subject())) == planned_at(2)


class TestLengthRuns:
    @pytest.mark.parametrize("frame", [0, -0.04, None, "0.04"])
    def test_a_frame_that_is_no_positive_number_is_refused(
        self, make_subject: MakeSubject, frame: object
    ) -> None:
        played = main_line(make_subject().package)

        with pytest.raises(ValueError, match="the frame of a length run must be a positive"):
            length_runs(played, frame, 2)  # type: ignore[arg-type]

    def test_no_shots_make_no_run(self) -> None:
        assert length_runs([], 1 / 24, 2) == []

    def test_a_run_holds_every_shot_that_makes_it(self, make_subject: MakeSubject) -> None:
        played = main_line(make_subject(lengths(4, 4, 4, 4, 6)).package)

        [run] = length_runs(played, 1 / 24, 2)

        assert [member.shot.id for member in run.members] == ["s01", "s02", "s03", "s04"]


class TestThroughTheCommand:
    def test_a_long_run_is_a_warning_that_stands(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(sized(*(WIDE,) * 4))

        finding = finding_of(report, "SHT-008")
        assert (finding["severity"], finding["tier"], finding["path"], "waiver" in finding) == (
            "warning",
            "craft_default",
            "shots[3].camera.size",
            False,
        )

    def test_a_run_of_close_ups_is_a_warning_too(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(sized(*("close-up",) * 3))

        finding = finding_of(report, "SHT-009")
        assert (finding["severity"], finding["path"]) == ("warning", "shots[2].camera.size")

    def test_the_example_with_a_varied_plan_has_neither_finding(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package()

        assert rules_found(report).isdisjoint({"SHT-008", "SHT-009"})

    def test_both_checks_run_on_the_example_with_cameras(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package()

        assert {"plan.same_size_runs", "plan.close_up_runs"} <= checks_run(report)

    def test_both_checks_are_skipped_with_the_reason_on_a_plan_without_cameras(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(base="kitchen")

        skipped = skipped_because(report)
        assert (skipped["plan.same_size_runs"], skipped["plan.close_up_runs"]) == (
            "no shot of the plan names a camera size",
            "no shot of the plan names a camera size",
        )
