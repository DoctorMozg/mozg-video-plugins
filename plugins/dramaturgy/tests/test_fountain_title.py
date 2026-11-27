"""Reading the title page that opens a Fountain file, and leaving alone what is not one."""

from __future__ import annotations

import pytest
from dramakit.fountain import TitleEntry
from dramakit.fountain_clean import Line, clean
from dramakit.fountain_title import split_title_page

NAME = "\N{CYRILLIC CAPITAL LETTER EN}\N{CYRILLIC SMALL LETTER A}"
Split = tuple[list[tuple[str, str, int]], list[tuple[int, str]]]

SPEC_EXAMPLE = """\
Title:
    _**BRICK & STEEL**_
    _**FULL RETIRED**_
Credit: Written by
Author: Stu Maschwitz
Source: Story by KTM
Draft date: 1/20/2012
Contact:
    Next Level Productions
    1588 Mission Dr.
    Solvang, CA 93463

INT. HOUSE - DAY
"""


def split(text: str) -> Split:
    entries, rest = split_title_page(clean(text).lines)
    return (
        [(entry.key, entry.value, entry.line) for entry in entries],
        [(line.number, line.text) for line in rest],
    )


def kept_everything(text: str) -> bool:
    """Whether the text was handed back whole, as it is when it opens with no title page."""
    entries, rest = split(text)
    return entries == [] and rest == [(line.number, line.text) for line in clean(text).lines]


class TestReading:
    def test_the_example_of_the_syntax_page_is_read_in_full(self) -> None:
        entries, rest = split(SPEC_EXAMPLE)

        assert (entries, rest) == (
            [
                ("Title", "_**BRICK & STEEL**_\n_**FULL RETIRED**_", 1),
                ("Credit", "Written by", 4),
                ("Author", "Stu Maschwitz", 5),
                ("Source", "Story by KTM", 6),
                ("Draft date", "1/20/2012", 7),
                ("Contact", "Next Level Productions\n1588 Mission Dr.\nSolvang, CA 93463", 8),
            ],
            [(12, ""), (13, "INT. HOUSE - DAY")],
        )

    @pytest.mark.parametrize(
        ("text", "entries"),
        [
            ("Title: Dawn", [("Title", "Dawn", 1)]),
            ("Title:Dawn", [("Title", "Dawn", 1)]),
            ("Title :  Dawn  ", [("Title", "Dawn", 1)]),
            ("TITLE: Dawn", [("TITLE", "Dawn", 1)]),
            ("title: Dawn", [("title", "Dawn", 1)]),
            ("Title:", [("Title", "", 1)]),
            ("Title: a: b: c", [("Title", "a: b: c", 1)]),
            ("Title: Dawn\nCredit: by", [("Title", "Dawn", 1), ("Credit", "by", 2)]),
            ("Title: a\n   b\n\tc", [("Title", "a\nb\nc", 1)]),
            ("Title:\n   b   \n\tc\t", [("Title", "b\nc", 1)]),
            ("Title:\n   b", [("Title", "b", 1)]),
            ("Authors: A and B", [("Authors", "A and B", 1)]),
            ("Author: A", [("Author", "A", 1)]),
            ("Credit: Written by", [("Credit", "Written by", 1)]),
            ("Source: Story by KTM", [("Source", "Story by KTM", 1)]),
            ("Draft date: 1/20/2012", [("Draft date", "1/20/2012", 1)]),
            ("Contact: me", [("Contact", "me", 1)]),
            ("Contact Info: me@example.org", [("Contact Info", "me@example.org", 1)]),
            ("Copyright: 2026", [("Copyright", "2026", 1)]),
            ("Notes: first draft", [("Notes", "first draft", 1)]),
            ("Date: 1993", [("Date", "1993", 1)]),
            ("Title: Dawn\nGenre: drama", [("Title", "Dawn", 1), ("Genre", "drama", 2)]),
            (f"Title: x\n{NAME}: y", [("Title", "x", 1), (NAME, "y", 2)]),
            ("Title: x\nDraft-2 date_x: y", [("Title", "x", 1), ("Draft-2 date_x", "y", 2)]),
            ("Title: x\nDr. Who: y", [("Title", "x", 1), ("Dr. Who", "y", 2)]),
            ("Title: x\nA: y", [("Title", "x", 1), ("A", "y", 2)]),
            ("Title: x\nWriter's note: y", [("Title", "x", 1), ("Writer's note", "y", 2)]),
            ("Title: x\nCredit:   Written by", [("Title", "x", 1), ("Credit", "Written by", 2)]),
        ],
        ids=[
            "one entry",
            "no space after the colon",
            "spaces around",
            "upper case key",
            "lower case key",
            "empty value",
            "colons in the value",
            "two entries",
            "continuation lines",
            "continuation lines with spaces at the end",
            "value on the next line",
            "authors",
            "author",
            "credit",
            "source",
            "draft date",
            "contact",
            "contact info",
            "copyright",
            "notes",
            "date",
            "a key the syntax does not list",
            "a key in another alphabet",
            "a key with digits and symbols",
            "a key with a period",
            "a key of one letter",
            "a key with an apostrophe",
            "spaces after the colon of a key line",
        ],
    )
    def test_entries_are_keys_with_inline_and_continued_values(
        self, text: str, entries: list[tuple[str, str, int]]
    ) -> None:
        assert split(text)[0] == entries

    def test_leading_blank_lines_are_skipped_and_numbers_stay_true(self) -> None:
        assert split("\n\nTitle: x\n\nINT. HALL") == (
            [("Title", "x", 3)],
            [(4, ""), (5, "INT. HALL")],
        )

    def test_the_first_blank_line_ends_the_title_page(self) -> None:
        assert split("Title: x\n\nCredit: not part of it") == (
            [("Title", "x", 1)],
            [(2, ""), (3, "Credit: not part of it")],
        )

    def test_a_line_of_spaces_is_blank_and_ends_it_too(self) -> None:
        assert split("Title: a\n    \n   b") == (
            [("Title", "a", 1)],
            [(2, "    "), (3, "   b")],
        )

    def test_a_file_with_only_a_title_page_leaves_nothing_after_it(self) -> None:
        assert split("Title: x\nCredit: y") == ([("Title", "x", 1), ("Credit", "y", 2)], [])

    def test_the_entries_are_title_entries(self) -> None:
        entries, _ = split_title_page(clean("Title: x").lines)

        assert entries == (TitleEntry("Title", "x", 1),)


