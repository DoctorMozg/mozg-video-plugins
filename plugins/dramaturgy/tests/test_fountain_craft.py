"""What the advisory checks share: the narration they search and the way a find is worded."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from dramakit.findings import FixKind
from dramakit.fountain import DEFAULT_SOURCE, Element, Kind, Row, Script
from dramakit.fountain_craft import (
    LEFT_QUOTES,
    RIGHT_QUOTES,
    Lexicon,
    action_paragraphs,
    caseless,
    found_terms,
    listed,
    narration,
    unquoted,
)
from dramakit.fountain_parser import parse

MakeScript = Callable[..., Script]

LEFT_CURLY = "\N{LEFT DOUBLE QUOTATION MARK}"
RIGHT_CURLY = "\N{RIGHT DOUBLE QUOTATION MARK}"
LEFT_ANGLE = "\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}"
RIGHT_ANGLE = "\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}"

WORD = re.compile(r"\bflash\b")
ISSUE_TEXT = {"what": "An action line flashes", "condition": "no line flashes", "fix": "Cut it."}


def lexicon(**changes: object) -> Lexicon:
    fields: dict[str, object] = {"pattern": WORD, **ISSUE_TEXT}
    return Lexicon(**{**fields, **changes})  # type: ignore[arg-type]


class TestActionParagraphs:
    def test_each_action_element_is_a_paragraph_of_rows_with_their_lines(self) -> None:
        script = parse("Mara waits.\nShe sits.\n\nJoe nods.")

        assert list(action_paragraphs(script)) == [
            (Row(1, "Mara waits."), Row(2, "She sits.")),
            (Row(4, "Joe nods."),),
        ]

    def test_only_action_is_taken(self) -> None:
        text = "INT. HALL - DAY\n\nMara waits.\n\nMARA\n(softly)\nHello.\n\nCUT TO:\n\n> THE END <"

        assert [p[0].text for p in action_paragraphs(parse(text))] == ["Mara waits."]

    def test_emphasis_marks_are_not_part_of_a_row(self) -> None:
        script = parse("*Mara* waits. **Now** she _sits_.")

        assert list(action_paragraphs(script)) == [(Row(1, "Mara waits. Now she sits."),)]

    def test_whitespace_in_a_row_is_folded_to_single_spaces(self) -> None:
        script = parse("  Mara\twaits   at the  pier.  ")

        assert list(action_paragraphs(script)) == [(Row(1, "Mara waits at the pier."),)]

    def test_a_row_of_marks_alone_is_dropped(self, make_script: MakeScript) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "Mara waits.\n***\n_"),))

        assert list(action_paragraphs(script)) == [(Row(0, "Mara waits."),)]

    def test_a_paragraph_of_marks_alone_is_dropped_whole(self, make_script: MakeScript) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "**\n__"),))

        assert list(action_paragraphs(script)) == []

    def test_a_script_made_by_code_has_rows_without_a_line(self, make_script: MakeScript) -> None:
        assert [row.line for p in action_paragraphs(make_script()) for row in p] == [0]

    def test_a_script_without_action_gives_nothing(self) -> None:
        assert list(action_paragraphs(Script())) == []


class TestNarration:
    @pytest.mark.parametrize(
        ("row", "left"),
        [
            ('Joe says "hello there" and waits.', "Joe says and waits."),
            (f"Joe says {LEFT_CURLY}hello{RIGHT_CURLY} and waits.", "Joe says and waits."),
            (f"Joe says {LEFT_ANGLE}hello{RIGHT_ANGLE} and waits.", "Joe says and waits."),
            ('A sign reads "OPEN" and "CLOSED" by turns.', "A sign reads and by turns."),
            ('Joe says "hello" "there".', "Joe says ."),
            ('Joe says "hello', 'Joe says "hello'),
            ('Joe says hello"', 'Joe says hello"'),
            ("Joe   says\thello.", "Joe says hello."),
            ('Joe leaves"hello"now.', "Joe leaves now."),
            (f"One {LEFT_CURLY}a {LEFT_CURLY}b{RIGHT_CURLY} two.", f"One {LEFT_CURLY}a two."),
            (
                f"One {LEFT_CURLY}a{RIGHT_CURLY} two{RIGHT_CURLY} three.",
                f"One two{RIGHT_CURLY} three.",
            ),
            ("Joe 'says' hello.", "Joe 'says' hello."),
        ],
    )
    def test_what_is_said_or_shown_in_quotes_is_left_out(self, row: str, left: str) -> None:
        assert [r.text for r in narration(parse(row))] == [left]

    @pytest.mark.parametrize("row", ['"Hello there."', f"{LEFT_CURLY}Hello{RIGHT_CURLY}", '""'])
    def test_a_row_that_is_only_a_quotation_is_dropped(self, row: str) -> None:
        assert list(narration(parse(f"Mara waits.\n{row}"))) == [Row(1, "Mara waits.")]

    def test_the_rows_keep_their_lines_across_paragraphs(self) -> None:
        script = parse('Mara waits.\n"Hello."\nShe sits.\n\nJoe nods.')

        assert list(narration(script)) == [
            Row(1, "Mara waits."),
            Row(3, "She sits."),
            Row(5, "Joe nods."),
        ]

    def test_a_quote_does_not_reach_over_a_closing_one(self) -> None:
        assert [r.text for r in narration(parse('One "a" two "b" three.'))] == ["One two three."]


class TestUnquoted:
    def test_what_stands_in_quotation_marks_is_left_out_and_the_rest_is_put_on_one_line(
        self,
    ) -> None:
        assert unquoted('Joe   says "hello there"\tand waits.') == "Joe says and waits."

    def test_a_text_that_is_only_a_quotation_leaves_nothing(self) -> None:
        assert unquoted('"Hello there."') == ""

    def test_a_text_without_quotation_marks_is_only_put_on_one_line(self) -> None:
        assert unquoted(" Joe \n waits. ") == "Joe waits."


class TestQuoteMarks:
    @pytest.mark.parametrize("mark", ['"', LEFT_CURLY, LEFT_ANGLE])
    def test_an_opening_mark_is_listed(self, mark: str) -> None:
        assert mark in LEFT_QUOTES

    @pytest.mark.parametrize("mark", ['"', RIGHT_CURLY, RIGHT_ANGLE])
    def test_a_closing_mark_is_listed(self, mark: str) -> None:
        assert mark in RIGHT_QUOTES

    def test_the_marks_are_these_and_no_others(self) -> None:
        assert (set(LEFT_QUOTES), set(RIGHT_QUOTES)) == (
            {'"', LEFT_CURLY, LEFT_ANGLE},
            {'"', RIGHT_CURLY, RIGHT_ANGLE},
        )


class TestCaseless:
    @pytest.mark.parametrize("text", ["ab", "AB", "aB", "Ab"])
    def test_a_group_matches_in_any_case(self, text: str) -> None:
        assert re.fullmatch(caseless("ab"), text)

    def test_alternatives_are_joined(self) -> None:
        assert [bool(re.fullmatch(caseless("a", "b"), t)) for t in ("A", "B", "C", "")] == [
            True,
            True,
            False,
            False,
        ]

    def test_the_flag_stays_inside_the_group(self) -> None:
        pattern = re.compile(caseless("a") + "b")

        assert [bool(pattern.fullmatch(t)) for t in ("Ab", "ab", "AB", "aB")] == [
            True,
            True,
            False,
            False,
        ]


class TestFoundTerms:
    def test_every_match_is_given_once_in_order_of_first_appearance(self) -> None:
        pattern = re.compile(r"[a-z]+")

        assert found_terms(pattern, "pan tilt pan zoom tilt") == ["pan", "tilt", "zoom"]

    def test_a_term_is_given_as_first_written_though_the_case_differs(self) -> None:
        pattern = re.compile("zoom", re.IGNORECASE)

        assert found_terms(pattern, "Zoom, ZOOM and zoom") == ["Zoom"]

    def test_whitespace_inside_a_match_is_folded(self) -> None:
        pattern = re.compile(r"close\s+up")

        assert found_terms(pattern, "close  up, close\tup, close\n up") == ["close up"]

    def test_nothing_found_is_an_empty_list(self) -> None:
        assert found_terms(re.compile("zoom"), "Mara waits.") == []


class TestListed:
    @pytest.mark.parametrize(
        ("terms", "text"),
        [
            ([], ""),
            (["a"], '"a"'),
            (["a", "b"], '"a", "b"'),
            (["a", "b", "c", "d"], '"a", "b", "c", "d"'),
            (["a", "b", "c", "d", "e"], '"a", "b", "c", "d" and 1 more'),
            (list("abcdefghi"), '"a", "b", "c", "d" and 5 more'),
        ],
    )
    def test_the_first_terms_are_quoted_and_the_rest_counted(
        self, terms: list[str], text: str
    ) -> None:
        assert listed(terms) == text


class TestLexicon:
    @pytest.mark.parametrize("pattern", ["flash", None, b"flash", 3])
    def test_a_pattern_that_is_not_compiled_is_refused(self, pattern: object) -> None:
        with pytest.raises(ValueError, match="must be compiled"):
            lexicon(pattern=pattern)

    @pytest.mark.parametrize("field", ["what", "condition", "fix"])
    @pytest.mark.parametrize("value", ["", "  ", None, 3])
    def test_text_that_is_missing_is_refused(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"the {field} of a lexicon"):
            lexicon(**{field: value})

    def test_a_row_with_a_word_of_the_lexicon_is_an_issue_with_all_its_parts(self) -> None:
        script = parse("Mara waits.\n\nA lamp flash lights her.", "pier.fountain")

        [issue] = lexicon().issues(script)

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "pier.fountain:3",
            'An action line flashes: "flash"',
            "pier.fountain: no line flashes",
            FixKind.CREATIVE,
            "Cut it.",
        )

    def test_a_row_is_one_issue_however_many_words_it_holds(self) -> None:
        script = parse("A flash, then a glare, then a flash again.")

        issues = lexicon(pattern=re.compile("flash|glare")).issues(script)

        assert [i.message for i in issues] == ['An action line flashes: "flash", "glare"']

    def test_each_row_of_a_paragraph_is_its_own_issue(self) -> None:
        script = parse("A flash.\nNothing here.\nAnother flash.")

        assert [i.path for i in lexicon().issues(script)] == [
            f"{DEFAULT_SOURCE}:1",
            f"{DEFAULT_SOURCE}:3",
        ]

    def test_words_in_quotes_and_in_other_elements_are_not_narration(self) -> None:
        text = 'Mara waits. "A flash!" Joe says.\n\nMARA\nA flash.\n\nINT. FLASH - DAY\n\nCUT TO:'

        assert lexicon().issues(parse(text)) == []

    def test_a_script_without_a_word_of_the_lexicon_has_no_issue(self) -> None:
        assert lexicon().issues(parse("Mara waits.")) == []

    def test_a_script_made_by_code_is_placed_by_its_file_alone(
        self, make_script: MakeScript
    ) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "A flash."),), source="made.fountain")

        assert [i.path for i in lexicon().issues(script)] == ["made.fountain"]
