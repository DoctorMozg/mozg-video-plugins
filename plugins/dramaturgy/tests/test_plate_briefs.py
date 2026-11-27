"""The plates of a package: the assets to generate that have a brief to read."""

from __future__ import annotations

import pytest
from dramakit.plate_briefs import generated_plates
from package_docs import MakeSubject, boat_plate

HARBOUR_PLATE = "Wide view of the empty harbour at dawn, flat water"


class TestThePlatesOfAPackage:
    def test_the_harbour_example_has_two_plates_in_the_order_of_the_assets(
        self, make_subject: MakeSubject
    ) -> None:
        plates = generated_plates(make_subject().package)

        assert [(plate.position, plate.asset.id) for plate in plates] == [
            (0, "harbour-plate"),
            (1, "fisherman-ref"),
        ]

    def test_a_plate_hands_over_the_brief_of_its_asset(self, make_subject: MakeSubject) -> None:
        plate = generated_plates(make_subject().package)[0]

        assert plate.brief.startswith(HARBOUR_PLATE)

    def test_a_plate_added_to_the_list_comes_last_with_its_own_place(
        self, make_subject: MakeSubject
    ) -> None:
        plates = generated_plates(make_subject(boat_plate("A boat.")).package)

        assert [(plate.position, plate.brief) for plate in plates[2:]] == [(2, "A boat.")]


class TestAssetsThatAreNoPlate:
    @pytest.mark.parametrize("source", ["user", "library"])
    def test_an_asset_that_is_supplied_has_no_prompt(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        plates = generated_plates(make_subject({"assets[1].source": source}).package)

        assert [plate.asset.id for plate in plates] == ["harbour-plate"]

    @pytest.mark.parametrize("brief", [None, "", "   "])
    def test_an_asset_with_no_words_in_its_brief_is_left_out_and_the_places_stay(
        self, make_subject: MakeSubject, brief: str | None
    ) -> None:
        plates = generated_plates(make_subject({"assets[0].brief": brief}).package)

        assert [(plate.position, plate.asset.id) for plate in plates] == [(1, "fisherman-ref")]

    def test_a_package_with_no_asset_has_no_plate(self, make_subject: MakeSubject) -> None:
        assert generated_plates(make_subject(base="kitchen").package) == []
