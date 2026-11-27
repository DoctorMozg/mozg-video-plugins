"""Cutting notes and boneyards out of a script text without losing the line numbers."""

from __future__ import annotations

import random

import pytest
from dramakit.fountain import Hidden, Problem
from dramakit.fountain_clean import clean, ends_block

NON_LATIN = "\N{CYRILLIC CAPITAL LETTER ZHE}\N{CYRILLIC SMALL LETTER YA}"
BOM = "\N{ZERO WIDTH NO-BREAK SPACE}"
PIECES = ["a", " ", "\n", "\n", "\n\n", "[[", "]]", "/*", "*/", "x", "\t", "  \n", "\r\n"]


def kept(text: str) -> list[tuple[int, str]]:
    return [(line.number, line.text) for line in clean(text).lines]


def hidden(items: tuple[Hidden, ...]) -> list[tuple[int, str]]:
    return [(item.line, item.text) for item in items]


def problem_lines(text: str) -> list[int]:
    return [problem.line for problem in clean(text).problems]


def broken_promises(text: str) -> list[str]:
    """Everything that a cleaned text must keep true whatever it held."""
    cleaned = clean(text)
    line_count = len(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    numbers = [line.number for line in cleaned.lines]
    others = [item.line for item in (*cleaned.notes, *cleaned.boneyards)]
    others += [problem.line for problem in cleaned.problems]
    found = []
    if numbers != sorted(set(numbers)):
        found.append(f"line numbers do not increase: {numbers}")
    if any(not 1 <= number <= line_count for number in numbers + others):
        found.append(f"a line number is outside 1..{line_count}")
    if any("\n" in line.text for line in cleaned.lines):
        found.append("a line holds a line break")
    return found


class TestPlainText:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("", []),
            ("\n", [(1, "")]),
            ("one", [(1, "one")]),
            ("one\n", [(1, "one")]),
            ("one\n\ntwo", [(1, "one"), (2, ""), (3, "two")]),
            ("one\n\n", [(1, "one"), (2, "")]),
            ("\n\none", [(1, ""), (2, ""), (3, "one")]),
            ("\tindented  \n  ", [(1, "\tindented  "), (2, "  ")]),
            (f"{NON_LATIN}\n{NON_LATIN}", [(1, NON_LATIN), (2, NON_LATIN)]),
            ("[a] [b] (c) * / ]]", [(1, "[a] [b] (c) * / ]]")]),
        ],
        ids=[
            "empty",
            "one line break",
            "no line break",
            "a closing line break is not another line",
            "a blank line between",
            "a trailing blank line",
            "leading blank lines",
            "spaces and tabs are kept",
            "non-latin text",
            "single brackets and stray closers",
        ],
    )
    def test_text_without_hidden_parts_is_kept_line_by_line(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert kept(text) == expected

    def test_nothing_is_reported_for_plain_text(self) -> None:
        cleaned = clean("INT. HALL - DAY\n\nMara waits.\n")

        assert (cleaned.notes, cleaned.boneyards, cleaned.problems) == ((), (), ())

    @pytest.mark.parametrize("part", ["lines", "notes", "boneyards", "problems"])
    def test_every_part_of_the_result_is_a_tuple(self, part: str) -> None:
        assert isinstance(getattr(clean("a [[n]] /* b */"), part), tuple)


class TestLineEndings:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("x\r\ny\rz", [(1, "x"), (2, "y"), (3, "z")]),
            ("\r\n\r\n", [(1, ""), (2, "")]),
            ("\r\r", [(1, ""), (2, "")]),
            ("a\r\n\r\n[[n]]\r\nb", [(1, "a"), (2, ""), (4, "b")]),
            ("a\r[[n]]\rb", [(1, "a"), (3, "b")]),
        ],
        ids=["mixed", "windows blank line", "old mac blank line", "windows note", "old mac note"],
    )
    def test_every_kind_of_line_break_counts_as_one_line(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert kept(text) == expected


class TestByteOrderMark:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (f"{BOM}a", [(1, "a")]),
            (f"{BOM}{BOM}a", [(1, f"{BOM}a")]),
            (f"a{BOM}", [(1, f"a{BOM}")]),
            (f"a\n{BOM}b", [(1, "a"), (2, f"{BOM}b")]),
            (BOM, []),
            (f"{BOM}[[n]]a", [(1, "a")]),
        ],
        ids=[
            "leading",
            "only the first of two",
            "trailing",
            "on a later line",
            "alone",
            "before a note",
        ],
    )
    def test_only_a_mark_at_the_very_start_is_dropped(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert kept(text) == expected


class TestNotes:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("A [[x]] B", [(1, "A  B")]),
            ("[[x]]A", [(1, "A")]),
            ("A[[x]]", [(1, "A")]),
            ("A\n[[x]]\nB", [(1, "A"), (3, "B")]),
            ("[[x]]", []),
            ("[[x]]\nA", [(2, "A")]),
            ("A\n[[x]]", [(1, "A")]),
            ("   [[x]]   \nA", [(2, "A")]),
            ("\N{NO-BREAK SPACE}[[x]]\t\nA", [(2, "A")]),
            ("A\n\n[[x]]\n\nB", [(1, "A"), (2, ""), (4, ""), (5, "B")]),
            ("[[a]] x [[b]]\ny", [(1, " x "), (2, "y")]),
            ("[[a]][[b]]\ny", [(2, "y")]),
            ("A [[x\ny]] B\nC", [(1, "A  B"), (3, "C")]),
            ("[[x\ny]]\nz", [(3, "z")]),
            ("[[x\ny\nz]]w", [(3, "w")]),
            ("A\nB [[x\ny]]\nC", [(1, "A"), (2, "B "), (4, "C")]),
        ],
        ids=[
            "inside a line",
            "at the start of a line",
            "at the end of a line",
            "alone on a line",
            "alone in the file",
            "first line",
            "last line",
            "alone with spaces around",
            "alone with other whitespace around",
            "between blank lines",
            "two on a line",
            "two touching",
            "across two lines",
            "across two lines, then alone",
            "across three lines",
            "starting mid-line, ending at a line end",
        ],
    )
    def test_a_note_is_cut_and_the_lines_keep_their_numbers(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert kept(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("[[a]] [[b]]", [(1, "a"), (1, "b")]),
            ("x\n[[one]]\ny\n[[two]]", [(2, "one"), (4, "two")]),
            ("[[  padded  ]]", [(1, "padded")]),
            ("[[]]", [(1, "")]),
            ("a [[x\ny]]", [(1, "x\ny")]),
            ("a\n[[x\ny]]", [(2, "x\ny")]),
            ("[[a\n  \nb]]", [(1, "a\n  \nb")]),
            ("[[a\r\n  \r\nb]]", [(1, "a\n  \nb")]),
            (f"[[{NON_LATIN}]]", [(1, NON_LATIN)]),
            ("[[a /* b */ c]]", [(1, "a  c")]),
        ],
        ids=[
            "two on a line",
            "on different lines",
            "text is trimmed",
            "empty note",
            "multi-line",
            "multi-line on a later line",
            "a line of two spaces stays inside",
            "the same with windows line breaks",
            "non-latin",
            "a boneyard inside is cut first",
        ],
    )
    def test_each_note_is_reported_with_its_first_line(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert hidden(clean(text).notes) == expected

    def test_a_note_is_not_a_problem_when_it_is_closed(self) -> None:
        assert clean("a [[n]] b").problems == ()


class TestUnclosedNotes:
    @pytest.mark.parametrize(
        ("text", "lines"),
        [
            ("[[open", [1]),
            ("text [[open", [1]),
            ("a\n[[open\n\nb", [2]),
            ("[[a\n\nb]]", [1]),
            ("[[a\n \nb]]", [1]),
            ("[[a\n\t\nb]]", [1]),
            ("[[a\n   \nb]]", [1]),
            ("[[a\n\N{NO-BREAK SPACE}\nb]]", [1]),
            ("[[a\n\f\nb]]", [1]),
            ("[[a\n\N{IDEOGRAPHIC SPACE}\nb]]", [1]),
            ("[[a\r\n\r\nb]]", [1]),
            ("[[a]", [1]),
            ("[[a\n\n[[b\n\n[[c", [1, 3, 5]),
            ("[[", [1]),
        ],
        ids=[
            "end of file",
            "mid-line",
            "followed by a blank line",
            "blank line inside",
            "a space on the blank line",
            "a tab on the blank line",
            "three spaces on the blank line",
            "a no-break space on the blank line",
            "a form feed on the blank line",
            "an ideographic space on the blank line",
            "windows blank line",
            "one closing bracket",
            "three in a row",
            "just the opener",
        ],
    )
    def test_a_note_that_a_blank_line_cuts_short_is_a_problem_on_its_first_line(
        self, text: str, lines: list[int]
    ) -> None:
        assert problem_lines(text) == lines

    @pytest.mark.parametrize(
        "text",
        ["[[open", "a\n[[a\n\nb]]\nc", "[[a]"],
        ids=["at the end", "in the middle", "one bracket"],
    )
    def test_an_unclosed_note_stays_in_the_text(self, text: str) -> None:
        assert [line.text for line in clean(text).lines] == text.split("\n")

    def test_the_paragraph_after_an_unclosed_note_is_still_read(self) -> None:
        cleaned = clean("[[open\n\nfine [[ok]]")

        assert (hidden(cleaned.notes), [(line.number, line.text) for line in cleaned.lines]) == (
            [(3, "ok")],
            [(1, "[[open"), (2, ""), (3, "fine ")],
        )

    def test_two_spaces_on_a_blank_line_keep_the_note_open(self) -> None:
        assert (clean("[[a\n  \nb]]").problems, kept("[[a\n  \nb]]")) == ((), [])


class TestBoneyards:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("a /* x */ b", [(1, "a  b")]),
            ("a\n/* old\n\ndraft */\nb", [(1, "a"), (5, "b")]),
            ("a /* x\ny */ b", [(1, "a  b")]),
            ("/**/", []),
            ("/* a */ /* b */", []),
            ("/* a */\n\n/* b */", [(2, "")]),
            ("a */ b", [(1, "a */ b")]),
            ("a * / b", [(1, "a * / b")]),
            ("x\n/*\n*/\ny", [(1, "x"), (4, "y")]),
            ("/* [[ */ ok", [(1, " ok")]),
        ],
        ids=[
            "inside a line",
            "across blocks",
            "across two lines",
            "empty",
            "two with a space between",
            "two with a blank line between",
            "closer without an opener",
            "separated slash and star",
            "empty lines inside",
            "hides an opener of a note",
        ],
    )
    def test_a_boneyard_is_cut_and_the_lines_keep_their_numbers(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert kept(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("a /* x */ b", [(1, "x")]),
            ("/* old\n\ndraft */", [(1, "old\n\ndraft")]),
            ("/**/", [(1, "")]),
            ("/* a */\n\n/* b */", [(1, "a"), (3, "b")]),
            ("a\n/*  spaced \n*/", [(2, "spaced")]),
            ("/* [[x]] */", [(1, "[[x]]")]),
            ("/* a /* b */", [(1, "a /* b")]),
        ],
        ids=[
            "inside a line",
            "across blocks",
            "empty",
            "two",
            "text is trimmed",
            "a note inside is not a note",
            "the first closer ends it",
        ],
    )
    def test_each_boneyard_is_reported_with_its_first_line(
        self, text: str, expected: list[tuple[int, str]]
    ) -> None:
        assert hidden(clean(text).boneyards) == expected

    def test_a_note_inside_a_boneyard_is_not_reported_as_a_note(self) -> None:
        assert clean("/* [[x]] */").notes == ()


