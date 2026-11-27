"""The timeline of a package: the main line makes the runtime, an insert sits over its anchor."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from dramakit.package_takes import UnresolvedTake
from dramakit.package_timeline import UnplacedInsert
from fixtures_package import MakePackage
from insert_docs import insert_of
from take_docs import shot_named

# Two shots of 4 s on the main line, and a 2 s insert that starts 1 s into the first.
OVER_THE_FIRST = {"shots": shots_made({}, {}, insert_of("s01", 1, planned_s=2))}


class TestTheMainLine:
    def test_the_main_line_is_the_shots_that_are_not_inserts_in_order(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(OVER_THE_FIRST)

        assert [shot.id for shot in package.timeline.main_line] == ["s01", "s02"]

    def test_an_insert_adds_no_time_to_the_runtime(self, make_package: MakePackage) -> None:
        package = make_package(OVER_THE_FIRST)

        assert package.timeline.runtime_s == 8

    def test_a_package_without_inserts_runs_the_sum_of_its_shots(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert package.timeline.runtime_s == 16
        assert package.timeline.main_line == package.in_play_order()

    def test_the_main_line_of_a_scene_leaves_out_the_inserts_that_name_that_scene(
        self, make_package: MakePackage
    ) -> None:
        changes = {
            "shots": shots_made({}, {"scene_id": "sc2"}, insert_of("s01", 1, scene_id="sc2"))
        }
        package = make_package(changes)

        assert [shot.id for shot in package.timeline.main_line_of("sc2")] == ["s02"]
        assert package.timeline.main_line_of("nowhere") == ()

    def test_the_main_line_comes_by_the_order_number_whatever_the_list_says(
        self, make_package: MakePackage
    ) -> None:
        late = {"shots": lambda old: [{**old[0], "id": "w", "order": 2}, {**old[0], "id": "z"}]}
        package = make_package(late)

        assert [shot.id for shot in package.timeline.main_line] == ["z", "w"]


class TestWhereAnInsertPlays:
    def test_an_insert_starts_at_s_after_the_start_of_its_anchor(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s02", 1.5, planned_s=2))})
        insert = shot_named(package, "s03")

        assert package.timeline.start_of(insert) == 5.5
        assert package.timeline.end_of(insert) == 7.5

    def test_an_insert_at_zero_starts_with_its_anchor(self, make_package: MakePackage) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s02", 0, planned_s=2))})

        assert package.timeline.start_of(shot_named(package, "s03")) == 4

    def test_an_insert_may_run_past_the_end_of_its_anchor(self, make_package: MakePackage) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s01", 3, planned_s=3))})
        insert = shot_named(package, "s03")

        assert [shot.id for shot in package.timeline.under_insert(insert)] == ["s01", "s02"]

    def test_an_insert_that_ends_where_the_next_shot_starts_is_not_over_that_shot(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s01", 2, planned_s=2))})

        assert [s.id for s in package.timeline.under_insert(shot_named(package, "s03"))] == ["s01"]

    def test_an_insert_over_the_last_shot_may_end_with_the_piece(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s02", 2, planned_s=2))})
        insert = shot_named(package, "s03")

        assert package.timeline.end_of(insert) == package.timeline.runtime_s

    def test_inserts_that_overlap_each_have_their_own_place(
        self, make_package: MakePackage
    ) -> None:
        changes = shots_made(
            {}, {}, insert_of("s01", 1, planned_s=2), insert_of("s01", 2, planned_s=2)
        )
        package = make_package({"shots": changes})

        starts = [package.timeline.start_of(shot_named(package, name)) for name in ("s03", "s04")]
        assert starts == [1, 2]

    def test_an_insert_listed_before_its_anchor_still_starts_over_it(
        self, make_package: MakePackage
    ) -> None:
        early = {
            "shots": lambda old: [
                {**old[0], "id": "i", "order": 1, **insert_of("a", 1, planned_s=2)},
                {**old[0], "id": "a", "order": 2},
            ]
        }
        package = make_package(early)

        assert package.timeline.start_of(shot_named(package, "i")) == 1

    def test_a_shot_the_package_lacks_has_no_place(self, make_package: MakePackage) -> None:
        stranger = make_package({"shots": shots_made({}, {"id": "other"})}).shots[1]
        package = make_package()

        with pytest.raises(ValueError, match="shot 'other' is not a shot of the package"):
            package.timeline.start_of(stranger)


class TestTheShotsUnderASpan:
    def test_the_shots_under_a_span_are_those_that_play_at_some_moment_of_it(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert [shot.id for shot in package.timeline.under(3, 9)] == ["s01", "s02", "s03"]

    def test_a_span_that_only_touches_a_shot_at_its_edge_is_not_over_it(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert [shot.id for shot in package.timeline.under(4, 8)] == ["s02"]

    def test_inserts_are_never_under_a_span(self, make_package: MakePackage) -> None:
        package = make_package(OVER_THE_FIRST)

        assert [shot.id for shot in package.timeline.under(0, 8)] == ["s01", "s02"]


class TestPlayingPastTheEnd:
    def test_an_insert_that_ends_with_the_piece_runs_past_nothing(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s02", 2, planned_s=2))})

        assert package.timeline.overrun_s(shot_named(package, "s03")) == 0

    def test_an_insert_that_ends_after_the_piece_runs_past_it_by_the_difference(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, {}, insert_of("s02", 3, planned_s=2.5))})

        assert package.timeline.overrun_s(shot_named(package, "s03")) == 1.5

    def test_a_shot_of_the_main_line_never_does(self, make_package: MakePackage) -> None:
        package = make_package()

        assert [package.timeline.overrun_s(shot) for shot in package.shots] == [0, 0, 0, 0]

    def test_an_insert_with_no_anchor_has_no_end_to_compare(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, insert_of("missing", 0))})

        with pytest.raises(UnplacedInsert, match="is anchored to missing"):
            package.timeline.overrun_s(shot_named(package, "s02"))


class TestAnInsertThatCannotBePlaced:
    @pytest.mark.parametrize(
        ("changes", "fault"),
        [
            pytest.param(
                [{}, insert_of("s77", 1)],
                "is anchored to s77, which is no shot of the package",
                id="an anchor that is no shot",
            ),
            pytest.param(
                [{}, insert_of("s02", 1)],
                "is anchored to itself",
                id="the shot itself",
            ),
            pytest.param(
                [{}, insert_of("s03", 1), insert_of("s02", 1)],
                "is anchored to s02, which is itself an insert",
                id="an anchor that is an insert",
            ),
        ],
    )
    def test_an_insert_needs_an_anchor_that_is_a_shot_of_the_main_line(
        self, make_package: MakePackage, changes: list[dict[str, object]], fault: str
    ) -> None:
        package = make_package({"shots": shots_made(*changes)})
        insert = package.in_play_order()[-1]

        assert package.timeline.placement_fault(insert) == fault
        with pytest.raises(UnplacedInsert, match=f"^shot {insert.id} {fault}$"):
            package.timeline.start_of(insert)

    def test_a_shot_that_is_not_an_insert_has_no_placement_fault(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(OVER_THE_FIRST)

        assert [package.timeline.placement_fault(s) for s in package.shots[:2]] == [None, None]

    def test_an_unplaced_insert_does_not_move_the_main_line(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, insert_of("s77", 1), {})})

        assert package.timeline.runtime_s == 8
        assert package.timeline.start_of(shot_named(package, "s03")) == 4

    def test_an_unplaced_insert_shows_no_take(self, make_package: MakePackage) -> None:
        package = make_package({"shots": shots_made({}, insert_of("s77", 1))})
        insert = shot_named(package, "s02")

        assert (
            package.takes.fault_of(insert) == "is anchored to s77, which is no shot of the package"
        )
        with pytest.raises(UnresolvedTake, match=r"^shot s02 is anchored to s77"):
            package.takes.of(insert)

    def test_a_reuse_of_an_unplaced_insert_shows_no_take_either(
        self, make_package: MakePackage
    ) -> None:
        changes = shots_made({}, insert_of("s77", 1), {"take_from": "s02", "in_s": 0, "out_s": 4})
        package = make_package({"shots": changes})

        fault = package.takes.fault_of(shot_named(package, "s03"))

        assert (
            fault
            == "takes its take from s02, which is anchored to s77, which is no shot of the package"
        )


class TestTakesOnTheTimeline:
    def test_a_take_of_an_insert_starts_where_the_insert_does(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(OVER_THE_FIRST)

        assert package.takes.of(shot_named(package, "s03")).start_s == 1

    def test_the_start_of_a_main_line_shot_ignores_inserts_before_it(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, insert_of("s01", 1), {})})

        assert package.takes.start_of(shot_named(package, "s03")) == 4
