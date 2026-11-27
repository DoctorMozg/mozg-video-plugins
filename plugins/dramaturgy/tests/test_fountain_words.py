"""The words a Fountain script prints, and the first place where two scripts do not read alike."""

from __future__ import annotations

import pytest
from dramakit.fountain_parser import parse
from dramakit.fountain_words import (
    Differs,
    GoesOn,
    Stops,
    Word,
    drop_added_openers,
    first_parting,
    printed_words,
)


def spoken(text: str) -> list[str]:
    """The words of a script in the order they are printed."""
    return [word.text for word in printed_words(parse(text))]


def keyed(text: str) -> list[Word]:
    return printed_words(parse(text))


def openers(text: str) -> list[str]:
    """The words of a script that open a scene heading."""
    return [word.text for word in keyed(text) if word.opens_heading]


def kept_against(script: str, source: str) -> list[str]:
    """The words of `script` that are compared with `source`, once added openers are left out."""
    return [word.text for word in drop_added_openers(keyed(script), keyed(source))]


SCRIPT = (
    "EXT. PIER - DAWN\n"
    "\n"
    "A fisherman coils the rope.\n"
    "\n"
    "MARA (V.O.)\n"
    "(softly)\n"
    "He never says goodbye.\n"
    "\n"
    "CUT TO:\n"
)


class TestThePrintedWords:
    def test_every_printed_element_gives_its_words_in_order(self) -> None:
        assert spoken(SCRIPT) == [
            *("EXT", "PIER", "DAWN"),
            *("A", "fisherman", "coils", "the", "rope"),
            "MARA",
            "softly",
            *("He", "never", "says", "goodbye"),
            *("CUT", "TO"),
        ]

    def test_each_word_knows_the_line_of_the_file_it_stands_on(self) -> None:
        lines = {word.text: word.line for word in keyed(SCRIPT)}

        assert (lines["EXT"], lines["fisherman"], lines["MARA"], lines["softly"], lines["He"]) == (
            1,
            3,
            5,
            6,
            7,
        )

    def test_the_extension_of_a_cue_is_not_a_word_of_the_script(self) -> None:
        assert "V" not in spoken(SCRIPT)

    @pytest.mark.parametrize(
        ("markup", "plain"),
        [
            pytest.param("A *fisherman* coils.", "A fisherman coils.", id="italics"),
            pytest.param("A **fisherman** coils.", "A fisherman coils.", id="bold"),
            pytest.param("A _fisherman_ coils.", "A fisherman coils.", id="underline"),
            pytest.param("A fisherman coils. [[check]]", "A fisherman coils.", id="a note"),
            pytest.param("A /* old */ fisherman coils.", "A fisherman coils.", id="a boneyard"),
            pytest.param("!A fisherman coils.", "A fisherman coils.", id="forced action"),
            pytest.param(".EXT. PIER #12#", "EXT. PIER", id="a forced heading with a number"),
            pytest.param("Title: A Boat\n\nA fisherman coils.", "A fisherman coils.", id="a title"),
            pytest.param("# Act one\n\nA fisherman coils.", "A fisherman coils.", id="a section"),
            pytest.param(
                "= A summary\n\nA fisherman coils.", "A fisherman coils.", id="a synopsis"
            ),
            pytest.param("A fisherman, coils...", "A fisherman coils", id="punctuation"),
            pytest.param(
                "A fisherman\u2019s coils.", "A fisherman's coils.", id="a curly apostrophe"
            ),
            pytest.param("A well-known fisherman.", "A well known fisherman.", id="a hyphen"),
            pytest.param("A cafe\u0301 opens.", "A caf\u00e9 opens.", id="an accent typed apart"),
            pytest.param("A fisherman coils.\r\n", "A fisherman coils.\n", id="windows line ends"),
        ],
    )
    def test_markup_and_punctuation_are_not_words(self, markup: str, plain: str) -> None:
        assert spoken(markup) == spoken(plain)

    def test_words_of_any_alphabet_are_words(self) -> None:
        assert spoken("Лодка качается на воде.") == ["Лодка", "качается", "на", "воде"]

    def test_a_number_is_a_word(self) -> None:
        assert spoken("He counts 10 boats.") == ["He", "counts", "10", "boats"]

    def test_a_script_that_prints_nothing_has_no_words(self) -> None:
        assert spoken("# Only a section\n\n= and a synopsis\n") == []

    def test_a_word_is_compared_without_its_case(self) -> None:
        assert Word("Rope", 3).key == Word("rope", 9).key