class TestUnclosedBoneyards:
    def test_it_runs_to_the_end_of_the_file(self) -> None:
        cleaned = clean("a\n/* never closed\nb\nc")

        assert (
            [(line.number, line.text) for line in cleaned.lines],
            hidden(cleaned.boneyards),
            [p.line for p in cleaned.problems],
        ) == ([(1, "a")], [(2, "never closed\nb\nc")], [2])

    @pytest.mark.parametrize(
        ("text", "line"),
        [("/*", 1), ("a /*", 1), ("/*/", 1), ("a\n\n/* x", 3), ("/* a */ /* b", 1)],
        ids=["bare opener", "after text", "opener and slash", "later line", "second one unclosed"],
    )
    def test_an_opener_without_a_closer_is_a_problem(self, text: str, line: int) -> None:
        assert problem_lines(text) == [line]

    def test_the_text_before_the_opener_is_kept(self) -> None:
        assert kept("keep this /* and drop this") == [(1, "keep this ")]


class TestProblemText:
    def test_an_unclosed_note_says_where_and_what_was_found(self) -> None:
        assert clean("a\n[[open").problems == (
            Problem(
                2,
                "A note is opened and not closed before the next blank line.",
                'line 2 begins "[[open" and no closing ]] follows before the next blank line',
            ),
        )

    def test_an_unclosed_boneyard_says_where_and_what_was_found(self) -> None:
        assert clean("/* open").problems == (
            Problem(
                1,
                "A boneyard is opened and not closed to the end of the file.",
                'line 1 begins "/* open" and no closing */ follows to the end of the file',
            ),
        )

    def test_a_long_opening_is_clipped_to_sixty_characters(self) -> None:
        quote = clean("[[" + "x" * 100).problems[0].quote

        assert quote == (
            f'line 1 begins "[[{"x" * 55}..." and no closing ]] follows before the next blank line'
        )

    @pytest.mark.parametrize(
        ("text", "shown"),
        [
            ("[[a\nb", "[[a b"),
            ("[[a\x1bb", "[[a?b"),
            ("[[a\tb", "[[a b"),
            ("/* a\n\nb", "/* a b"),
        ],
        ids=["line break", "escape character", "tab", "boneyard over a blank line"],
    )
    def test_the_quoted_opening_is_one_printable_line(self, text: str, shown: str) -> None:
        assert f'begins "{shown}"' in clean(text).problems[0].quote

    def test_problems_are_in_the_order_of_the_file_not_of_the_kind(self) -> None:
        assert problem_lines("a\n[[n\n\n/* b") == [2, 4]


