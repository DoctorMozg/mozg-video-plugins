"""What the ledger checks share: where the subjects of a staging stand in its list."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.ledger_common import places_of
from dramakit.package import Package, StagedSubject, Staging
from dramakit.package_terms import Facing, Screen
from ledger_docs import at, staging

MakePackage = Callable[..., Package]


def staging_of(package: Package, position: int) -> Staging:
    found = package.shots[position].staging
    assert found is not None
    return found


class TestPlacesOf:
    def test_each_subject_comes_with_its_place_in_the_list(self, make_package: MakePackage) -> None:
        listed = staging("a", at("boat", "right", "left"), at("fisherman", "left", "right"))

        placed = places_of(staging_of(make_package({"shots[2].staging": listed}), 2))

        assert placed == {
            "boat": (0, StagedSubject(id="boat", screen=Screen.RIGHT, facing=Facing.LEFT)),
            "fisherman": (
                1,
                StagedSubject(id="fisherman", screen=Screen.LEFT, facing=Facing.RIGHT),
            ),
        }

    def test_a_subject_listed_twice_counts_where_it_is_first_listed(
        self, make_package: MakePackage
    ) -> None:
        listed = staging(
            "a",
            at("boat", "right", "left"),
            at("crowd", "center", "camera"),
            at("boat", "left", "away"),
        )

        placed = places_of(staging_of(make_package({"shots[2].staging": listed}), 2))

        assert (placed["boat"][0], placed["boat"][1].screen, len(placed)) == (0, Screen.RIGHT, 2)

    def test_nobody_in_the_frame_has_no_places(self, make_package: MakePackage) -> None:
        placed = places_of(staging_of(make_package({"shots[2].staging": staging("a")}), 2))

        assert placed == {}
