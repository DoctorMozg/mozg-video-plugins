"""CHR-012: the cast, its looks, the places and the props share one set of ids; assets, another."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_bible_ids import bible_ids
from issue_docs import one, paths, skipped
from look_docs import DRY, LOOKS, TOWN, looks_of, with_plate
from package_docs import Json, MakeSubject

NOTHING = "the package lists no character, location, prop or asset"


def again(section: str) -> dict[str, object]:
    """The edit that appends a copy of the first record of a list, which defines its id twice."""
    return {section: lambda old: [*old, old[0]]}


# Each edit makes a list define an id twice: edits, the path of the second definition.
REPEATED = [
    pytest.param(again("characters"), "characters[2].id", id="a character"),
    pytest.param(again("locations"), "locations[1].id", id="a location"),
    pytest.param(again("props"), "props[1].id", id="a prop"),
    pytest.param(again("assets"), "assets[2].id", id="an asset"),
    pytest.param(looks_of(DRY, DRY), "characters[0].looks[1].id", id="a look"),
]


class TestIdsThatAreOwnToTheirRecord:
    def test_the_harbour_example_gives_each_record_an_id_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        assert bible_ids(make_subject()) == []

    def test_the_kitchen_example_has_an_asset_and_no_cast_and_is_checked(
        self, make_subject: MakeSubject
    ) -> None:
        assert bible_ids(make_subject(base="kitchen")) == []

    def test_a_package_with_no_bible_record_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: bible_ids(make_subject(BARE))) == NOTHING

    def test_one_asset_is_enough_to_be_checked(self, make_subject: MakeSubject) -> None:
        subject = make_subject(BARE | {"assets": [{"id": "a", "kind": "photo", "source": "user"}]})

        assert bible_ids(subject) == []

    def test_an_asset_may_have_the_id_of_the_character_it_shows(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[1].id": "fisherman", "assets[1].subject_id": "fisherman"})

        assert bible_ids(subject) == []


class TestAnIdTakenTwice:
    @pytest.mark.parametrize(("edits", "path"), REPEATED)
    def test_the_second_definition_is_the_finding(
        self, make_subject: MakeSubject, edits: Json, path: str
    ) -> None:
        assert paths(bible_ids(make_subject(edits))) == [path]

    def test_it_says_where_the_id_was_first_defined(self, make_subject: MakeSubject) -> None:
        issue = one(bible_ids(make_subject({"assets[1].id": "harbour-plate"})))

        assert (issue.message, issue.quote) == (
            "The asset id 'harbour-plate' is already the id of assets[0].",
            "assets[1].id is 'harbour-plate', as assets[0].id is; "
            "an id names one record of its list",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(bible_ids(make_subject({"assets[1].id": "harbour-plate"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give one of the two assets another id, and point what names it at the right one.",
        )

    @pytest.mark.parametrize(
        ("edits", "path", "message"),
        [
            pytest.param(
                {"locations[0].id": "fisherman"},
                "locations[0].id",
                "The location id 'fisherman' is already the id of characters[0].",
                id="a place with the id of a character",
            ),
            pytest.param(
                {"props[0].id": "harbour"},
                "props[0].id",
                "The prop id 'harbour' is already the id of locations[0].",
                id="a prop with the id of a place",
            ),
            pytest.param(
                {"props[0].id": "narrator"},
                "props[0].id",
                "The prop id 'narrator' is already the id of characters[1].",
                id="a prop with the id of a character",
            ),
        ],
    )
    def test_cast_places_and_props_look_up_one_set_of_ids(
        self, make_subject: MakeSubject, edits: Json, path: str, message: str
    ) -> None:
        issue = one(bible_ids(make_subject(edits)))

        assert (issue.path, issue.message) == (path, message)

    def test_the_quote_of_a_shared_id_names_the_set(self, make_subject: MakeSubject) -> None:
        issue = one(bible_ids(make_subject({"props[0].id": "harbour"})))

        assert issue.quote == (
            "props[0].id is 'harbour', as locations[0].id is; "
            "an id names one record of the characters, locations, props and looks together"
        )

    def test_a_third_definition_is_reported_against_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"locations[0].id": "narrator", "props[0].id": "narrator"})

        assert [issue.message for issue in bible_ids(subject)] == [
            "The location id 'narrator' is already the id of characters[1].",
            "The prop id 'narrator' is already the id of characters[1].",
        ]

    def test_a_fault_among_the_assets_and_one_among_the_cast_are_both_reported(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[1].id": "harbour-plate", "props[0].id": "harbour"})

        assert paths(bible_ids(subject)) == ["props[0].id", "assets[1].id"]

    def test_other_case_is_another_id(self, make_subject: MakeSubject) -> None:
        assert bible_ids(make_subject({"props[0].id": "Harbour"})) == []


class TestLooks:
    def test_looks_with_ids_of_their_own_pass(self, make_subject: MakeSubject) -> None:
        assert bible_ids(make_subject(LOOKS)) == []

    @pytest.mark.parametrize(
        ("taken", "earlier"),
        [
            pytest.param("fisherman", "characters[0]", id="the character who wears it"),
            pytest.param("narrator", "characters[1]", id="another character"),
            pytest.param("harbour", "locations[0]", id="a location"),
            pytest.param("boat", "props[0]", id="a prop"),
        ],
    )
    def test_a_look_may_not_take_the_id_of_a_record_of_the_bible(
        self, make_subject: MakeSubject, taken: str, earlier: str
    ) -> None:
        subject = make_subject(looks_of({**DRY, "id": taken}))

        issue = one(bible_ids(subject))

        assert (issue.path, issue.message) == (
            "characters[0].looks[0].id",
            f"The look id '{taken}' is already the id of {earlier}.",
        )

    def test_a_look_of_another_character_may_not_repeat_the_id_of_a_look(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(looks_of(DRY) | looks_of(DRY, character=1))

        issue = one(bible_ids(subject))

        assert (issue.path, issue.message) == (
            "characters[1].looks[0].id",
            "The look id 'fisherman-dry' is already the id of characters[0].looks[0].",
        )

    def test_the_looks_come_last_so_a_place_and_a_prop_keep_the_id_against_a_look(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**LOOKS, "locations[0].id": "fisherman-town", "props[0].id": "fisherman-town"}
        )

        assert [issue.message for issue in bible_ids(subject)] == [
            "The prop id 'fisherman-town' is already the id of locations[0].",
            "The look id 'fisherman-town' is already the id of locations[0].",
        ]

    def test_a_plate_may_take_the_id_of_the_look_it_shows(self, make_subject: MakeSubject) -> None:
        assert bible_ids(make_subject({**LOOKS, **with_plate(id=TOWN["id"])})) == []

    def test_the_faults_among_the_looks_come_before_those_among_the_assets(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(looks_of(DRY, DRY) | {"assets[1].id": "harbour-plate"})

        assert paths(bible_ids(subject)) == ["characters[0].looks[1].id", "assets[1].id"]
