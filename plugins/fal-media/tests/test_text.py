"""Data shown to a person: folded to one line, control characters defused, cut to a length."""

from __future__ import annotations

import json

import pytest
from falkit.text import (
    MAX_MESSAGE,
    QUOTE_LIMIT,
    clipped,
    exact_json,
    one_line,
    quoted,
    shell_word,
)

ZERO_WIDTH_SPACE = chr(0x200B)
LINE_SEPARATOR = chr(0x2028)
ACCENT = "\N{LATIN SMALL LETTER E WITH ACUTE}"
CYRILLIC = "\N{CYRILLIC SMALL LETTER DE}\N{CYRILLIC SMALL LETTER A}"


class TestOneLine:
    @pytest.mark.parametrize(
        ("text", "shown"),
        [
            ("plain", "plain"),
            ("  spaced   out  ", "spaced out"),
            ("two\nlines\tand\r\ntabs", "two lines and tabs"),
            ("", ""),
            ("   ", ""),
            ("bell\x07 escape\x1b[31m red", "bell? escape?[31m red"),
            ("null\x00byte", "null?byte"),
            (f"zero{ZERO_WIDTH_SPACE}width", "zero?width"),
            (f"caf{ACCENT} {CYRILLIC}", f"caf{ACCENT} {CYRILLIC}"),
            (f"a{LINE_SEPARATOR}b", "a b"),
        ],
        ids=[
            "plain",
            "edges and runs of blanks",
            "newlines and tabs",
            "empty",
            "blank",
            "terminal escapes",
            "null byte",
            "zero-width space",
            "non-ASCII letters",
            "line separator",
        ],
    )
    def test_whitespace_is_folded_and_unprintable_characters_become_question_marks(
        self, text: str, shown: str
    ) -> None:
        assert one_line(text) == shown


class TestClipped:
    def test_a_short_text_is_only_folded(self) -> None:
        assert clipped("a\nb") == "a b"

    def test_the_default_limit_is_two_hundred_and_forty_characters(self) -> None:
        assert MAX_MESSAGE == 240
        assert clipped("x" * 240) == "x" * 240
        assert clipped("x" * 241) == "x" * 237 + "..."

    @pytest.mark.parametrize(
        ("text", "limit", "shown"),
        [
            ("abcdef", 6, "abcdef"),
            ("abcdefg", 6, "abc..."),
            ("abcdefg", 4, "a..."),
            ("a b  c", 5, "a b c"),
            ("a" * 10 + "\n" + "b" * 10, 12, "a" * 9 + "..."),
        ],
        ids=[
            "at the limit",
            "one over",
            "smallest limit",
            "folded before measuring",
            "folded first",
        ],
    )
    def test_the_cut_text_ends_with_three_dots_within_the_limit(
        self, text: str, limit: int, shown: str
    ) -> None:
        assert clipped(text, limit) == shown
        assert len(clipped(text, limit)) <= limit

    @pytest.mark.parametrize("limit", [3, 2, 0, -1])
    def test_a_limit_with_no_room_for_a_letter_beside_the_dots_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match=rf"^limit must be at least 4, got {limit}$"):
            clipped("text", limit)


class Odd:
    def __repr__(self) -> str:
        return "odd\nthing\x07"


class TestQuoted:
    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            ("abc", "'abc'"),
            ("", "''"),
            (None, "None"),
            (5, "5"),
            (1.5, "1.5"),
            (True, "True"),
            ([1, "a"], "[1, 'a']"),
            ({"a": [None]}, "{'a': [None]}"),
            (b"x", "b'x'"),
            ("line\nbreak", "'line\\nbreak'"),
            (Odd(), "odd thing?"),
        ],
        ids=[
            "text",
            "empty text",
            "null",
            "integer",
            "float",
            "flag",
            "list",
            "object",
            "bytes",
            "newline in a text",
            "odd representation",
        ],
    )
    def test_a_value_is_shown_the_way_the_language_writes_it_on_one_line(
        self, value: object, shown: str
    ) -> None:
        assert quoted(value) == shown

    def test_the_default_limit_is_sixty_characters(self) -> None:
        assert QUOTE_LIMIT == 60
        assert quoted("x" * 58) == "'" + "x" * 58 + "'"
        assert quoted("x" * 59) == "'" + "x" * 56 + "..."

    def test_a_given_limit_replaces_the_default(self) -> None:
        assert quoted("abcdef", 6) == "'ab..."
        assert quoted("abcdef", 100) == "'abcdef'"

    @pytest.mark.parametrize("limit", [3, 0, -5])
    def test_a_limit_without_room_for_the_dots_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match="limit must be at least 4"):
            quoted("text", limit)


