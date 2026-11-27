"""Text from files and tools: shown on one safe line, and compared in one folded form."""

from __future__ import annotations

import re

import pytest
from dramakit.text import (
    MAX_MESSAGE,
    SHOWN_LIMIT,
    clipped,
    counted,
    cut_middle,
    folded,
    is_blank,
    one_line,
    require_str,
    shown,
    spelling_key,
    words,
)

NOT_TEXT = [None, 3, 2.5, b"bytes", ["a"]]


class TestOneLine:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("plain words", "plain words"),
            ("  padded  ", "padded"),
            ("two\nlines", "two lines"),
            ("tabs\tand\r\nbreaks", "tabs and breaks"),
            ("many     spaces", "many spaces"),
            ("", ""),
            ("   \n\t ", ""),
            ("no\N{NO-BREAK SPACE}break", "no break"),
            ("line\N{LINE SEPARATOR}sep", "line sep"),
            ("next\N{NEXT LINE}line", "next line"),
        ],
        ids=[
            "plain",
            "padded",
            "newline",
            "tabs and carriage return",
            "runs of spaces",
            "empty",
            "only whitespace",
            "no-break space",
            "line separator",
            "next line",
        ],
    )
    def test_whitespace_folds_to_single_spaces(self, text: str, expected: str) -> None:
        assert one_line(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("\x1b[31mred\x1b[0m", "?[31mred?[0m"),
            ("bell\x07", "bell?"),
            ("nul\x00byte", "nul?byte"),
            ("del\x7f", "del?"),
            ("zero\N{ZERO WIDTH SPACE}width", "zero?width"),
            ("bidi\N{RIGHT-TO-LEFT OVERRIDE}text", "bidi?text"),
        ],
        ids=["escape sequence", "bell", "nul", "delete", "zero-width space", "bidi override"],
    )
    def test_control_characters_are_shown_as_question_marks(self, text: str, expected: str) -> None:
        assert one_line(text) == expected

    @pytest.mark.parametrize(
        "text",
        [
            "caf\N{LATIN SMALL LETTER E WITH ACUTE}",
            "\N{CYRILLIC SMALL LETTER DE}\N{CYRILLIC SMALL LETTER A}",
            "\N{SNOWMAN}",
        ],
        ids=["accent", "cyrillic", "symbol"],
    )
    def test_printable_non_ascii_text_is_kept(self, text: str) -> None:
        assert one_line(text) == text


class TestCounted:
    @pytest.mark.parametrize(
        ("number", "noun", "expected"),
        [
            (0, "rule", "0 rules"),
            (1, "rule", "1 rule"),
            (2, "rule", "2 rules"),
            (1000, "finding", "1000 findings"),
            (11, "word", "11 words"),
        ],
        ids=["none", "one", "two", "thousand", "eleven"],
    )
    def test_the_noun_is_plural_unless_there_is_exactly_one(
        self, number: int, noun: str, expected: str
    ) -> None:
        assert counted(number, noun) == expected

    @pytest.mark.parametrize(
        ("number", "expected"), [(0, "0 families"), (1, "1 family"), (2, "2 families")]
    )
    def test_an_irregular_noun_gives_its_plural(self, number: int, expected: str) -> None:
        assert counted(number, "family", "families") == expected

    def test_a_plural_that_is_empty_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the plural to count with cannot be empty"):
            counted(2, "family", " ")

    def test_a_negative_count_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a count cannot be negative, got -1"):
            counted(-1, "rule")

    @pytest.mark.parametrize("noun", ["", "  ", "\n"])
    def test_a_noun_must_be_text(self, noun: str) -> None:
        with pytest.raises(ValueError, match="the noun to count cannot be empty"):
            counted(1, noun)


class TestClipped:
    def test_the_default_limit_is_the_message_limit(self) -> None:
        assert MAX_MESSAGE == 240
        assert len(clipped("x" * 1000)) == MAX_MESSAGE

    def test_short_text_is_folded_but_not_cut(self) -> None:
        assert clipped("a\nb", 10) == "a b"

    def test_text_exactly_at_the_limit_is_kept(self) -> None:
        assert clipped("abcdefghij", 10) == "abcdefghij"

    def test_one_character_over_the_limit_is_cut_with_three_dots(self) -> None:
        result = clipped("abcdefghijk", 10)

        assert result == "abcdefg..."
        assert len(result) == 10

    def test_the_limit_counts_the_folded_text(self) -> None:
        assert clipped("a  b  c  d", 7) == "a b c d"

    def test_the_smallest_limit_keeps_one_character(self) -> None:
        assert clipped("abcde", 4) == "a..."

    @pytest.mark.parametrize("limit", [3, 2, 1, 0, -5])
    def test_a_limit_too_small_for_the_dots_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match=re.escape(f"limit must be at least 4, got {limit}")):
            clipped("text", limit)

    def test_controls_are_replaced_before_the_cut(self) -> None:
        assert clipped("\x1b" * 12, 8) == "?????..."