class TestLineNumbers:
    def test_a_cut_above_does_not_shift_what_is_below(self) -> None:
        cleaned = clean("/* a\nb\nc */\nx\n[[n]]\ny")

        assert (
            [(line.number, line.text) for line in cleaned.lines],
            hidden(cleaned.notes),
            hidden(cleaned.boneyards),
        ) == ([(4, "x"), (6, "y")], [(5, "n")], [(1, "a\nb\nc")])

    def test_a_note_after_a_boneyard_on_its_last_line_is_on_that_line(self) -> None:
        assert hidden(clean("/* c\nd */ [[n]]").notes) == [(2, "n")]

    def test_a_blank_line_that_was_there_stays_and_one_a_cut_made_goes(self) -> None:
        assert kept("a\n\n[[x]]\n\n/* y */\nb") == [(1, "a"), (2, ""), (4, ""), (6, "b")]

    def test_numbers_stay_right_over_many_cuts(self) -> None:
        cleaned = clean("line\n[[n]]\n" * 2000)

        assert [line.number for line in cleaned.lines] == list(range(1, 4000, 2))

    def test_a_line_joined_by_a_cut_keeps_the_number_of_its_first_part(self) -> None:
        assert kept("A [[x\ny]] B\nC\nD") == [(1, "A  B"), (3, "C"), (4, "D")]


