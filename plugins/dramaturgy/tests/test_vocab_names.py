"""CHR-008: which character names the check flags, and how it says why."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.names import NameList, NameSet
from issue_docs import paths, skipped
from vocab_docs import MakeSubject, found

DEFAULT_NAMES = "vocab.default_names"
NO_CHARACTER = "the package declares no character"
ROW = "names:llm_defaults.en/story_prompts"
CURLY_APOSTROPHE = chr(0x2019)

MakeNameList = Callable[..., NameList]
CatalogOf = Callable[..., Catalog]


def named(name: str) -> dict[str, object]:
    """An edit that gives the first character of the example the name."""
    return {"characters[0].name": name}


@pytest.fixture
def catalog_of(
    make_catalog: Callable[..., Catalog], make_name_set: Callable[..., NameSet]
) -> CatalogOf:
    """The shipped data with a name set made of the lists given."""

    def make(*lists: NameList) -> Catalog:
        return make_catalog(names=make_name_set(lists=lists))

    return make


@pytest.fixture
def listed(catalog_of: CatalogOf, make_name_list: MakeNameList) -> Catalog:
    """One list: given Elias and Mara, family Voss, and the full name Elara Voss."""
    return catalog_of(make_name_list())


@pytest.fixture
def only_full(catalog_of: CatalogOf, make_name_list: MakeNameList) -> Catalog:
    """One list that holds nothing but the full name Elara Quinn."""
    return catalog_of(make_name_list(given=(), family=(), full=("Elara Quinn",)))


class TestTheExamples:
    def test_the_harbour_example_is_named_with_none_of_the_shipped_default_names(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject()) == []

    def test_the_kitchen_example_declares_no_character_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: found(DEFAULT_NAMES, subject)) == NO_CHARACTER


class TestGivenNames:
    @pytest.mark.parametrize(
        "name", ["Mara", "mara", "MARA", "Elias", "Dr. Elias Brandt", "old_mara", "Quill, Mara"]
    )
    def test_a_listed_given_name_anywhere_in_the_name_is_flagged_in_any_case(
        self, make_subject: MakeSubject, listed: Catalog, name: str
    ) -> None:
        subject = make_subject(named(name), catalog=listed)

        assert paths(found(DEFAULT_NAMES, subject)) == ["characters[0].name"]

    @pytest.mark.parametrize(
        "name",
        [
            "Mara's father",
            f"Mara{CURLY_APOSTROPHE}s father",
            "Mara-Jane",
            "Marakesh",
            "The fisherman",
        ],
    )
    def test_a_word_that_only_holds_or_starts_like_a_listed_name_is_not_that_name(
        self, make_subject: MakeSubject, listed: Catalog, name: str
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject(named(name), catalog=listed)) == []


class TestFamilyNames:
    @pytest.mark.parametrize("name", ["Voss", "Anna Voss", "Dr. Anna Voss", "anna voss"])
    def test_a_listed_family_name_at_the_end_of_the_name_is_flagged(
        self, make_subject: MakeSubject, listed: Catalog, name: str
    ) -> None:
        subject = make_subject(named(name), catalog=listed)

        assert paths(found(DEFAULT_NAMES, subject)) == ["characters[0].name"]

    @pytest.mark.parametrize("name", ["Voss the Elder", "Vossberg", "Voss Anna"])
    def test_a_family_name_that_is_not_the_last_word_is_not_flagged(
        self, make_subject: MakeSubject, listed: Catalog, name: str
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject(named(name), catalog=listed)) == []


class TestFullNames:
    def test_a_full_name_inside_a_longer_name_is_flagged(
        self, make_subject: MakeSubject, only_full: Catalog
    ) -> None:
        subject = make_subject(named("Captain Elara Quinn of the Reach"), catalog=only_full)

        [issue] = found(DEFAULT_NAMES, subject)

        assert "the full name 'Elara Quinn'" in issue.message

    @pytest.mark.parametrize("name", ["Elara", "Quinn", "Quinn Elara", "Elara of Quinn"])
    def test_half_of_a_full_name_or_its_words_out_of_order_are_not_the_full_name(
        self, make_subject: MakeSubject, only_full: Catalog, name: str
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject(named(name), catalog=only_full)) == []

    def test_a_word_that_only_starts_like_the_last_word_of_a_full_name_does_not_match(
        self, make_subject: MakeSubject, only_full: Catalog
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject(named("Elara Quinnell"), catalog=only_full)) == []


class TestOddListEntries:
    def test_a_listed_name_with_no_letters_in_it_matches_nothing(
        self, make_subject: MakeSubject, catalog_of: CatalogOf, make_name_list: MakeNameList
    ) -> None:
        dashes = make_name_list(given=("---",), family=("...",), full=("-- --",))

        assert found(DEFAULT_NAMES, make_subject(named("Teodor"), catalog=catalog_of(dashes))) == []

    def test_a_name_with_no_letters_in_it_matches_nothing(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        assert found(DEFAULT_NAMES, make_subject(named("???"), catalog=listed)) == []

    def test_a_word_listed_as_given_and_as_family_is_said_for_both(
        self, make_subject: MakeSubject, catalog_of: CatalogOf, make_name_list: MakeNameList
    ) -> None:
        both = make_name_list(given=("Voss",), family=("Voss",), full=())

        [issue] = found(DEFAULT_NAMES, make_subject(named("Anna Voss"), catalog=catalog_of(both)))

        assert "the given name 'Voss', the family name 'Voss' again" in issue.message


class TestTheFinding:
    def test_the_finding_names_the_character_the_names_found_and_the_list_that_holds_them(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        subject = make_subject(named("Elara Voss"), catalog=listed)

        [issue] = found(DEFAULT_NAMES, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "characters[0].name",
            "Character 'fisherman' is named 'Elara Voss', and models choose the family name "
            "'Voss', the full name 'Elara Voss' again and again.",
            f"characters[0].name is 'Elara Voss', and {ROW} lists family 'Voss', full 'Elara Voss'",
            FixKind.CREATIVE,
            "Give the character a name that fits the world of the story and is on none of "
            "these lists.",
        )

    def test_one_finding_covers_all_the_names_a_character_matches_in_list_order(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        subject = make_subject(named("Mara Elias Voss"), catalog=listed)

        [issue] = found(DEFAULT_NAMES, subject)

        assert issue.message == (
            "Character 'fisherman' is named 'Mara Elias Voss', and models choose the given name "
            "'Elias', the given name 'Mara', the family name 'Voss' again and again."
        )

    def test_each_list_that_holds_a_name_is_cited_and_the_name_is_said_once(
        self, make_subject: MakeSubject, catalog_of: CatalogOf, make_name_list: MakeNameList
    ) -> None:
        first = make_name_list(id="story_prompts", given=("Mara",), family=(), full=())
        second = make_name_list(id="name_requests", given=("MARA", "Kael"), family=(), full=())
        subject = make_subject(named("Mara"), catalog=catalog_of(first, second))

        [issue] = found(DEFAULT_NAMES, subject)

        assert (issue.message, issue.quote) == (
            "Character 'fisherman' is named 'Mara', and models choose the given name 'Mara' "
            "again and again.",
            "characters[0].name is 'Mara', and names:llm_defaults.en/story_prompts lists "
            "given 'Mara'; names:llm_defaults.en/name_requests lists given 'MARA'",
        )

    def test_a_list_that_holds_none_of_the_names_is_not_cited(
        self, make_subject: MakeSubject, catalog_of: CatalogOf, make_name_list: MakeNameList
    ) -> None:
        hit = make_name_list(id="hit", given=("Mara",), family=(), full=())
        miss = make_name_list(id="miss", given=("Kael",), family=(), full=())
        subject = make_subject(named("Mara"), catalog=catalog_of(miss, hit))

        [issue] = found(DEFAULT_NAMES, subject)

        assert (
            issue.quote
            == "characters[0].name is 'Mara', and names:llm_defaults.en/hit lists given 'Mara'"
        )

    def test_a_very_long_name_is_cut_in_the_message_so_that_it_stays_one_line(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        subject = make_subject(named("Mara " + "x" * 200), catalog=listed)

        [issue] = found(DEFAULT_NAMES, subject)

        assert f"is named '{'Mara ' + 'x' * 52}...'," in issue.message


class TestEveryCharacter:
    def test_each_character_with_a_default_name_is_flagged_at_its_own_entry(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        subject = make_subject(
            {"characters[0].name": "Mara", "characters[1].name": "Anna Voss"}, catalog=listed
        )

        assert paths(found(DEFAULT_NAMES, subject)) == ["characters[0].name", "characters[1].name"]

    def test_a_character_with_a_fresh_name_between_two_flagged_ones_is_left_out(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        three = {
            "characters": lambda old: [
                {"id": "a", "name": "Mara"},
                {"id": "b", "name": "Teodor Quill"},
                {"id": "c", "name": "Elias"},
            ]
        }

        assert paths(found(DEFAULT_NAMES, make_subject(three, catalog=listed))) == [
            "characters[0].name",
            "characters[2].name",
        ]

    def test_a_package_with_no_characters_has_no_name_to_flag_and_is_skipped(
        self, make_subject: MakeSubject, listed: Catalog
    ) -> None:
        subject = make_subject({"characters": []}, catalog=listed)

        assert skipped(lambda: found(DEFAULT_NAMES, subject)) == NO_CHARACTER