class TestCutMiddle:
    def test_text_within_the_limit_is_kept_as_it_is(self) -> None:
        assert cut_middle("a\n b", 10) == "a\n b"

    def test_text_exactly_at_the_limit_is_kept(self) -> None:
        assert cut_middle("abcdefghij", 10) == "abcdefghij"

    def test_one_character_over_the_limit_leaves_out_the_middle(self) -> None:
        result = cut_middle("abcdefghijk", 10)

        assert result == "abcd...ijk"
        assert len(result) == 10

    def test_an_even_room_is_shared_by_the_two_ends(self) -> None:
        assert cut_middle("abcdefghijk", 9) == "abc...ijk"

    def test_the_smallest_limit_keeps_the_start_alone(self) -> None:
        assert cut_middle("abcde", 4) == "a..."

    def test_the_end_of_a_long_value_stays_in_view(self) -> None:
        assert cut_middle(repr("y" * 100 + "\n"), 20) == "'yyyyyyyy...yyyyy\\n'"

    def test_the_cut_text_is_not_folded(self) -> None:
        assert cut_middle("\x1b" * 12, 8) == "\x1b\x1b\x1b...\x1b\x1b"

    @pytest.mark.parametrize("limit", [3, 2, 1, 0, -5])
    def test_a_limit_too_small_for_the_dots_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match=re.escape(f"limit must be at least 4, got {limit}")):
            cut_middle("text", limit)

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to cut must be a string"):
            cut_middle(value, 10)  # type: ignore[arg-type]


class TestShown:
    @pytest.mark.parametrize(
        ("text", "quoted"),
        [
            pytest.param("wide", "'wide'", id="quoted"),
            pytest.param("a  wide\n shot", "'a wide shot'", id="folded to one line"),
            pytest.param("it's", '"it\'s"', id="an apostrophe changes the quotes"),
            pytest.param("a\x1b[31mb", "'a?[31mb'", id="a control character cannot steer"),
        ],
    )
    def test_a_phrase_is_one_quoted_line(self, text: str, quoted: str) -> None:
        assert shown(text) == quoted

    def test_a_phrase_past_the_limit_is_cut_with_three_dots(self) -> None:
        assert shown("x" * 100, 10) == "'xxxxxxx...'"

    def test_the_limit_is_sixty_unless_a_call_gives_its_own(self) -> None:
        assert (SHOWN_LIMIT, len(shown("x" * 500))) == (60, SHOWN_LIMIT + 2)

    def test_a_phrase_of_the_limit_is_shown_whole(self) -> None:
        assert shown("x" * SHOWN_LIMIT) == repr("x" * SHOWN_LIMIT)

    def test_one_character_over_the_limit_is_cut(self) -> None:
        assert shown("x" * (SHOWN_LIMIT + 1)) == f"'{'x' * (SHOWN_LIMIT - 3)}...'"

    def test_a_limit_too_small_for_the_dots_is_refused(self) -> None:
        with pytest.raises(ValueError, match="limit must be at least 4, got 3"):
            shown("text", 3)


class TestIsBlank:
    @pytest.mark.parametrize("text", [None, "", " ", " \t\n", "\N{NO-BREAK SPACE}"])
    def test_nothing_or_only_whitespace_is_blank(self, text: str | None) -> None:
        assert is_blank(text) is True

    @pytest.mark.parametrize("text", ["a", " a ", "0", "."])
    def test_any_visible_character_makes_text_not_blank(self, text: str) -> None:
        assert is_blank(text) is False

    @pytest.mark.parametrize("value", NOT_TEXT[1:])
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to test must be a string"):
            is_blank(value)  # type: ignore[arg-type]


class TestFolded:
    @pytest.mark.parametrize(
        ("text", "form"),
        [
            pytest.param("wide", "wide", id="already folded"),
            pytest.param("MEDIUM Close-Up", "medium close-up", id="case"),
            pytest.param("  padded  ", "padded", id="padding"),
            pytest.param("Structural   Integrity", "structural integrity", id="runs of spaces"),
            pytest.param("a\tb\nc", "a b c", id="tabs and line breaks"),
            pytest.param("Straße", "strasse", id="the case folding of Unicode"),
            pytest.param("Привет  МИР", "привет мир", id="another alphabet"),
            pytest.param("", "", id="empty"),
            pytest.param("  \n ", "", id="only blanks"),
            pytest.param("Old-Man old_man", "old-man old_man", id="hyphens and underscores stay"),
            pytest.param("wide\x07", "wide\x07", id="a control character is left for `shown`"),
        ],
    )
    def test_case_and_the_width_of_spaces_do_not_count(self, text: str, form: str) -> None:
        assert folded(text) == form

    @pytest.mark.parametrize(
        "apostrophe",
        [
            "'",
            "\N{RIGHT SINGLE QUOTATION MARK}",
            "\N{LEFT SINGLE QUOTATION MARK}",
            "\N{MODIFIER LETTER APOSTROPHE}",
        ],
    )
    def test_every_apostrophe_is_the_straight_one(self, apostrophe: str) -> None:
        assert folded(f"Mara{apostrophe}s coat") == "mara's coat"

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to fold must be a string"):
            folded(value)  # type: ignore[arg-type]


