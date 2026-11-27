"""The places in a package file that a finding names: members of the document, lines of a script."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json, edited
from dramakit.package import Package
from dramakit.package_places import (
    ABSENT,
    Step,
    canonical_path,
    document_place,
    parse_path,
    path_of,
    positional_path,
    script_place,
)

MakePackage = Callable[..., Package]


class TestPlacesInTheFile:
    @pytest.mark.parametrize(
        ("path", "value"),
        [
            pytest.param("brief.runtime_s", 16, id="a member of a section"),
            pytest.param("script.beats[1].id", "b2", id="a member of a list item"),
            pytest.param("shots[0].camera.size", "wide", id="a member of a member"),
            pytest.param("shots[0].staging.subjects", [], id="an empty list"),
            pytest.param("shots[3].planned_s", 4, id="the last item"),
        ],
    )
    def test_the_value_at_a_place_is_what_the_file_holds(
        self, harbour: Json, path: str, value: object
    ) -> None:
        assert document_place(harbour, path) == value

    def test_a_section_is_the_value_the_file_holds_for_it(self, harbour: Json) -> None:
        assert document_place(harbour, "script.beats") is harbour["script"]["beats"]

    def test_a_member_the_file_holds_as_null_is_a_place(self, harbour: Json) -> None:
        document = {**harbour, "brief": {**harbour["brief"], "song": None}}

        assert document_place(document, "brief.song") is None

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param("shots[4]", id="an index one past the end"),
            pytest.param("shots[-1]", id="a negative index"),
            pytest.param("shots[s99]", id="an id no shot has"),
            pytest.param("shots[0", id="an unclosed index"),
            pytest.param("shots[0][0]", id="an index into an item that is no list"),
            pytest.param("brief.nonsense", id="a member the section does not have"),
            pytest.param("brief.runtime_s.units", id="a member below a number"),
            pytest.param("shots..planned_s", id="an empty step"),
            pytest.param("brief.song", id="a member the contract defines and the file leaves out"),
            pytest.param("tail.findings[2]", id="a recorded finding there is not"),
        ],
    )
    def test_a_place_the_file_lacks_is_absent(self, harbour: Json, path: str) -> None:
        assert document_place(harbour, path) is ABSENT

    def test_a_path_is_taken_for_text(self, harbour: Json) -> None:
        with pytest.raises(ValueError, match="the path to look up must be a non-empty text"):
            document_place(harbour, " ")


class TestLinePlaces:
    @pytest.mark.parametrize(
        ("path", "place"),
        [
            ("harbour-morning.fountain:12", ("harbour-morning.fountain", 12)),
            ("drafts/harbour.fountain:1", ("drafts/harbour.fountain", 1)),
            ("a:b.fountain:7", ("a:b.fountain", 7)),
        ],
    )
    def test_a_file_and_a_line_make_a_place(self, path: str, place: tuple[str, int]) -> None:
        assert script_place(path) == place

    @pytest.mark.parametrize(
        "path",
        ["shots[0]", "harbour.fountain:0", "harbour.fountain:", "harbour.fountain:-3", ":3", "x"],
    )
    def test_any_other_path_is_no_line_of_a_script(self, path: str) -> None:
        assert script_place(path) is None


class TestIdsInPlaces:
    @pytest.mark.parametrize(
        ("path", "value"),
        [
            pytest.param("shots[s02].planned_s", 4, id="a member of the item with the id"),
            pytest.param("script.beats[b2].id", "b2", id="a list inside a section"),
            pytest.param("shots[s01].camera.size", "wide", id="a member of a member"),
            pytest.param("shots[s02].staging.subjects[fisherman].screen", "left", id="nested ids"),
            pytest.param("shots[s02].staging.subjects[0].screen", "left", id="an id then a number"),
            pytest.param(
                "shots[1].staging.subjects[fisherman].id", "fisherman", id="a number then an id"
            ),
        ],
    )
    def test_the_item_with_the_id_is_the_place(
        self, harbour: Json, path: str, value: object
    ) -> None:
        assert document_place(harbour, path) == value

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param("shots[s99]", id="an id no item has"),
            pytest.param("shots[S01]", id="an id spelled in another case"),
            pytest.param("shots[sc1]", id="the id of an item of another list"),
            pytest.param("shots[s02][s02]", id="an id into an item that is no list"),
            pytest.param("brief.claims[s02]", id="an id into a list that holds texts"),
            pytest.param("shots[s02", id="an unclosed bracket"),
            pytest.param("shots[]", id="an empty bracket"),
            pytest.param("shots[s 02]", id="a bracket that is no id"),
            pytest.param("shots[-1]", id="a negative number"),
        ],
    )
    def test_an_id_that_names_no_item_is_no_place(self, harbour: Json, path: str) -> None:
        assert document_place(harbour, path) is ABSENT

    def test_an_id_may_hold_dots_and_colons(self) -> None:
        document = {"cues": [{"id": "bed.low"}, {"id": "hit:3", "intent": "a hit"}]}

        assert document_place(document, "cues[hit:3].intent") == "a hit"
        assert document_place(document, "cues[bed.low].id") == "bed.low"

    def test_the_first_item_with_the_id_is_the_place(self) -> None:
        document = {"cues": [{"id": "a", "intent": "first"}, {"id": "a", "intent": "second"}]}

        assert document_place(document, "cues[a].intent") == "first"

    def test_digits_alone_name_a_position_even_where_an_item_has_them_as_its_id(self) -> None:
        document = {"cues": [{"id": "7", "intent": "by id"}, {"id": "x", "intent": "at 1"}]}

        assert document_place(document, "cues[7]") is ABSENT
        assert document_place(document, "cues[1].intent") == "at 1"

    def test_an_item_with_no_id_is_found_by_its_position_only(self) -> None:
        document = {"cues": [{"intent": "a"}, {"id": "", "intent": "b"}]}

        assert document_place(document, "cues[1].intent") == "b"
        assert document_place(document, "cues[].intent") is ABSENT


class TestTheSteps:
    @pytest.mark.parametrize(
        ("path", "steps"),
        [
            ("brief", (Step("brief"),)),
            ("shots[2].action", (Step("shots", (2,)), Step("action"))),
            ("shots[s03].action", (Step("shots", ("s03",)), Step("action"))),
            ("cues[a.b:c].x", (Step("cues", ("a.b:c",)), Step("x"))),
            ("grid[1][b2]", (Step("grid", (1, "b2")),)),
            ("shots[007]", (Step("shots", (7,)),)),
            ("shots[1a]", (Step("shots", ("1a",)),)),
        ],
    )
    def test_a_path_is_read_as_member_names_and_brackets(
        self, path: str, steps: tuple[Step, ...]
    ) -> None:
        assert parse_path(path) == steps

    @pytest.mark.parametrize(
        "path",
        [
            "",
            "shots[",
            "shots[]",
            "shots[-1]",
            "shots[a b]",
            "shots[0]]",
            "shots..x",
            ".shots",
            "shots.",
        ],
    )
    def test_anything_else_is_no_path(self, path: str) -> None:
        assert parse_path(path) is None

    @pytest.mark.parametrize("path", ["shots[2].action", "script.beats[b1]", "cues[a.b:c].x[3]"])
    def test_the_steps_write_the_path_they_were_read_from(self, path: str) -> None:
        steps = parse_path(path)

        assert steps is not None
        assert path_of(steps) == path


class TestTheCanonicalPath:
    @pytest.fixture(params=["the document", "the package"])
    def root(
        self, request: pytest.FixtureRequest, harbour: Json, make_package: MakePackage
    ) -> object:
        """The harbour example as a decoded file and as a typed package: both give one answer."""
        return harbour if request.param == "the document" else make_package()

    @pytest.mark.parametrize(
        ("path", "canonical"),
        [
            pytest.param(
                "shots[1].planned_s", "shots[s02].planned_s", id="a position becomes an id"
            ),
            pytest.param("script.beats[0]", "script.beats[b1]", id="in a list inside a section"),
            pytest.param("narration[0].text", "narration[narration_s01].text", id="a long id"),
            pytest.param(
                "shots[1].staging.subjects[0].screen",
                "shots[s02].staging.subjects[fisherman].screen",
                id="at every level",
            ),
            pytest.param(
                "shots[s02].staging.subjects[0]",
                "shots[s02].staging.subjects[fisherman]",
                id="beside an id",
            ),
            pytest.param("shots[s02].planned_s", "shots[s02].planned_s", id="an id stays"),
            pytest.param(
                "shots[s99].planned_s", "shots[s99].planned_s", id="an id of no item stays"
            ),
            pytest.param("shots", "shots", id="a whole list"),
            pytest.param("brief.runtime_s", "brief.runtime_s", id="a path with no list"),
            pytest.param("shots[9].action", "shots[9].action", id="a position past the end"),
            pytest.param("brief.claims[0]", "brief.claims[0]", id="items with no id"),
            pytest.param(
                "harbour-morning.fountain:12", "harbour-morning.fountain:12", id="a script line"
            ),
            pytest.param("shots[0", "shots[0", id="a path that is no place"),
            pytest.param("nothing[1].x", "nothing[1].x", id="a section the package lacks"),
            pytest.param("shots[001]", "shots[s02]", id="a position with leading zeros"),
        ],
    )
    def test_each_position_over_a_list_of_items_with_ids_becomes_the_id(
        self, root: object, path: str, canonical: str
    ) -> None:
        assert canonical_path(path, root) == canonical

    def test_the_canonical_path_names_the_place_the_position_did(self, harbour: Json) -> None:
        path = "shots[2].staging.subjects[0].facing"

        assert document_place(harbour, canonical_path(path, harbour)) == document_place(
            harbour, path
        )

    def test_a_path_that_is_already_canonical_is_given_back_whole(self, harbour: Json) -> None:
        once = canonical_path("shots[3].action", harbour)

        assert canonical_path(once, harbour) == once

    def test_an_id_two_items_share_is_left_a_position(self, harbour: Json) -> None:
        document = edited(harbour, {"shots[1].id": "s01"})

        assert canonical_path("shots[0].action", document) == "shots[0].action"
        assert canonical_path("shots[1].action", document) == "shots[1].action"
        assert canonical_path("shots[2].action", document) == "shots[s03].action"

    @pytest.mark.parametrize(
        "identifier",
        [
            pytest.param("7", id="digits alone, which would read as a position"),
            pytest.param("a b", id="a space"),
            pytest.param("s]", id="a bracket"),
            pytest.param("-s2", id="a dash first"),
            pytest.param("", id="nothing"),
            pytest.param(None, id="no id"),
            pytest.param(7, id="a number"),
        ],
    )
    def test_an_id_the_brackets_cannot_hold_leaves_the_position(
        self, harbour: Json, identifier: object
    ) -> None:
        document = edited(harbour, {"shots[1].id": identifier})

        assert canonical_path("shots[1].action", document) == "shots[1].action"
        assert canonical_path("shots[2].action", document) == "shots[s03].action"

    def test_an_id_with_a_dot_or_a_colon_is_written_in_the_brackets(self) -> None:
        document = {"cues": [{"id": "bed.low"}, {"id": "hit:3"}]}

        assert canonical_path("cues[1].intent", document) == "cues[hit:3].intent"
        assert canonical_path("cues[0]", document) == "cues[bed.low]"


class TestThePositionalPath:
    @pytest.mark.parametrize(
        ("path", "positional"),
        [
            pytest.param(
                "shots[s02].planned_s", "shots[1].planned_s", id="an id becomes a position"
            ),
            pytest.param(
                "shots[s02].staging.subjects[fisherman].screen",
                "shots[1].staging.subjects[0].screen",
                id="at every level",
            ),
            pytest.param("shots[1].planned_s", "shots[1].planned_s", id="a position stays"),
            pytest.param(
                "shots[s99].planned_s", "shots[s99].planned_s", id="an id of no item stays"
            ),
            pytest.param(
                "harbour-morning.fountain:12", "harbour-morning.fountain:12", id="a script line"
            ),
        ],
    )
    def test_each_id_becomes_the_position_of_its_item(
        self, harbour: Json, path: str, positional: str
    ) -> None:
        assert positional_path(path, harbour) == positional

    def test_an_id_two_items_share_is_the_position_of_the_first(self, harbour: Json) -> None:
        document = edited(harbour, {"shots[2].id": "s02"})

        assert positional_path("shots[s02]", document) == "shots[1]"

    def test_it_undoes_the_canonical_path(self, harbour: Json) -> None:
        path = "shots[3].staging.subjects[0].facing"

        assert positional_path(canonical_path(path, harbour), harbour) == path
