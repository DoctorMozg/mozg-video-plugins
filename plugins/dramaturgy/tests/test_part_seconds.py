"""A planned length may be any number of seconds: the sums, the timeline and the exports keep it."""

from __future__ import annotations

import pytest
from budget_docs import runner
from dramakit.audio_timing import Timeline
from dramakit.check_package import EVALUATORS as PACKAGE_CHECKS
from dramakit.package import TimeRange
from export_docs import manifest_of, plan_of, problem_lines, section
from fixtures_package import MakePackage, MakeSubject
from issue_docs import one

# The four shots of the harbour example, 4 s each, re-cut so that the sums are fractional.
RECUT = {
    "shots[0].planned_s": 2.42,
    "shots[1].planned_s": 5.58,
    "shots[2].planned_s": 2.5,
    "shots[3].planned_s": 5.5,
}


class TestReadingLengths:
    def test_a_part_second_is_read_as_written(self, make_package: MakePackage) -> None:
        package = make_package(RECUT)

        assert [shot.planned_s for shot in package.shots] == [2.42, 5.58, 2.5, 5.5]

    def test_a_whole_length_stays_whole_so_messages_and_documents_say_4_not_4_0(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[0].planned_s": 4.0})

        assert str(package.shots[0].planned_s) == "4"


class TestTheSumsOfPartSeconds:
    def test_shots_that_add_up_to_the_runtime_in_parts_pass(
        self, make_subject: MakeSubject
    ) -> None:
        assert PACKAGE_CHECKS["package.shot_total"](make_subject(RECUT)) == []

    def test_a_short_sum_is_told_without_float_noise(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**RECUT, "shots[3].planned_s": 0.1 + 0.2})

        issue = one(PACKAGE_CHECKS["package.shot_total"](subject))

        assert "add up to 10.8 s" in issue.message

    def test_a_scene_that_declares_the_sum_of_its_parts_agrees(
        self, make_subject: MakeSubject
    ) -> None:
        assert runner("budget.scene_sum", make_subject)(RECUT) == []

    def test_a_scene_that_misses_its_parts_names_the_sum_cleanly(
        self, make_subject: MakeSubject
    ) -> None:
        scene_sum = runner("budget.scene_sum", make_subject)

        issue = one(scene_sum({**RECUT, "shots[0].planned_s": 2.1, "shots[1].planned_s": 2.2}))

        assert "add up to 4.3 s" in issue.message
        assert issue.path == "scenes[0].duration_s"


class TestTheTimelineOfPartSeconds:
    def test_a_shot_starts_where_the_parts_before_it_end(self, make_subject: MakeSubject) -> None:
        timeline = Timeline(make_subject(RECUT).package)

        assert [placed.start_s for placed in timeline.placed] == pytest.approx([0, 2.42, 8, 10.5])

    def test_the_manifest_states_the_length_the_shot_is_planned_for(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(make_subject, RECUT)

        assert [shot["planned_s"] for shot in section(manifest, "shots")] == [2.42, 5.58, 2.5, 5.5]


# 1.1 + 2.2 is 3.3000000000000003, one rounding step past where a range written 3.3 starts.
BORDER = {"shots[0].planned_s": 1.1, "shots[1].planned_s": 2.2, "shots[2].planned_s": 4}


def shot_at(make_subject: MakeSubject, start_s: float, end_s: float) -> str | None:
    """The id of the shot a range with no shot of its own is placed on, in the border package."""
    timeline = Timeline(make_subject(BORDER).package)
    placed = timeline.place(None, TimeRange(start_s=start_s, end_s=end_s))
    return None if placed is None else placed.shot.id


class TestARangeOnTheBorderOfPartSeconds:
    def test_a_range_that_starts_where_a_shot_ends_belongs_to_the_next_shot(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_at(make_subject, 3.3, 4) == "s03"

    def test_a_range_a_little_before_the_border_still_belongs_to_the_shot_before(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_at(make_subject, 3.29, 3.5) == "s02"

    def test_the_first_and_the_last_shot_keep_their_ranges(self, make_subject: MakeSubject) -> None:
        assert [shot_at(make_subject, 0, 1), shot_at(make_subject, 10.5, 11)] == ["s01", "s04"]

    def test_a_range_that_starts_after_the_piece_is_placed_on_no_shot(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_at(make_subject, 11.3, 12) is None


class TestAGeneratorAsksForWholeSeconds:
    def test_a_generated_shot_of_part_seconds_with_no_window_is_refused_by_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"shots[0].planned_s": 4.5})

        assert problem_lines(plan) == [
            "shots[0].planned_s: 4.5 s is not whole seconds, and a generator is asked for whole "
            "seconds"
        ]
