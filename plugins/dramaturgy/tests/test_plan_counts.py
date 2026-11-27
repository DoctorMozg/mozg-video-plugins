"""The numbers of a shot plan: a shot count in the family band and lengths that vary."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.plan_counts import shot_count_band, uniform_lengths
from dramakit.subject import Subject, Unavailable
from issue_docs import one, skipped
from plan_docs import checks_run, finding_of, of_count, rules_found, timed

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# harbour-morning: a generated social piece of 16 s, whose band 1.07 to 3.73 admits 1 to 4 shots.
# kitchen-recap: a footage social piece of 15 s, whose band 4 to 7.5 admits 4 to 8 shots.
MIXED = {"brief.mode": "mixed"}
LONG = {"brief.runtime_s": 300}
FORTY_SECONDS = {"brief.runtime_s": 40}
THIRTY_ONE_SECONDS = {"brief.runtime_s": 31}


class TestShotCountBand:
    @pytest.mark.parametrize("count", [1, 2, 3, 4])
    def test_a_generated_plan_inside_the_band_holds(
        self, make_subject: MakeSubject, count: int
    ) -> None:
        assert shot_count_band(make_subject(of_count(count))) == []

    @pytest.mark.parametrize("count", [4, 5, 6, 7, 8])
    def test_a_footage_plan_inside_the_band_holds(
        self, make_subject: MakeSubject, count: int
    ) -> None:
        assert shot_count_band(make_subject(of_count(count), base="kitchen")) == []

    @pytest.mark.parametrize(
        ("base", "count"),
        [
            pytest.param("harbour", 0, id="no shot at all"),
            pytest.param("harbour", 5, id="one over a generated band"),
            pytest.param("harbour", 20, id="far over"),
            pytest.param("kitchen", 3, id="one under a footage band"),
            pytest.param("kitchen", 9, id="one over a footage band"),
        ],
    )
    def test_a_plan_outside_the_band_is_flagged_on_the_whole_list(
        self, make_subject: MakeSubject, base: str, count: int
    ) -> None:
        issues = shot_count_band(make_subject(of_count(count), base=base))

        assert [issue.path for issue in issues] == ["shots"]

    @pytest.mark.parametrize(
        ("edits", "count", "holds"),
        [
            pytest.param(MIXED, 8, True, id="a mixed piece may count like footage"),
            pytest.param(MIXED, 1, True, id="or like generated shots"),
            pytest.param(MIXED, 9, False, id="but not beyond the wider band"),
            pytest.param(LONG, 20, True, id="the band grows with the runtime"),
            pytest.param(LONG, 19, False, id="below the long band"),
            pytest.param(LONG, 75, True, id="top of the long band"),
            pytest.param(LONG, 76, False, id="above the long band"),
            pytest.param(FORTY_SECONDS, 2, True, id="a band of 2.67 to 9.67 lets 2 in"),
            pytest.param(FORTY_SECONDS, 1, False, id="but not 1"),
            pytest.param(FORTY_SECONDS, 10, True, id="lets 10 in"),
            pytest.param(FORTY_SECONDS, 11, False, id="but not 11"),
            pytest.param(THIRTY_ONE_SECONDS, 8, True, id="a band of 2.07 to 7.27 lets 8 in"),
            pytest.param(THIRTY_ONE_SECONDS, 9, False, id="but not 9"),
            pytest.param(THIRTY_ONE_SECONDS, 2, True, id="and 2 in"),
            pytest.param(THIRTY_ONE_SECONDS, 1, False, id="but not 1"),
        ],
    )
    def test_the_band_follows_the_mode_and_the_runtime_with_whole_shots_let_in_at_the_edges(
        self, make_subject: MakeSubject, edits: dict[str, object], count: int, holds: bool
    ) -> None:
        issues = shot_count_band(make_subject(of_count(count) | edits))

        assert (issues == []) is holds

    @pytest.mark.parametrize(("count", "holds"), [(0, False), (1, True)])
    def test_a_plan_is_never_empty_however_short_the_piece(
        self, make_subject: MakeSubject, count: int, holds: bool
    ) -> None:
        issues = shot_count_band(make_subject(of_count(count) | {"brief.runtime_s": 1}))

        assert (issues == []) is holds

    def test_too_many_shots_are_told_with_the_band_and_a_way_to_merge(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_count_band(make_subject(of_count(5))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "The plan has 5 shots; a generated piece of 16 s in the social family takes 1 to 4.",
            "len(shots) is 5; the band for a generated piece of 16 s in the social family "
            "is 1 to 4 shots",
            FixKind.CREATIVE,
            "Merge shots that show one action until the plan has 4 shots or fewer.",
        )

    def test_too_few_shots_are_told_with_the_band_and_a_way_to_split(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_count_band(make_subject(of_count(3), base="kitchen")))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "The plan has 3 shots; a footage piece of 15 s in the social family takes 4 to 8.",
            "len(shots) is 3; the band for a footage piece of 15 s in the social family "
            "is 4 to 8 shots",
            FixKind.CREATIVE,
            "Split a shot that holds more than one action until the plan has 4 shots or more.",
        )

    def test_a_single_shot_is_counted_in_the_singular(self, make_subject: MakeSubject) -> None:
        issue = one(shot_count_band(make_subject(of_count(1), base="kitchen")))

        assert issue.message.startswith("The plan has 1 shot; ")

    def test_the_runtime_is_shown_as_written_in_the_brief(self, make_subject: MakeSubject) -> None:
        issue = one(shot_count_band(make_subject(of_count(30) | {"brief.runtime_s": 16.5})))

        assert "piece of 16.5 s" in issue.message

    def test_the_family_is_named_and_its_band_is_used(self, make_subject: MakeSubject) -> None:
        edits = of_count(12) | {"brief.family": "ad", "brief.mode": "footage"}

        issue = one(shot_count_band(make_subject(edits)))

        assert "in the ad family takes 6 to 11." in issue.message

    @pytest.mark.parametrize("runtime", [0, -5])
    def test_a_runtime_that_is_not_positive_leaves_nothing_to_expect(
        self, make_subject: MakeSubject, runtime: int
    ) -> None:
        with pytest.raises(
            Unavailable, match=f"the brief gives the runtime {runtime} s, so no shot count is"
        ):
            shot_count_band(make_subject({"brief.runtime_s": runtime}))


class TestUniformLengths:
    @pytest.mark.parametrize(
        "lengths",
        [
            pytest.param((4, 4, 6, 4), id="one longer"),
            pytest.param((4, 4, 4, 5), id="the last differs"),
            pytest.param((5, 3, 2), id="all differ"),
            pytest.param((2, 3), id="a pair that differs"),
        ],
    )
    def test_a_plan_with_a_length_chosen_for_some_shot_holds(
        self, make_subject: MakeSubject, lengths: tuple[int, ...]
    ) -> None:
        assert uniform_lengths(make_subject(timed(*lengths))) == []

    @pytest.mark.parametrize(
        "lengths",
        [
            pytest.param((4, 4, 4, 4), id="four alike"),
            pytest.param((3, 3), id="a pair alike"),
            pytest.param((6, 6, 6), id="three alike"),
            pytest.param((5,) * 12, id="a long plan alike"),
        ],
    )
    def test_a_plan_with_every_shot_the_same_length_is_flagged_on_the_whole_list(
        self, make_subject: MakeSubject, lengths: tuple[int, ...]
    ) -> None:
        issues = uniform_lengths(make_subject(timed(*lengths)))

        assert [issue.path for issue in issues] == ["shots"]

    @pytest.mark.parametrize(
        ("lengths", "reason"),
        [
            pytest.param((), "the plan has 0 shots, and two lengths are needed", id="no shot"),
            pytest.param((8,), "the plan has 1 shot, and two lengths are needed", id="one shot"),
        ],
    )
    def test_a_plan_with_fewer_than_two_shots_has_no_lengths_to_compare_and_is_skipped(
        self, make_subject: MakeSubject, lengths: tuple[int, ...], reason: str
    ) -> None:
        edits = timed(*lengths) if lengths else {"shots": []}

        assert skipped(lambda: uniform_lengths(make_subject(edits))) == reason

    def test_the_example_with_four_shots_of_four_seconds_is_flagged_as_it_records(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(uniform_lengths(make_subject()))

        assert (issue.path, issue.message, issue.quote) == (
            "shots",
            "All 4 shots are planned at the same length.",
            "shots[].planned_s is 4, 4, 4, 4, so no length was chosen for its beat",
        )

    def test_the_fix_is_a_creative_one(self, make_subject: MakeSubject) -> None:
        issue = one(uniform_lengths(make_subject()))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give the shot with the most to show a longer window "
            "and the one with the least a shorter one.",
        )

    def test_the_footage_example_with_cut_lengths_holds(self, make_subject: MakeSubject) -> None:
        assert uniform_lengths(make_subject(base="kitchen")) == []


class TestThroughTheCommand:
    def test_the_recorded_waiver_of_the_example_still_covers_its_finding(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package()

        finding = finding_of(report, "SHT-011")
        assert (finding["path"], finding["waiver"]["on"]) == ("shots", "2026-10-24")

    def test_a_plan_with_too_many_shots_is_a_warning_that_stands(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(of_count(5))

        finding = finding_of(report, "SHT-010")
        assert (finding["severity"], finding["tier"], finding["path"], "waiver" in finding) == (
            "warning",
            "craft_default",
            "shots",
            False,
        )

    def test_both_checks_run_on_the_footage_example(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="kitchen")

        assert {"plan.shot_count_band", "plan.uniform_lengths"} <= checks_run(report)

    def test_neither_check_finds_anything_on_the_footage_example(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(base="kitchen")

        assert rules_found(report).isdisjoint({"SHT-010", "SHT-011"})
