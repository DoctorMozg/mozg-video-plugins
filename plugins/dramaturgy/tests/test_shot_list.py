"""The shots of a package with their place in the list: in list order, by origin, in play order."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from budget_docs import shots_made
from dramakit.package import Package
from dramakit.package_terms import Origin
from dramakit.shot_list import ListedShot, generated_shots, in_play_order, listed_shots
from dramakit.subject import Unavailable
from take_docs import reuse_of, windowed

MakePackage = Callable[..., Package]

OWNER = windowed(0, 4, take_s=10)


def orders(*values: int) -> dict[str, object]:
    return {f"shots[{position}].order": value for position, value in enumerate(values)}


class TestListedShots:
    def test_every_shot_is_listed_with_its_position_when_no_origin_is_asked_for(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(base="kitchen")

        assert [listed.position for listed in listed_shots(package)] == [0, 1, 2, 3]

    def test_the_shots_of_the_origins_asked_for_keep_their_place_in_the_whole_list(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(base="kitchen")

        stills_and_titles = listed_shots(package, Origin.STILL, Origin.TITLE)

        assert [(listed.position, listed.shot.id) for listed in stills_and_titles] == [
            (2, "f03"),
            (3, "f04"),
        ]

    def test_no_shot_is_listed_for_an_origin_the_package_does_not_use(
        self, make_package: MakePackage
    ) -> None:
        assert listed_shots(make_package(base="kitchen"), Origin.GENERATED) == []

    def test_the_list_can_be_walked_more_than_once(self, make_package: MakePackage) -> None:
        shots = listed_shots(make_package())

        assert [*shots] == [*shots]
        assert len(shots) == 4

    def test_the_order_field_does_not_move_a_shot_in_the_list(
        self, make_package: MakePackage
    ) -> None:
        listed = listed_shots(make_package(orders(4, 3, 2, 1)))

        assert [(each.position, each.shot.id) for each in listed] == [
            (0, "s01"),
            (1, "s02"),
            (2, "s03"),
            (3, "s04"),
        ]

    @pytest.mark.parametrize("origin", ["generated", None, 3])
    def test_something_that_is_no_origin_is_refused(
        self, make_package: MakePackage, origin: object
    ) -> None:
        with pytest.raises(ValueError, match="an origin to list shots by must be an Origin"):
            listed_shots(make_package(), origin)  # type: ignore[arg-type]


class TestShotsThatShowAWindow:
    def test_a_reuse_is_listed_with_the_shot_that_makes_its_take(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(OWNER, {}, reuse_of("s01", 4, 8))})

        _, _, reuse = listed_shots(package)

        assert (reuse.source, reuse.picture.shot.id, reuse.picture.path) == (
            ListedShot(0, package.shots[0]),
            "s01",
            "shots[0]",
        )

    def test_the_shot_that_makes_the_take_is_its_own_picture(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(OWNER, reuse_of("s01", 4, 8))})

        owner, _ = listed_shots(package)

        assert owner.picture is owner

    def test_the_picture_is_found_when_the_owner_is_listed_after_the_reuse(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(reuse_of("s02", 0, 4), OWNER)})

        reuse, _ = in_play_order(package)

        assert reuse.picture.path == "shots[1]"

    @pytest.mark.parametrize(
        "changes",
        [
            pytest.param([OWNER, reuse_of("s77", 0, 4)], id="a shot the package lacks"),
            pytest.param([reuse_of("s01", 0, 4)], id="the shot itself"),
            pytest.param(
                [OWNER, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4)], id="a reuse of a reuse"
            ),
        ],
    )
    def test_a_take_that_cannot_be_told_leaves_the_shot_its_own_picture(
        self, make_package: MakePackage, changes: list[dict[str, object]]
    ) -> None:
        package = make_package({"shots": shots_made(*changes)})

        *_, last = listed_shots(package)

        assert last.picture is last

    def test_a_reuse_is_a_picture_but_makes_no_request(self, make_package: MakePackage) -> None:
        package = make_package({"shots": shots_made(OWNER, reuse_of("s01", 4, 8))})

        assert [(each.shot.id, each.shot.makes_request) for each in listed_shots(package)] == [
            ("s01", True),
            ("s02", False),
        ]


class TestGeneratedShots:
    def test_a_reuse_is_not_a_shot_the_generator_is_asked_for(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(OWNER, reuse_of("s01", 4, 8), {})})

        assert [listed.shot.id for listed in generated_shots(package)] == ["s01", "s03"]

    def test_a_package_of_nothing_but_reuses_has_no_request_to_judge(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots": shots_made(reuse_of("s77", 0, 4))})

        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            generated_shots(package)

    def test_the_generated_shots_keep_their_place_in_the_whole_list(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[1].origin": "footage"})

        assert [listed.position for listed in generated_shots(package)] == [0, 2, 3]

    def test_an_animated_shot_is_drawn_by_animkit_and_asks_fal_for_nothing(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {"shots[1].engine": "animated", "shots[1].animation": {"technique": "cutout"}}
        )
        shot = package.shots[1]

        assert (shot.on_fal, shot.makes_request) == (False, False)
        assert [listed.position for listed in generated_shots(package)] == [0, 2, 3]

    def test_a_package_of_animated_shots_has_no_request_to_judge(
        self, make_package: MakePackage
    ) -> None:
        animated = {"engine": "animated", "animation": {"technique": "drawn"}}
        package = make_package({f"shots[{n}]": lambda shot: {**shot, **animated} for n in range(4)})

        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            generated_shots(package)

    def test_a_package_that_generates_nothing_is_skipped_by_the_checks_of_generated_shots(
        self, make_package: MakePackage
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            generated_shots(make_package(base="kitchen"))


class TestInPlayOrder:
    def test_shots_listed_in_order_play_in_that_order_with_their_place_in_the_list(
        self, make_package: MakePackage
    ) -> None:
        played = in_play_order(make_package())

        assert [(each.position, each.shot.id) for each in played] == [
            (0, "s01"),
            (1, "s02"),
            (2, "s03"),
            (3, "s04"),
        ]

    def test_the_order_of_the_shots_decides_not_the_list(self, make_package: MakePackage) -> None:
        played = in_play_order(make_package(orders(4, 3, 2, 1)))

        assert [(each.position, each.shot.id) for each in played] == [
            (3, "s04"),
            (2, "s03"),
            (1, "s02"),
            (0, "s01"),
        ]

    def test_the_order_field_decides_and_the_position_in_the_list_is_kept(
        self, make_package: MakePackage
    ) -> None:
        played = in_play_order(make_package({"shots[0].order": 4, "shots[3].order": 1}))

        assert [(each.position, each.shot.id) for each in played] == [
            (3, "s04"),
            (1, "s02"),
            (2, "s03"),
            (0, "s01"),
        ]

    @pytest.mark.parametrize(
        ("values", "positions"),
        [
            pytest.param((2, 1, 1, 3), [1, 2, 0, 3], id="a tie inside the list"),
            pytest.param((1, 1, 1, 1), [0, 1, 2, 3], id="one order for every shot"),
        ],
    )
    def test_shots_of_one_order_keep_the_places_of_the_list(
        self, make_package: MakePackage, values: tuple[int, ...], positions: list[int]
    ) -> None:
        played = in_play_order(make_package(orders(*values)))

        assert [each.position for each in played] == positions

    def test_a_package_without_shots_has_none_to_play(self, make_package: MakePackage) -> None:
        assert in_play_order(make_package({"shots": []})) == []


class TestListedShot:
    def test_the_path_names_the_position(self, make_package: MakePackage) -> None:
        assert ListedShot(2, make_package().shots[2]).path == "shots[2]"

    def test_it_holds_the_position_and_the_shot(self, make_package: MakePackage) -> None:
        listed = ListedShot(2, make_package().shots[2])

        assert (listed.position, listed.shot.id, listed.source) == (2, "s03", None)

    def test_a_shot_that_shows_no_other_take_is_its_own_picture(
        self, make_package: MakePackage
    ) -> None:
        listed = ListedShot(2, make_package().shots[2])

        assert listed.picture is listed