class TestEndsBlock:
    @pytest.mark.parametrize(
        ("text", "ends"),
        [
            ("", True),
            (" ", True),
            ("   ", True),
            ("\t", True),
            (" \t ", True),
            ("\f", True),
            ("\N{NO-BREAK SPACE}", True),
            ("\N{IDEOGRAPHIC SPACE}", True),
            ("\N{NEXT LINE}", True),
            ("  ", False),
            (" x", False),
            ("x", False),
            (BOM, False),
            ("\N{ZERO WIDTH SPACE}", False),
        ],
    )
    def test_a_line_ends_a_block_when_it_holds_only_whitespace_but_not_exactly_two_spaces(
        self, text: str, ends: bool
    ) -> None:
        assert ends_block(text) is ends

    @pytest.mark.parametrize(
        "text",
        [
            "",
            " ",
            "  ",
            "   ",
            "\t",
            "\f",
            "\v",
            "\N{NO-BREAK SPACE}",
            "\N{IDEOGRAPHIC SPACE}",
            "\N{NEXT LINE}",
            "\N{LINE SEPARATOR}",
            "x",
            " x",
            BOM,
            "\N{ZERO WIDTH SPACE}",
        ],
    )
    def test_a_note_ends_at_exactly_the_lines_that_end_a_block(self, text: str) -> None:
        assert ends_block(text) is (problem_lines(f"[[a\n{text}\nb]]") == [1])

    @pytest.mark.parametrize(
        ("text", "type_name"), [(None, "NoneType"), (5, "int"), (b" ", "bytes"), ([" "], "list")]
    )
    def test_a_line_must_be_a_string(self, text: object, type_name: str) -> None:
        with pytest.raises(ValueError, match=f"a line must be a string, got {type_name}$"):
            ends_block(text)  # type: ignore[arg-type]


class TestAnyInput:
    @pytest.mark.parametrize("seed", range(60))
    def test_any_mix_of_markup_gives_ordered_lines_inside_the_file(self, seed: int) -> None:
        rng = random.Random(seed)
        text = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 40)))

        assert broken_promises(text) == []

    @pytest.mark.parametrize(
        ("text", "type_name"), [(None, "NoneType"), (5, "int"), (b"x", "bytes"), (["a"], "list")]
    )
    def test_text_must_be_a_string(self, text: object, type_name: str) -> None:
        with pytest.raises(ValueError, match=f"the script text must be a string, got {type_name}$"):
            clean(text)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "text",
        ["[[" * 20000, "/*" * 20000, "[[x\n\n" * 5000, "a\n  \n" * 5000, "\n" * 20000],
        ids=["openers", "boneyard openers", "unclosed notes", "two-space lines", "line breaks"],
    )
    def test_a_large_odd_text_is_cleaned_without_trouble(self, text: str) -> None:
        assert broken_promises(text) == []
