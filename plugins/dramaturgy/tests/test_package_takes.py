"""The takes of a package: whose clip a shot shows, its length, window and place in a song."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from dramakit.package_takes import UnresolvedTake
from fixtures_package import MakePackage
from take_docs import reuse_of, shot_named, windowed

# A take of 10 s asked for by s01, shown in a 4 s window, and two windows of it further on.
CHORUS = {
    "shots": shots_made(
        windowed(0, 4, take_s=10),
        {},
        reuse_of("s01", 4, 8),
        reuse_of("s01", 8, 10),
    )
}


class TestWhoOwnsATake:
    def test_a_shot_that_names_no_other_owns_its_take(self, make_package: MakePackage) -> None:
        package = make_package(CHORUS)
        first = shot_named(package, "s01")

        assert package.takes.owner_of(first) is first

    def test_a_shot_that_reuses_a_take_is_owned_by_the_shot_that_asked_for_it(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        owner = package.takes.owner_of(shot_named(package, "s03"))

        assert owner.id == "s01"

    def test_a_name_that_is_no_shot_leaves_the_shot_its_own_owner_for_the_check_to_tell(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, reuse_of("s77", 0, 4))})
        lost = shot_named(package, "s02")

        assert package.takes.owner_of(lost) is lost

    @pytest.mark.parametrize(
        ("changes", "fault"),
        [
            pytest.param(
                [{}, reuse_of("s77", 0, 4)],
                "names s77 in take_from, which is no shot of the package",
                id="a shot that is not there",
            ),
            pytest.param(
                [{}, reuse_of("s02", 0, 4)],
                "names itself in take_from",
                id="the shot itself",
            ),
            pytest.param(
                [
                    {"origin": "footage", "clip_id": "c1", "in_s": 0, "out_s": 4},
                    reuse_of("s01", 0, 4),
                ],
                "takes its take from s01, a footage shot, which makes no request",
                id="footage",
            ),
            pytest.param(
                [{"origin": "title"}, reuse_of("s01", 0, 4)],
                "takes its take from s01, a title shot, which makes no request",
                id="a title",
            ),
            pytest.param(
                [{}, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4)],
                "takes its take from s02, which itself takes its take from s01; name s01 instead",
                id="a reuse of a reuse",
            ),
        ],
    )
    def test_a_shot_cannot_take_its_take_from_what_makes_none(
        self, make_package: MakePackage, changes: list[dict[str, object]], fault: str
    ) -> None:
        package = make_package({"shots": shots_made(*changes)})
        shot = package.in_play_order()[-1]

        assert package.takes.fault_of(shot) == fault
        with pytest.raises(UnresolvedTake, match=f"^shot {shot.id} {fault}$"):
            package.takes.of(shot)

    def test_a_shot_that_is_not_generated_shows_no_take(self, make_package: MakePackage) -> None:
        package = make_package({"shots[0].origin": "still"})

        assert package.takes.fault_of(package.shots[0]) == (
            "is a still shot, which shows no generated take"
        )

    def test_a_good_reuse_has_no_fault(self, make_package: MakePackage) -> None:
        package = make_package(CHORUS)

        assert [package.takes.fault_of(shot) for shot in package.shots] == [None] * 4


class TestTheLengthOfATake:
    def test_a_shot_that_asks_for_no_more_has_a_take_as_long_as_it_plays(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert package.takes.of(package.shots[0]).length_s == 4

    def test_a_shot_that_asks_for_more_has_a_take_of_the_seconds_it_asks_for(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        assert package.takes.of(shot_named(package, "s01")).length_s == 10

    def test_a_reuse_has_the_take_of_its_owner_not_the_seconds_it_plays(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        assert package.takes.of(shot_named(package, "s04")).length_s == 10

    def test_a_reuse_of_a_take_with_no_take_s_has_the_planned_seconds_of_its_owner(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made({}, reuse_of("s01", 1, 3))})

        assert package.takes.of(shot_named(package, "s02")).length_s == 4


class TestTheWindow:
    def test_a_shot_with_no_window_shows_its_take_from_the_start(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        take = package.takes.of(package.shots[1])

        assert (take.in_s, take.out_s) == (0, 4)

    def test_a_shot_shows_the_window_it_names(self, make_package: MakePackage) -> None:
        package = make_package(CHORUS)

        windows = [
            (take.in_s, take.out_s)
            for take in (
                package.takes.of(shot_named(package, id_)) for id_ in ("s01", "s03", "s04")
            )
        ]

        assert windows == [(0, 4), (4, 8), (8, 10)]

    def test_a_window_with_only_a_start_runs_for_the_planned_seconds(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[0].in_s": 1.5, "shots[0].planned_s": 2.5})

        take = package.takes.of(package.shots[0])

        assert (take.in_s, take.out_s) == (1.5, 4.0)


class TestWhereAShotStarts:
    def test_each_shot_starts_where_the_planned_seconds_before_it_end(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        starts = [package.takes.of(shot).start_s for shot in package.in_play_order()]

        assert starts == [0, 4, 8, 12]

    def test_part_seconds_add_up_without_being_rounded(self, make_package: MakePackage) -> None:
        package = make_package({"shots": shots_made({"planned_s": 2.42}, {"planned_s": 1.5}, {})})

        starts = [package.takes.start_of(shot) for shot in package.in_play_order()]

        assert starts == pytest.approx([0, 2.42, 3.92])

    def test_the_shots_play_in_their_order_not_their_place_in_the_list(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[0].order": 4, "shots[3].order": 1})

        assert package.takes.start_of(shot_named(package, "s01")) == 12
        assert package.takes.start_of(shot_named(package, "s04")) == 0

    def test_a_shot_that_is_not_in_the_package_has_no_start(
        self, make_package: MakePackage
    ) -> None:
        other = make_package({"shots": shots_made({"id": "zz"})}).shots[0]

        with pytest.raises(ValueError, match="shot 'zz' is not a shot of the package"):
            make_package().takes.start_of(other)


class TestWhereATakeSitsInTheSong:
    def test_a_take_not_made_against_the_song_has_no_anchor(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        assert [package.takes.of(shot).anchor_s for shot in package.shots] == [None] * 4

    def test_a_take_that_starts_the_piece_is_anchored_at_the_start_of_the_song(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[0].song_sync": True})

        assert package.takes.of(package.shots[0]).anchor_s == 0

    def test_the_anchor_is_where_the_shot_starts_less_the_part_of_the_take_it_skips(
        self, make_package: MakePackage
    ) -> None:
        changes = [{}, windowed(1.5, 4, take_s=6, song_sync=True)]
        package = make_package({"shots": shots_made(*changes)})

        assert package.takes.of(shot_named(package, "s02")).anchor_s == 4 - 1.5

    def test_a_window_cut_late_in_the_piece_makes_a_negative_anchor_for_the_check_to_refuse(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(windowed(2, 4, take_s=6, song_sync=True))})

        assert package.takes.of(package.shots[0]).anchor_s == -2

    def test_every_window_shares_the_anchor_of_the_owner(self, make_package: MakePackage) -> None:
        sung = {
            "shots": shots_made(
                windowed(0, 4, take_s=10, song_sync=True), {}, reuse_of("s01", 4, 8)
            )
        }
        package = make_package(sung)

        anchors = {
            take.shot.id: take.anchor_s for take in package.takes.windows_of(package.shots[0])
        }

        assert anchors == {"s01": 0, "s03": 0}

    def test_a_window_keeps_time_when_the_shot_starts_where_the_anchor_says(
        self, make_package: MakePackage
    ) -> None:
        sung = {
            "shots": shots_made(
                windowed(0, 4, take_s=10, song_sync=True), {}, reuse_of("s01", 8, 10)
            )
        }
        package = make_package(sung)

        take = package.takes.of(shot_named(package, "s03"))

        assert (take.start_s, take.aligned_s, take.anchor_s) == (8, 0, 0)


class TestTheWindowsOfATake:
    def test_they_come_in_the_order_they_play_the_owner_among_them(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(CHORUS)

        windows = package.takes.windows_of(shot_named(package, "s01"))

        assert [(take.shot.id, take.is_reuse) for take in windows] == [
            ("s01", False),
            ("s03", True),
            ("s04", True),
        ]

    def test_a_shot_with_no_reuse_has_one_window_its_own(self, make_package: MakePackage) -> None:
        package = make_package()

        assert [take.shot.id for take in package.takes.windows_of(package.shots[2])] == ["s03"]

    def test_a_reuse_that_cannot_be_resolved_is_not_a_window_of_anything(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {"shots": shots_made({}, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4))}
        )

        assert [take.shot.id for take in package.takes.windows_of(package.shots[0])] == [
            "s01",
            "s02",
        ]

    def test_the_takes_of_a_package_are_told_once_and_remembered(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert package.takes is package.takes