class TestNotATitlePage:
    @pytest.mark.parametrize(
        "text",
        [
            "",
            "\n\n",
            "INT. HALL - DAY\n\nMara waits.",
            "Mara waits.",
            "Genre: drama",
            "Titles: x",
            "Title x",
            "Mara said: hello",
            "See the Title: Dawn",
            "Title: x\nMara walks in.",
            "Title: x\n  two spaces\nCredit: y",
            "Title: x\n   a\nno colon here",
            "Title: x\n1st: y",
            "Title: x\n_hidden: y",
            "Title: x\n: y",
            "Title: x\nKey(with brackets): y",
            "Title: x\n  ",
        ],
        ids=[
            "empty",
            "blank lines",
            "a scene",
            "action",
            "an unknown opening key",
            "a key that only starts like one",
            "no colon",
            "a colon in action",
            "a key in the middle of a line",
            "action after a key line",
            "two spaces are not an indent",
            "a line with no colon",
            "a key that starts with a digit",
            "a key that starts with an underscore",
            "an empty key",
            "a key with brackets",
            "a line of two spaces",
        ],
    )
    def test_text_that_does_not_open_with_a_clean_run_of_entries_is_handed_back_whole(
        self, text: str
    ) -> None:
        assert kept_everything(text)

    def test_a_continuation_without_an_entry_is_not_a_title_page(self) -> None:
        assert kept_everything("   indented first line\nTitle: x")

    def test_a_title_page_that_is_not_first_is_not_one(self) -> None:
        assert kept_everything("INT. HALL\n\nTitle: x")


class TestScale:
    def test_a_long_line_of_spaces_after_a_key_is_read_in_one_pass(self) -> None:
        text = "Title: x\nKey" + " " * 300_000 + "y"

        assert kept_everything(text)

    def test_many_entries_are_all_read(self) -> None:
        text = "\n".join(f"Key{i}: v{i}" for i in range(2000)).replace("Key0", "Title")

        assert [(key, line) for key, _, line in split(text)[0]][:2] == [("Title", 1), ("Key1", 2)]


def test_the_lines_given_stay_lines() -> None:
    assert split_title_page([Line(1, "Title: x")])[0][0].value == "x"