class TestWherePrintedWordsPart:
    @staticmethod
    def parting(script: str, source: str) -> object:
        return first_parting(keyed(script), keyed(source))

    def test_scripts_that_read_alike_do_not_part(self) -> None:
        assert self.parting(SCRIPT, SCRIPT.upper()) is None

    def test_two_scripts_without_words_do_not_part(self) -> None:
        assert self.parting("# one\n", "= two\n") is None

    def test_a_changed_word_is_found_where_it_stands(self) -> None:
        parting = self.parting("A man coils his rope.", "A man coils the rope.")

        assert isinstance(parting, Differs)
        assert (parting.index, parting.script.text, parting.source.text) == (3, "his", "the")

    def test_the_first_word_can_be_the_one_that_differs(self) -> None:
        parting = self.parting("The man coils.", "A man coils.")

        assert isinstance(parting, Differs)
        assert parting.index == 0

    def test_a_word_added_in_the_middle_parts_at_the_added_word(self) -> None:
        parting = self.parting("A man slowly coils the rope.", "A man coils the rope.")

        assert isinstance(parting, Differs)
        assert (parting.script.text, parting.source.text) == ("slowly", "coils")

    def test_a_word_dropped_from_the_middle_parts_at_the_word_after_it(self) -> None:
        parting = self.parting("A man the rope.", "A man coils the rope.")

        assert isinstance(parting, Differs)
        assert (parting.script.text, parting.source.text) == ("the", "coils")

    def test_only_the_first_place_is_given(self) -> None:
        parting = self.parting("A boy coils his rope.", "A man coils the rope.")

        assert isinstance(parting, Differs)
        assert parting.index == 1

    def test_a_script_that_ends_early_parts_where_the_source_goes_on(self) -> None:
        parting = self.parting("A man coils.", "A man coils the rope.")

        assert isinstance(parting, Stops)
        assert (parting.index, parting.source.text) == (3, "the")

    def test_a_script_with_no_words_stops_at_the_first_word_of_the_source(self) -> None:
        parting = self.parting("# nothing\n", "A man coils.")

        assert isinstance(parting, Stops)
        assert (parting.index, parting.source.text) == (0, "A")

    def test_a_script_that_goes_on_parts_where_the_source_ends(self) -> None:
        parting = self.parting("A man coils the rope.", "A man coils.")

        assert isinstance(parting, GoesOn)
        assert (parting.index, parting.script.text) == (3, "the")

    def test_the_words_of_the_parting_know_their_lines(self) -> None:
        parting = self.parting("A man.\n\nHe coils his rope.", "A man.\n\nHe coils the rope.")

        assert isinstance(parting, Differs)
        assert (parting.script.line, parting.source.line) == (3, 3)


