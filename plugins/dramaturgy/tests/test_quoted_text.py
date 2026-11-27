"""Quoted text: how a quote is held against the artifact, and what a decision is keyed on."""

from __future__ import annotations

import pytest
from dramakit.quoted_text import MIN_EXCERPT, excerpts, quote_form, quoted_digest, quoted_text

BEAT = 'script.beats[0].state_change is "an empty misty harbour becomes a working morning"'
OPEN, CLOSE = "\N{LEFT DOUBLE QUOTATION MARK}", "\N{RIGHT DOUBLE QUOTATION MARK}"
APOSTROPHE = "\N{RIGHT SINGLE QUOTATION MARK}"
EN_DASH, EM_DASH = "\N{EN DASH}", "\N{EM DASH}"
ELLIPSIS = "\N{HORIZONTAL ELLIPSIS}"
FULLWIDTH = "\N{FULLWIDTH LATIN SMALL LETTER A}\N{FULLWIDTH LATIN CAPITAL LETTER B}"
CIRCLED_ONE = "\N{CIRCLED DIGIT ONE}"


class TestQuoteForm:
    @pytest.mark.parametrize(
        ("written", "form"),
        [
            ("An Empty   Misty\nHARBOUR", "an empty misty harbour"),
            (f"it{APOSTROPHE}s {OPEN}quiet{CLOSE}", 'it\'s "quiet"'),
            (f"calm {EN_DASH} warm {EM_DASH} slow", "calm - warm - slow"),
            (f"{FULLWIDTH} {CIRCLED_ONE}", "ab 1"),
            ("  padded  ", "padded"),
            ("", ""),
        ],
    )
    def test_two_spellings_of_the_same_words_have_one_form(self, written: str, form: str) -> None:
        assert quote_form(written) == form

    @pytest.mark.parametrize("value", [None, 7, b"bytes", ["a"]])
    def test_only_text_has_a_form(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to compare must be a string"):
            quote_form(value)  # type: ignore[arg-type]


class TestExcerpts:
    def test_the_double_quoted_piece_is_what_a_quote_holds_of_the_artifact(self) -> None:
        assert excerpts(BEAT) == ["an empty misty harbour becomes a working morning"]

    def test_curly_quotes_mark_an_excerpt_as_straight_ones_do(self) -> None:
        quote = f"line 3 reads {OPEN}Mist lies on flat water{CLOSE} and nobody acts"

        assert excerpts(quote) == ["mist lies on flat water"]

    def test_an_ellipsis_in_any_spelling_cuts_the_excerpt_in_two(self) -> None:
        dots = 'reads "an empty misty harbour ... a working morning"'
        mark = f'reads "an empty misty harbour{ELLIPSIS}a working morning"'

        assert excerpts(dots) == excerpts(mark) == ["an empty misty harbour", "a working morning"]

    def test_several_quoted_pieces_come_in_the_order_written(self) -> None:
        assert excerpts('"Second part" comes after "first part" in the quote') == [
            "second part",
            "first part",
        ]

    def test_a_piece_too_short_to_prove_anything_is_dropped(self) -> None:
        short = "x" * (MIN_EXCERPT - 1)

        assert excerpts(f'is "{short}" and "{short}x"') == [f"{short}x"]

    @pytest.mark.parametrize(
        "quote",
        [
            "shots[].planned_s is 4, 4, 4, 4, so no length was chosen",
            'a stray " mark and no closing one',
            'only "" nothing',
            "",
        ],
    )
    def test_a_quote_with_nothing_between_double_quotes_has_no_excerpt(self, quote: str) -> None:
        assert excerpts(quote) == []

    def test_only_text_is_a_quote(self) -> None:
        with pytest.raises(ValueError, match="the quote must be a string"):
            excerpts(None)  # type: ignore[arg-type]


class TestQuotedText:
    def test_a_quote_with_excerpts_stands_on_them_and_not_on_the_words_around(self) -> None:
        assert quoted_text(BEAT) == "an empty misty harbour becomes a working morning"

    def test_the_excerpts_of_a_quote_are_one_to_a_line(self) -> None:
        assert quoted_text('"first part" then "second part"') == "first part\nsecond part"

    def test_a_quote_without_excerpts_stands_on_the_whole_of_it(self) -> None:
        quote = "shots[].planned_s is 4, 4, 4, 4, so no length was chosen for its beat"

        assert quoted_text(quote) == quote


class TestQuotedDigest:
    def test_it_is_a_sha256_in_hex(self) -> None:
        assert len(quoted_digest(BEAT)) == 64
        assert int(quoted_digest(BEAT), 16) >= 0

    def test_spacing_case_and_curly_marks_do_not_change_it(self) -> None:
        plain = 'beat reads "an empty misty harbour"'
        dressed = f"beat reads {OPEN}An  EMPTY misty\nharbour{CLOSE}"

        assert quoted_digest(plain) == quoted_digest(dressed)

    def test_words_around_the_excerpt_do_not_change_it(self) -> None:
        first = 'beat reads "an empty misty harbour"; nobody acts'
        second = 'the beat opens on "an empty misty harbour" and holds there'

        assert quoted_digest(first) == quoted_digest(second)

    def test_another_excerpt_has_another_digest(self) -> None:
        assert quoted_digest('reads "an empty misty harbour"') != quoted_digest(
            'reads "a crowded busy harbour"'
        )

    def test_a_quote_without_excerpts_is_told_apart_by_its_whole_text(self) -> None:
        assert quoted_digest("planned_s is 4, 4, 4, 4") != quoted_digest("planned_s is 4, 4, 5, 4")

    def test_a_lone_surrogate_from_json_does_not_stop_it(self) -> None:
        lone = chr(0xD800)

        assert len(quoted_digest(f'reads "a broken {lone} mark"')) == 64