class TestExactJson:
    def test_the_text_is_indented_by_two_and_ends_without_a_newline(self) -> None:
        assert exact_json({"a": 1, "b": [2]}) == '{\n  "a": 1,\n  "b": [\n    2\n  ]\n}'

    def test_keys_keep_their_order_unless_sorting_is_asked_for(self) -> None:
        values = {"b": 1, "a": 2}

        assert list(json.loads(exact_json(values))) == ["b", "a"]
        assert list(json.loads(exact_json(values, sort_keys=True))) == ["a", "b"]

    def test_readable_text_stays_as_it_is(self) -> None:
        shown = exact_json({"voice": CYRILLIC, "note": f"caf{ACCENT}"})

        assert f'"voice": "{CYRILLIC}"' in shown
        assert f'"note": "caf{ACCENT}"' in shown

    @pytest.mark.parametrize(
        "mark", ["\x07", "\x1b", "\x7f", ZERO_WIDTH_SPACE, LINE_SEPARATOR], ids=repr
    )
    def test_an_unprintable_mark_is_escaped_and_still_reads_back_as_itself(self, mark: str) -> None:
        shown = exact_json({"x": f"a{mark}b"})

        assert mark not in shown
        assert json.loads(shown) == {"x": f"a{mark}b"}

    def test_a_newline_inside_a_text_is_escaped_and_the_newlines_of_the_layout_stay(self) -> None:
        shown = exact_json({"x": "one\ntwo"})

        assert '"one\\ntwo"' in shown
        assert shown.count("\n") == 2

    @pytest.mark.parametrize("values", [None, [1], "text", 5], ids=repr)
    def test_anything_but_a_mapping_is_refused(self, values: object) -> None:
        with pytest.raises(ValueError, match="values must be a mapping"):
            exact_json(values)  # type: ignore[arg-type]

    def test_without_an_indent_the_text_is_one_line_that_keeps_its_spaces(self) -> None:
        shown = exact_json({"a": 1, "name": "two  spaces", "x": f"a{LINE_SEPARATOR}b"}, indent=None)

        assert shown == '{"a": 1, "name": "two  spaces", "x": "a\\u2028b"}'


class TestShellWord:
    @pytest.mark.parametrize(
        ("text", "word"),
        [
            ("plan.json", "plan.json"),
            ("my plan.json", "'my plan.json'"),
            ("two  spaces.json", "'two  spaces.json'"),
            ("it's.json", "'it'\"'\"'s.json'"),
            (f"caf{ACCENT}.json", f"'caf{ACCENT}.json'"),
            ("", "''"),
            ("; rm -rf x", "'; rm -rf x'"),
        ],
        ids=["plain", "space", "two spaces", "quote", "non-ASCII", "empty", "operator"],
    )
    def test_a_readable_text_is_quoted_as_it_is(self, text: str, word: str) -> None:
        assert shell_word(text) == word

    @pytest.mark.parametrize(
        ("text", "word"),
        [("a\nb.json", "'a b.json'"), ("a\x1b[31mb", "'a?[31mb'"), ("tab\there", "'tab here'")],
        ids=["newline", "terminal escape", "tab"],
    )
    def test_a_text_with_unprintable_marks_is_made_printable_first(
        self, text: str, word: str
    ) -> None:
        assert shell_word(text) == word
