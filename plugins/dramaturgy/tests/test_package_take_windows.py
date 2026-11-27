"""SHT-051: the window of a shot lies inside its take and is as long as the shot plays."""

from __future__ import annotations

from budget_docs import shots_made
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.check_package import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.package_take_windows import take_windows
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from take_docs import reuse_of, windowed

# A take of 10 s asked by s01, of which s01 plays the first 4 s.
OWNER = windowed(0, 4, take_s=10)
FRAME = 1 / 24


def judged(
    make_subject: MakeSubject,
    *shots: dict[str, object],
    catalog: Catalog | None = None,
    **edits: object,
) -> list[Issue]:
    return take_windows(make_subject({"shots": shots_made(*shots), **edits}, catalog=catalog))


class TestWindowsThatHold:
    def test_a_package_of_whole_takes_has_no_window_to_fault(
        self, make_subject: MakeSubject
    ) -> None:
        assert take_windows(make_subject()) == []

    def test_a_window_inside_its_take_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, OWNER) == []

    def test_a_window_that_ends_with_its_take_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, OWNER, reuse_of("s01", 6, 10)) == []

    def test_windows_of_one_take_may_overlap_and_leave_gaps(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, OWNER, reuse_of("s01", 1, 7), reuse_of("s01", 5, 6)) == []

    def test_a_shot_may_show_part_of_a_take_it_asked_for_with_no_window_written(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, {"take_s": 6}) == []

    def test_part_seconds_in_a_window_hold_when_they_add_up(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, windowed(0, 4, take_s=10), reuse_of("s01", 4.25, 6.5)) == []

    def test_a_length_one_frame_off_the_window_holds(self, make_subject: MakeSubject) -> None:
        late = reuse_of("s01", 4, 8) | {"planned_s": 4 + FRAME}

        assert judged(make_subject, OWNER, late) == []


class TestAWindowThatBreaksTheTake:
    def test_a_window_that_starts_before_the_take_is_told_at_its_in_point(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, OWNER, reuse_of("s01", -1, 3)))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "shots[1].in_s",
            "The window of shot s02 starts at -1 s, before the start of its take.",
            FixKind.CREATIVE,
        )

    def test_a_window_that_ends_where_it_starts_is_told_at_its_out_point(
        self, make_subject: MakeSubject
    ) -> None:
        window = reuse_of("s01", 4, 4) | {"planned_s": 1}

        issue = one(judged(make_subject, OWNER, window))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[1].out_s",
            "The window of shot s02 ends at 4 s, which is not after its start at 4 s.",
            "shots[1].out_s is 4, and shots[1].in_s is 4",
        )

    def test_a_window_that_ends_before_it_starts_is_told_the_same_way(
        self, make_subject: MakeSubject
    ) -> None:
        window = reuse_of("s01", 6, 2) | {"planned_s": 1}

        assert paths(judged(make_subject, OWNER, window)) == ["shots[1].out_s"]

    def test_a_window_past_the_take_of_its_owner_names_the_owner_and_where_the_length_is_set(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, OWNER, reuse_of("s01", 6, 11)))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "shots[1].out_s",
            "The window of shot s02 ends at 11 s, but the take of s01 is 10 s long.",
            "shots[1].out_s puts the end of the window at 11; shots[0].take_s gives the take 10 s",
            "End the window by 10 s, or ask a longer take with take_s on s01.",
        )

    def test_a_window_one_frame_past_the_take_is_told(self, make_subject: MakeSubject) -> None:
        window = reuse_of("s01", 6, 10 + FRAME) | {"planned_s": 4 + FRAME}

        assert paths(judged(make_subject, OWNER, window)) == ["shots[1].out_s"]

    def test_a_shot_that_plays_more_than_its_own_take_is_told_at_its_planned_length(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {"take_s": 4, "planned_s": 6}))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].planned_s",
            "The window of shot s01 ends at 6 s, but its take is 4 s long.",
            "shots[0].planned_s puts the end of the window at 6; shots[0].take_s gives the take "
            "4 s",
        )

    def test_a_window_of_a_take_with_no_take_s_is_held_to_the_planned_length_of_its_owner(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {}, reuse_of("s01", 3, 5)))

        assert issue.quote == (
            "shots[1].out_s puts the end of the window at 5; shots[0].planned_s gives the take 4 s"
        )


class TestAWindowThatIsNotTheLengthPlayed:
    def test_a_window_longer_than_the_shot_plays_is_told_at_the_planned_length(
        self, make_subject: MakeSubject
    ) -> None:
        window = reuse_of("s01", 4, 8) | {"planned_s": 3}

        issue = one(judged(make_subject, OWNER, window))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "shots[1].planned_s",
            "Shot s02 plays for 3 s, but its window from 4 s to 8 s runs 4 s.",
            "shots[1].planned_s is 3; out_s less in_s is 4, and the two may differ by one frame, "
            "0.0417 s",
            "Set planned_s to 4, or move the end of the window to 7 s.",
        )

    def test_a_window_a_hair_more_than_a_frame_off_the_length_is_told(
        self, make_subject: MakeSubject
    ) -> None:
        window = reuse_of("s01", 4, 8) | {"planned_s": 4 + 1.01 * FRAME}

        assert paths(judged(make_subject, OWNER, window)) == ["shots[1].planned_s"]

    def test_the_slack_is_a_frame_of_the_generator_of_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        late = reuse_of("s01", 4, 8) | {"planned_s": 4.05}
        slow = with_generator(shipped_catalog, output_fps=12)

        found = judged(make_subject, OWNER, late, catalog=slow)

        assert (paths(judged(make_subject, OWNER, late)), found) == (["shots[1].planned_s"], [])

    def test_a_brief_that_names_no_generator_is_held_to_a_frame_of_24_to_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        late = reuse_of("s01", 4, 8) | {"planned_s": 4.05}
        within = reuse_of("s01", 4, 8) | {"planned_s": 4.04}

        edits = {"brief.generator_profile": None}

        assert (
            paths(judged(make_subject, OWNER, late, **edits)),
            judged(make_subject, OWNER, within, **edits),
        ) == (["shots[1].planned_s"], [])

    def test_a_window_that_breaks_the_take_is_not_told_a_second_time_for_its_length(
        self, make_subject: MakeSubject
    ) -> None:
        window = reuse_of("s01", 6, 12) | {"planned_s": 1}

        assert paths(judged(make_subject, OWNER, window)) == ["shots[1].out_s"]


class TestWhatIsLeftToTheOtherRules:
    def test_a_reuse_that_cannot_be_resolved_is_left_to_the_reuse_rule(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, OWNER, reuse_of("s77", 0, 4)) == []

    def test_a_reuse_of_a_reuse_is_left_to_the_reuse_rule(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, OWNER, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4)) == []

    def test_a_package_with_no_generated_shot_has_no_take_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: take_windows(make_subject(base="kitchen")))

        assert reason == "no shot of the package is generated"

    def test_the_check_is_the_one_the_rule_names(self) -> None:
        assert EVALUATORS["package.take_windows"] is take_windows


class TestSeveralShots:
    def test_each_shot_that_breaks_its_window_is_told_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        faults = [OWNER, reuse_of("s01", 6, 11), {}, reuse_of("s01", -2, 2)]

        assert paths(judged(make_subject, *faults)) == ["shots[1].out_s", "shots[3].in_s"]
