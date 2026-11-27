"""Words and sentences of a spoken text: what counts, and what is left out."""

from __future__ import annotations

import re

import pytest
from dramakit.speech_words import sentences, tokens

NOT_TEXT = [None, 3, 2.5, b"bytes", ["a"]]


class TestTokens:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("", (), id="empty"),
            pytest.param("   \n\t ", (), id="only blanks"),
            pytest.param("Stop now", ("Stop", "now"), id="two words"),
            pytest.param("Don't stop", ("Don't", "stop"), id="an apostrophe stays inside"),
            pytest.param(
                "Don\N{RIGHT SINGLE QUOTATION MARK}t stop",
                ("Don't", "stop"),
                id="a curly apostrophe is straightened",
            ),
            pytest.param(
                "It\N{MODIFIER LETTER APOSTROPHE}s",
                ("It's",),
                id="a modifier apostrophe is straightened",
            ),
            pytest.param("'quoted'", ("quoted",), id="outer apostrophes are no part of a word"),
            pytest.param("rock'n'roll", ("rock'n'roll",), id="several apostrophes in a word"),
            pytest.param(
                "don\N{LEFT SINGLE QUOTATION MARK}t",
                ("don't",),
                id="a left curly quote is taken for an apostrophe",
            ),
            pytest.param("Wait, what?!", ("Wait", "what"), id="punctuation is left out"),
            pytest.param("wait--what", ("wait", "what"), id="a double dash splits"),
            pytest.param("forty-two", ("forty", "two"), id="a hyphen splits"),
            pytest.param("snake_case", ("snake", "case"), id="an underscore splits"),
            pytest.param(
                "don't_stop", ("don't", "stop"), id="an underscore splits after an apostrophe too"
            ),
            pytest.param("*really* _now_", ("really", "now"), id="emphasis marks are left out"),
            pytest.param("Call 911 now", ("Call", "911", "now"), id="digits are a word"),
            pytest.param("... \N{EM DASH} !?", (), id="bare punctuation"),
            pytest.param("[calm] Hello", ("Hello",), id="a tag is not spoken"),
            pytest.param("[sighs]", (), id="a tag alone"),
            pytest.param("[...] Hello", ("Hello",), id="a bracket without a letter is punctuation"),
            pytest.param(
                "[outer [inner]] go", ("outer", "go"), id="of nested brackets the inner is the tag"
            ),
            pytest.param("hello[softly]world", ("hello", "world"), id="a tag splits"),
            pytest.param("[softly this is", ("softly", "this", "is"), id="an open bracket is text"),
            pytest.param("Привет, мир", ("Привет", "мир"), id="Cyrillic"),
            pytest.param("José Zoë", ("José", "Zoë"), id="accents stay in the word"),
            pytest.param("日本語", ("日本語",), id="no blanks, one word"),
        ],
    )
    def test_the_words_are_what_a_voice_would_say(
        self, text: str, expected: tuple[str, ...]
    ) -> None:
        assert tokens(text) == expected

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=re.escape("the text to split into words must be a string")
        ):
            tokens(value)  # type: ignore[arg-type]


class TestSentences:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("", [], id="empty"),
            pytest.param("Hello", ["Hello"], id="one sentence without an end"),
            pytest.param(
                "Hello. How are you? Fine!",
                ["Hello.", "How are you?", "Fine!"],
                id="three marks",
            ),
            pytest.param("3.5 meters long.", ["3.5 meters long."], id="a point inside a number"),
            pytest.param("Hello, there.", ["Hello, there."], id="a comma does not end it"),
            pytest.param("Really?! Yes.", ["Really?!", "Yes."], id="two marks in a row"),
            pytest.param("Wait... what", ["Wait...", "what"], id="three points and no mark after"),
            pytest.param("One.\nTwo.", ["One.", "Two."], id="a line break is a space"),
            pytest.param(
                "Wait \N{EM DASH} what?", ["Wait \N{EM DASH} what?"], id="a dash does not end it"
            ),
            pytest.param(
                "Wait\N{HORIZONTAL ELLIPSIS} what?",
                ["Wait\N{HORIZONTAL ELLIPSIS}", "what?"],
                id="an ellipsis ends it",
            ),
            pytest.param("I... I don't know.", ["I...", "I don't know."], id="three points end it"),
            pytest.param(
                'He said "Go." Then left.', ['He said "Go."', "Then left."], id="a closing quote"
            ),
            pytest.param(
                "(Is it true?) Yes.", ["(Is it true?)", "Yes."], id="a bracketed question"
            ),
            pytest.param("Done.)  Next.", ["Done.)", "Next."], id="a closing bracket"),
            pytest.param("...", [], id="only punctuation"),
            pytest.param("[sighs]", [], id="only a tag"),
            pytest.param(
                "Hello. ... Bye.", ["Hello.", "Bye."], id="a piece without a word is dropped"
            ),
            pytest.param("  Padded.  ", ["Padded."], id="the pieces are trimmed"),
            pytest.param("Padded   ", ["Padded"], id="a last sentence without a mark is trimmed"),
            pytest.param("Hello\nthere.", ["Hello\nthere."], id="a sentence over two lines"),
            pytest.param(
                "Go! Now? Yes\N{HORIZONTAL ELLIPSIS}",
                ["Go!", "Now?", "Yes\N{HORIZONTAL ELLIPSIS}"],
                id="each mark",
            ),
        ],
    )
    def test_a_text_falls_into_the_sentences_that_hold_a_word(
        self, text: str, expected: list[str]
    ) -> None:
        assert sentences(text) == expected

    @pytest.mark.parametrize(
        "closer",
        [
            "'",
            '"',
            ")",
            "]",
            "\N{RIGHT DOUBLE QUOTATION MARK}",
            "\N{RIGHT SINGLE QUOTATION MARK}",
            "\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}",
        ],
    )
    def test_a_closing_quote_or_bracket_stays_with_the_sentence_it_closes(
        self, closer: str
    ) -> None:
        assert sentences(f"Done.{closer} Next.") == [f"Done.{closer}", "Next."]

    def test_a_tag_stays_in_the_sentence_it_belongs_to(self) -> None:
        assert sentences("[calm] Go home. [angry] Now!") == ["[calm] Go home.", "[angry] Now!"]

    @pytest.mark.parametrize("value", NOT_TEXT)
    def test_something_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to split into sentences must be a string"):
            sentences(value)  # type: ignore[arg-type]
