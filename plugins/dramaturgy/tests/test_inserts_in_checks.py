"""A package with inserts goes through the checks of time and of neighbours on its main line:
an insert covers the picture of the shots under it, adds no time, and sits in no join or run.
"""

from __future__ import annotations

from collections.abc import Callable

from budget_docs import runner
from dramakit.audio_timing import Timeline
from dramakit.export_index import PackageIndex
from dramakit.ledger_joins import continuous_joins
from dramakit.ledger_table import build_ledger
from dramakit.package import TimeRange
from dramakit.package_shot_total import shot_total
from dramakit.plan_counts import shot_count_band, uniform_lengths
from dramakit.plan_runs import same_size_runs
from dramakit.plan_slideshow import slideshow_score
from dramakit.shot_list import main_line
from dramakit.subject import Subject
from fixtures_package import MakePackage
from insert_docs import covered, insert_of, with_inserts
from issue_docs import one, paths
from plan_docs import LENGTHS, MOVEMENTS, SIZES, ShotSpec, action_at, of_count, plan, sized

MakeSubject = Callable[..., Subject]

# The harbour example: four shots of 4 s, sc1 holding the first two and sc2 the last two.


class TestTheRuntime:
    def test_inserts_add_no_time_to_the_planned_lengths(self, make_subject: MakeSubject) -> None:
        edits = with_inserts(insert_of("s01", 1), insert_of("s02", 0, planned_s=3))

        assert shot_total(make_subject(edits)) == []

    def test_a_wrong_total_counts_only_the_shots_that_are_not_inserts(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            shot_total(make_subject({**with_inserts(insert_of("s01", 1)), "brief.runtime_s": 20}))
        )

        assert issue.message == (
            "The planned lengths of the 4 shots that are not inserts add up to 16 s, "
            "but the brief gives a runtime of 20 s."
        )
        assert "the planned_s of the shots[] that are not inserts add up to 16" in issue.quote

    def test_a_plan_without_inserts_is_worded_as_before(self, make_subject: MakeSubject) -> None:
        issue = one(shot_total(make_subject({"brief.runtime_s": 20})))

        assert issue.message.startswith("The planned lengths of the 4 shots add up to 16 s")


class TestTheScenes:
    def test_an_insert_is_not_counted_in_the_scene_it_names(
        self, make_subject: MakeSubject
    ) -> None:
        sums = runner("budget.scene_sum", make_subject)
        edits = with_inserts(insert_of("s01", 1, scene_id="sc2"))

        assert sums(edits) == []

    def test_an_insert_does_not_push_a_scene_over_the_scene_limit(
        self, make_subject: MakeSubject
    ) -> None:
        limit = runner("budget.scene_max", make_subject)
        edits = with_inserts(insert_of("s01", 1, planned_s=70))

        assert limit(edits) == []


class TestTheCounts:
    def test_inserts_do_not_push_the_shot_count_over_the_band(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_inserts(*(insert_of("s01", 0.5 * n) for n in range(10)))

        assert shot_count_band(make_subject(edits)) == []

    def test_a_count_outside_the_band_is_told_without_the_inserts(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(of_count(5), insert_of("s01", 1))

        issue = one(shot_count_band(make_subject(edits)))

        assert issue.message.startswith("The plan has 5 shots that are not inserts;")
        assert issue.quote.startswith("len(shots that are not inserts) is 5;")

    def test_an_insert_of_another_length_does_not_vary_the_lengths_of_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(of_count(4), insert_of("s01", 1, planned_s=2))

        assert paths(uniform_lengths(make_subject(edits))) == ["shots"]


class TestTheNeighbours:
    def test_an_insert_between_two_shots_of_one_size_does_not_break_their_run(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(
            sized("wide", "wide", "wide", "wide"), insert_of("s02", 1, camera={"size": "close-up"})
        )

        # The fourth shot of the run is the fifth entry of the list, since the insert is listed.
        assert paths(same_size_runs(make_subject(edits))) == ["shots[4].camera.size"]

    def test_the_run_of_an_insert_alone_is_not_a_run(self, make_subject: MakeSubject) -> None:
        inserts = [insert_of("s01", 0.5 * n, camera={"size": "close-up"}) for n in range(5)]
        edits = covered(sized("wide", "medium"), *inserts)

        assert same_size_runs(make_subject(edits)) == []

    def test_a_continuous_shot_continues_the_main_line_shot_before_it_not_an_insert(
        self, make_package: MakePackage
    ) -> None:
        # In the list the insert sits between s02 and s03, but on the screen s03 follows s02.
        edits = {"shots[2].continuity_from": None, **with_inserts(insert_of("s02", 1))}
        package = make_package(edits)

        joins = continuous_joins(main_line(package))
        ledger = build_ledger(package)

        assert [(j.earlier.shot.id, j.later.shot.id) for j in joins] == [("s02", "s03")]
        assert [row.continues for row in ledger.rows] == [None, None, "s02", None]

    def test_the_ledger_has_a_row_for_each_shot_of_the_main_line_only(
        self, make_package: MakePackage
    ) -> None:
        ledger = build_ledger(make_package(with_inserts(insert_of("s01", 1))))

        assert [row.played.shot.id for row in ledger.rows] == ["s01", "s02", "s03", "s04"]

    def test_inserts_that_vary_do_not_cure_a_plan_that_reads_as_a_slideshow(
        self, make_subject: MakeSubject
    ) -> None:
        alike = plan(*(ShotSpec() for _ in range(6)))
        inserts = [
            insert_of(
                "s01",
                0.5 * n,
                camera={"size": SIZES[n], "movement": MOVEMENTS[n]},
                planned_s=LENGTHS[n % len(LENGTHS)] + 10,
                action=action_at(n + 6),
            )
            for n in range(6)
        ]

        assert paths(slideshow_score(make_subject(covered(alike, *inserts)))) == ["shots"]


class TestTheSoundTimeline:
    def test_an_insert_is_placed_over_its_anchor(self, make_package: MakePackage) -> None:
        timeline = Timeline(make_package(with_inserts(insert_of("s02", 1.5))))

        placed = {each.shot.id: each.start_s for each in timeline.placed}

        assert placed == {"s01": 0, "s02": 4, "s03": 8, "s04": 12, "i1": 5.5}

    def test_a_range_names_the_main_line_shot_that_plays_even_under_an_insert(
        self, make_package: MakePackage
    ) -> None:
        timeline = Timeline(make_package(with_inserts(insert_of("s02", 0))))

        placed = timeline.place(None, TimeRange(start_s=4.5, end_s=5))

        assert placed is not None
        assert placed.shot.id == "s02"

    def test_an_insert_with_no_anchor_is_left_off_the_timeline(
        self, make_package: MakePackage
    ) -> None:
        timeline = Timeline(make_package(with_inserts(insert_of("s77", 1))))

        assert [each.shot.id for each in timeline.placed] == ["s01", "s02", "s03", "s04"]
        assert timeline.place("i1", None) is None


class TestTheExportIndex:
    def test_an_insert_starts_where_the_timeline_puts_it(self, make_package: MakePackage) -> None:
        package = make_package(with_inserts(insert_of("s02", 1.5)))
        index = PackageIndex(package)

        assert (index.start_of("i1"), index.runtime_s) == (5.5, 16)

    def test_an_insert_with_no_anchor_has_no_start(self, make_package: MakePackage) -> None:
        index = PackageIndex(make_package(with_inserts(insert_of("s77", 1))))

        assert index.start_of("i1") is None