class TestWords:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("", [], id="empty"),
            pytest.param("   \n\t ", [], id="only blanks"),
            pytest.param("Stop now", ["Stop", "now"], id="two words, the case kept"),
            pytest.param("Don't stop", ["Don't", "stop"], id="an apostrophe stays inside"),
            pytest.param(
                "Don\N{RIGHT SINGLE QUOTATION MARK}t stop",
                ["Don't", "stop"],
                id="a curly apostrophe is straightened",
            ),
            pytest.param(
                "don\N{LEFT SINGLE QUOTATION MARK}t",
                ["don't"],
                id="a left curly quote is taken for an apostrophe",
            ),
            pytest.param(
                "It\N{MODIFIER LETTER APOSTROPHE}s",
                ["It's"],
                id="a modifier apostrophe is straightened",
            ),
            pytest.param("'quoted'", ["quoted"], id="outer apostrophes are no part of a word"),
            pytest.param("rock'n'roll", ["rock'n'roll"], id="several apostrophes in a word"),
            pytest.param("Wait, what?!", ["Wait", "what"], id="punctuation is left out"),
            pytest.param("wait--what", ["wait", "what"], id="a double dash splits"),
            pytest.param("forty-two", ["forty", "two"], id="a hyphen splits"),
            pytest.param("snake_case", ["snake", "case"], id="an underscore splits"),
            pytest.param(
                "don't_stop", ["don't", "stop"], id="an underscore splits after an apostrophe too"
            ),
            pytest.param("*really* _now_", ["really", "now"], id="emphasis marks are left out"),
            pytest.param("Call 911 now", ["Call", "911", "now"], id="digits are a word"),
            pytest.param("... \N{EM DASH} !?", [], id="bare punctuation"),
            pytest.param("Привет, мир", ["Привет", "мир"], id="Cyrillic"),
            pytest.param("José Zoë", ["José", "Zoë"], id="accents stay in the word"),
            pytest.param("日本語", ["日本語"], id="no blanks, one word"),
        ],
    )
    def test_the_words_are_the_runs_of_letters_and_digits(
        self, text: str, expected: list[str]
    ) -> None:
        assert words(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("Mara-Jane", ["Mara-Jane"], id="a hyphen joins two parts"),
            pytest.param("state-of-the-art", ["state-of-the-art"], id="several hyphens"),
            pytest.param("Mara's father", ["Mara's", "father"], id="an apostrophe joins too"),
            pytest.param("-Mara-", ["Mara"], id="a hyphen at either end is no part of a word"),
            pytest.param("wait--what", ["wait", "what"], id="a double dash still splits"),
            pytest.param("snake_case", ["snake", "case"], id="an underscore still splits"),
        ],
    )
    def test_a_hyphen_can_stay_inside_a_word(self, text: str, expected: list[str]) -> None:
        assert words(text, hyphenated=True) == expected

    def test_the_words_of_the_folded_text_are_what_two_texts_are_compared_by(self) -> None:
        assert words(folded("Straße DON\N{RIGHT SINGLE QUOTATION MARK}T")) == ["strasse", "don't"]

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to split into words must be a string"):
            words(value)  # type: ignore[arg-type]


class TestSpellingKey:
    @pytest.mark.parametrize(
        "written", ["close-up", "Close-Up", "close up", " close  up ", "CLOSE_UP", "close--up"]
    )
    def test_case_hyphens_underscores_and_spacing_make_no_difference(self, written: str) -> None:
        assert spelling_key(written) == "close up"

    def test_different_words_keep_different_keys(self) -> None:
        assert spelling_key("close-up") != spelling_key("closeup")

    def test_a_term_with_no_letters_or_digits_has_the_empty_key(self) -> None:
        assert spelling_key(" - _ ") == ""

    def test_digits_are_part_of_a_word(self) -> None:
        assert spelling_key("Shot-2") == "shot 2"

    @pytest.mark.parametrize(
        "written", ["Dutch angle's", "dutch angle\N{RIGHT SINGLE QUOTATION MARK}s", "DUTCH ANGLE'S"]
    )
    def test_an_apostrophe_keeps_a_word_in_one_piece_whichever_mark_is_typed(
        self, written: str
    ) -> None:
        assert spelling_key(written) == "dutch angle's"


class TestRequireStr:
    @pytest.mark.parametrize("text", ["", " ", "word"])
    def test_a_string_comes_back_as_it_is_even_when_it_is_empty(self, text: str) -> None:
        assert require_str(text, "the text") == text

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_anything_else_is_refused_by_the_name_the_call_gives(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=re.escape(f"the line must be a string, got {value!r}")
        ):
            require_str(value, "the line")