class TestTheOpenerOfAHeading:
    @pytest.mark.parametrize(
        ("heading", "opening", "rest"),
        [
            pytest.param("INT. KITCHEN - DAY", ["INT"], ["KITCHEN", "DAY"], id="interior"),
            pytest.param("ext. pier - dawn", ["ext"], ["pier", "dawn"], id="lower case"),
            pytest.param("INT./EXT. CAR - DAY", ["INT", "EXT"], ["CAR", "DAY"], id="both"),
            pytest.param("EXT/INT HOUSE", ["EXT", "INT"], ["HOUSE"], id="both with a slash"),
            pytest.param("I/E CAR", ["I", "E"], ["CAR"], id="the short form"),
            pytest.param("EST. LONDON - 1793", ["EST"], ["LONDON", "1793"], id="establishing"),
            pytest.param("INT.HALL", ["INT"], ["HALL"], id="no space after the period"),
            pytest.param(
                ".EXT. PIER #12#", ["EXT"], ["PIER"], id="a forced heading with an opener"
            ),
            pytest.param(".HARBOUR - DAWN", [], ["HARBOUR", "DAWN"], id="a forced heading without"),
            pytest.param(".EXTERIOR PIER", [], ["EXTERIOR", "PIER"], id="a word that starts alike"),
        ],
    )
    def test_the_words_that_open_a_heading_are_told_from_the_rest(
        self, heading: str, opening: list[str], rest: list[str]
    ) -> None:
        assert (openers(heading), spoken(heading)[len(opening) :]) == (opening, rest)

    def test_a_word_that_looks_like_an_opener_in_action_is_a_plain_word(self) -> None:
        assert openers("He types\nEXT is short.") == []

    def test_an_opener_is_not_asked_of_a_line_that_is_no_heading(self) -> None:
        assert openers("A fisherman coils the rope.") == []


class TestAddedOpeners:
    def test_an_opener_added_to_a_line_the_user_wrote_plain_is_not_compared(self) -> None:
        assert kept_against("EXT. PIER - DAWN", "PIER - DAWN") == ["PIER", "DAWN"]

    def test_an_opener_where_the_source_has_one_is_compared(self) -> None:
        assert kept_against("EXT. PIER - DAWN", "EXT. PIER - DAWN") == ["EXT", "PIER", "DAWN"]

    def test_an_opener_against_another_opener_stays_so_that_the_change_is_found(self) -> None:
        assert kept_against("INT. PIER", "EXT. PIER") == ["INT", "PIER"]

    def test_both_openers_of_a_slash_form_added_are_left_out(self) -> None:
        assert kept_against("INT./EXT. CAR", "CAR") == ["CAR"]

    def test_only_the_added_ones_go_when_the_script_has_several_headings(self) -> None:
        script = "EXT. PIER\n\nA man waits.\n\nINT. BOAT\n\nHe sits."
        source = "EXT. PIER\n\nA man waits.\n\nBOAT\n\nHe sits."

        assert kept_against(script, source) == [
            "EXT",
            "PIER",
            "A",
            "man",
            "waits",
            "BOAT",
            "He",
            "sits",
        ]

    def test_an_opener_past_the_end_of_the_source_is_left_out(self) -> None:
        assert kept_against("A man.\n\nEXT. PIER", "A man.") == ["A", "man", "PIER"]

    def test_an_opener_against_the_same_plain_word_stays(self) -> None:
        script = [Word("EXT", 1, opens_heading=True), Word("PIER", 1)]
        source = [Word("EXT", 1), Word("PIER", 1)]

        assert drop_added_openers(script, source) == script

    def test_an_opener_against_nothing_is_left_out(self) -> None:
        assert drop_added_openers([Word("EXT", 1, opens_heading=True)], []) == []

    def test_a_script_without_openers_comes_back_as_it_is(self) -> None:
        words = keyed("A man coils the rope.")

        assert drop_added_openers(words, keyed("Another text.")) == words

    def test_two_scripts_with_no_words_stay_empty(self) -> None:
        assert drop_added_openers([], []) == []

    def test_a_dropped_opener_is_still_a_dropped_word(self) -> None:
        parting = first_parting(
            drop_added_openers(keyed("PIER - DAWN"), keyed("EXT. PIER - DAWN")),
            keyed("EXT. PIER - DAWN"),
        )

        assert isinstance(parting, Differs)
        assert (parting.script.text, parting.source.text) == ("PIER", "EXT")
