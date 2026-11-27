"""SHT-090: the colour a shot gives a surface of its place is the colour the place gives it."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_place_colours import lining_colours, place_colours, surface_colours
from fixtures_package import MakeSubject
from issue_docs import one, skipped

PLACE = "red satin-lined walls, a polished walnut table and a brass lamp"


class TestTheColoursOfASurface:
    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("red satin-lined walls", {"wall": {"red"}}),
            ("walls lined in candy-orange", {"wall": {"orange"}}),
            ("the walls are champagne-gold, the door blue", {"wall": {"gold"}, "door": {"blue"}}),
            ("a blue door. Red walls", {"door": {"blue"}, "wall": {"red"}}),
            ("a polished walnut table", {}),
            ("a red box on a green table", {"box": {"red"}, "table": {"green"}}),
        ],
    )
    def test_it_reads_the_colour_given_to_a_surface(
        self, text: str, found: dict[str, set[str]]
    ) -> None:
        assert surface_colours(text) == found

    def test_a_colour_does_not_cross_a_clause(self) -> None:
        assert "wall" not in surface_colours("the lamp is red, walls")


class TestTheLiningOfAThing:
    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("an orange-lined gift box", {"lining": {"orange"}}),
            ("the champagne-gold-lined gift box", {"lining": {"gold"}}),
            ("a white-and-gold-lined gift box", {"lining": {"gold", "white"}}),
            ("red satin-lined walls", {"lining": {"red"}}),
            ("the dancers lined up in white satin", {}),
            ("a gift box lined in orange", {}),
        ],
    )
    def test_the_colour_before_lined_is_the_colour_of_the_lining(
        self, text: str, found: dict[str, set[str]]
    ) -> None:
        assert lining_colours(text) == found


class TestAShotAgainstItsPlace:
    def test_a_box_lined_in_another_colour_than_the_walls_of_the_place_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        # A real film told "the orange-lined gift box" against a place of red satin-lined walls.
        edits = {
            "locations[0].spec": PLACE,
            "shots[1].start_state": "The fisherman stands in the middle of the orange-lined box.",
        }

        issue = one(place_colours(make_subject(edits)))

        assert issue.path == "shots[1].start_state"
        assert "red lining" in issue.quote
        assert "orange lining" in issue.quote

    def test_a_box_lined_in_the_colour_of_the_place_is_fine(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "locations[0].spec": PLACE,
            "shots[1].start_state": "The fisherman stands in the red-lined box.",
        }

        assert place_colours(make_subject(edits)) == []

    def test_a_shot_that_gives_a_surface_another_colour_is_flagged_naming_both(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "locations[0].spec": PLACE,
            "shots[1].action": "The fisherman walks along walls lined in candy-orange.",
        }

        issue = one(place_colours(make_subject(edits)))

        assert issue.path == "shots[1].action"
        assert "red" in issue.message
        assert "orange" in issue.message
        assert "s02" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE

    def test_a_shot_that_keeps_the_colour_is_fine(self, make_subject: MakeSubject) -> None:
        edits = {
            "locations[0].spec": PLACE,
            "shots[1].action": "The fisherman walks along the red walls.",
        }

        assert place_colours(make_subject(edits)) == []

    def test_a_surface_the_place_gives_no_colour_is_fine(self, make_subject: MakeSubject) -> None:
        edits = {
            "locations[0].spec": PLACE,
            "shots[1].action": "The fisherman opens an orange door.",
        }

        assert place_colours(make_subject(edits)) == []

    def test_the_close_detail_of_the_place_is_read_too(self, make_subject: MakeSubject) -> None:
        edits = {
            "locations[0].close_spec": "a blue door",
            "shots[1].start_state": "The green door stands shut.",
        }

        issue = one(place_colours(make_subject(edits)))

        assert issue.path == "shots[1].start_state"

    def test_a_package_with_no_colour_in_a_place_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert "colour" in skipped(lambda: place_colours(make_subject()))
