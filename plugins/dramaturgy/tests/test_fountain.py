"""The Fountain data model: what an element, a title entry and a script accept and give back."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import pytest
from dramakit.fountain import (
    DEFAULT_SOURCE,
    DIALOGUE_PARTS,
    NOT_PRINTED,
    PARAGRAPHS,
    SCENE_NUMBER,
    Element,
    Hidden,
    Kind,
    Problem,
    Row,
    Script,
    TitleEntry,
)

MakeElement = Callable[..., Element]
MakeScript = Callable[..., Script]

SINGLE_LINE = [
    Kind.SCENE_HEADING,
    Kind.CHARACTER,
    Kind.PARENTHETICAL,
    Kind.TRANSITION,
    Kind.CENTERED,
    Kind.SECTION,
    Kind.SYNOPSIS,
]


class TestKinds:
    def test_a_kind_is_one_line_unless_it_is_a_paragraph(self) -> None:
        assert {Kind.ACTION, Kind.DIALOGUE, Kind.LYRICS} == PARAGRAPHS

    def test_sections_and_synopses_are_not_printed(self) -> None:
        assert {Kind.SECTION, Kind.SYNOPSIS} == NOT_PRINTED

    def test_a_dialogue_block_is_made_of_text_notes_on_delivery_and_lyrics(self) -> None:
        assert {Kind.DIALOGUE, Kind.PARENTHETICAL, Kind.LYRICS} == DIALOGUE_PARTS

    def test_every_kind_is_either_a_paragraph_or_one_line_or_a_page_break(self) -> None:
        assert set(Kind) == PARAGRAPHS | set(SINGLE_LINE) | {Kind.PAGE_BREAK}


class TestSceneNumberPattern:
    @pytest.mark.parametrize("number", ["1", "12A", "A-3", "2.1", "\N{CYRILLIC SMALL LETTER A}7"])
    def test_letters_digits_dashes_and_periods_are_a_number(self, number: str) -> None:
        assert SCENE_NUMBER.fullmatch(number)

    @pytest.mark.parametrize("number", ["", "1 2", "a_b", "#1", "1#", "1/2"])
    def test_anything_else_is_not(self, number: str) -> None:
        assert SCENE_NUMBER.fullmatch(number) is None


class TestElementAccepts:
    @pytest.mark.parametrize(
        ("kind", "text"),
        [
            (Kind.SCENE_HEADING, "INT. KITCHEN - DAY"),
            (Kind.ACTION, "Mist lies on flat water.\nNothing else moves."),
            (Kind.CHARACTER, "MARA"),
            (Kind.CHARACTER, "Mara"),
            (Kind.CHARACTER, "\N{CYRILLIC CAPITAL LETTER EM}\N{CYRILLIC CAPITAL LETTER A}"),
            (Kind.PARENTHETICAL, "beat"),
            (Kind.DIALOGUE, "You came back."),
            (Kind.DIALOGUE, "First paragraph.\n\nSecond paragraph."),
            (Kind.LYRICS, "La la\nLa la la"),
            (Kind.TRANSITION, "CUT TO:"),
            (Kind.CENTERED, "THE END"),
            (Kind.PAGE_BREAK, ""),
            (Kind.SYNOPSIS, "Mara returns."),
        ],
    )
    def test_each_kind_takes_text_of_its_shape(self, kind: Kind, text: str) -> None:
        assert Element(kind, text).text == text

    def test_a_section_needs_a_level(self) -> None:
        assert Element(Kind.SECTION, "Act one", level=2).level == 2

    def test_a_character_may_carry_an_extension_and_a_dual_mark(
        self, make_element: MakeElement
    ) -> None:
        element = make_element(kind=Kind.CHARACTER, text="MARA", extension="(V.O.)", dual=True)

        assert (element.extension, element.dual) == ("(V.O.)", True)

    def test_an_extension_may_hold_more_than_one_group(self, make_element: MakeElement) -> None:
        element = make_element(kind=Kind.CHARACTER, text="MARA", extension="(V.O.) (CONT'D)")

        assert element.extension == "(V.O.) (CONT'D)"

    @pytest.mark.parametrize("number", ["12", "1A", "2.3-b", "A", "\N{CYRILLIC SMALL LETTER A}1"])
    def test_a_scene_heading_may_carry_a_number(
        self, make_element: MakeElement, number: str
    ) -> None:
        element = make_element(kind=Kind.SCENE_HEADING, text="INT. HALL", scene_number=number)

        assert element.scene_number == number

    def test_the_lines_are_kept_as_a_tuple(self, make_element: MakeElement) -> None:
        element = make_element(text="a\nb", lines=[4, 6])

        assert element.lines == (4, 6)

    def test_an_element_is_frozen(self, make_element: MakeElement) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            make_element().text = "other"  # type: ignore[misc]


class TestElementRefuses:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"kind": "action"}, "the kind of an element must be a Kind"),
            ({"text": None}, "must be a string"),
            ({"text": 7}, "must be a string"),
            ({"text": ""}, "needs text"),
            ({"text": "   "}, "needs text"),
            ({"text": "a\n\nb"}, "has no blank line"),
            ({"text": "a\n \nb"}, "has no blank line"),
            ({"kind": Kind.LYRICS, "text": "a\n\nb"}, "has no blank line"),
            ({"kind": Kind.DIALOGUE, "text": "\nsaid"}, "neither begins nor ends"),
            ({"kind": Kind.DIALOGUE, "text": "said\n"}, "neither begins nor ends"),
            ({"kind": Kind.PAGE_BREAK, "text": "==="}, "a page break has no text"),
            ({"kind": Kind.CHARACTER, "text": "A\nB"}, "is a single line"),
            ({"kind": Kind.CHARACTER, "text": "MARA (V.O.)"}, "no brackets or outer spaces"),
            ({"kind": Kind.CHARACTER, "text": "(MARA"}, "no brackets or outer spaces"),
            ({"kind": Kind.CHARACTER, "text": "MARA)"}, "no brackets or outer spaces"),
            ({"kind": Kind.CHARACTER, "text": " MARA"}, "no brackets or outer spaces"),
            ({"kind": Kind.CHARACTER, "text": "MARA "}, "no brackets or outer spaces"),
            ({"kind": Kind.CHARACTER, "text": "MARA^"}, r"does not end with \^"),
            (
                {"kind": Kind.CHARACTER, "text": "MARA", "extension": "V.O."},
                "extension is in brackets",
            ),
            (
                {"kind": Kind.CHARACTER, "text": "MARA", "extension": "(V.O."},
                "extension is in brackets",
            ),
            (
                {"kind": Kind.CHARACTER, "text": "MARA", "extension": "V.O.)"},
                "extension is in brackets",
            ),
            (
                {"kind": Kind.CHARACTER, "text": "MARA", "extension": "(V\n.O.)"},
                "extension is in brackets",
            ),
            ({"extension": "(V.O.)"}, "only a character has an extension"),
            ({"dual": True}, "only a character has an extension or a dual mark"),
            ({"scene_number": "1"}, "only a scene heading has a scene number"),
            ({"kind": Kind.SCENE_HEADING, "scene_number": ""}, "a scene number is letters"),
            ({"kind": Kind.SCENE_HEADING, "scene_number": "1 2"}, "a scene number is letters"),
            ({"kind": Kind.SCENE_HEADING, "scene_number": "a_b"}, "a scene number is letters"),
            ({"kind": Kind.SCENE_HEADING, "scene_number": "#1"}, "a scene number is letters"),
            (
                {"kind": Kind.SECTION, "level": 0},
                "level of a section must be a whole number, 1 or more",
            ),
            ({"level": 1}, "only a section has a level"),
            ({"text": "a\nb", "lines": (1,)}, "cannot come from 1 line number"),
            ({"lines": (1, 2)}, "cannot come from 2 line number"),
            ({"lines": (0,)}, "line number of an element must be a whole number, 1 or more"),
            ({"lines": (True,)}, "line number of an element must be a whole number"),
        ],
    )
    def test_an_element_that_cannot_exist_in_a_script_is_refused(
        self, make_element: MakeElement, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            make_element(**changes)

    @pytest.mark.parametrize("kind", SINGLE_LINE)
    def test_a_single_line_kind_refuses_a_second_line(self, kind: Kind) -> None:
        extra = {"level": 1} if kind is Kind.SECTION else {}

        with pytest.raises(ValueError, match="is a single line"):
            Element(kind, "first\nsecond", **extra)  # type: ignore[arg-type]


class TestLineNumbers:
    def test_the_line_of_an_element_is_its_first_line(self, make_element: MakeElement) -> None:
        assert make_element(text="a\nb", lines=(4, 6)).line == 4

    def test_an_element_made_by_code_has_no_line(self, make_element: MakeElement) -> None:
        assert make_element().line == 0

    @pytest.mark.parametrize(("index", "expected"), [(0, 4), (1, 6), (2, 0), (-1, 0)])
    def test_each_line_of_the_text_has_its_own_number(
        self, make_element: MakeElement, index: int, expected: int
    ) -> None:
        assert make_element(text="a\nb", lines=(4, 6)).line_of(index) == expected

    def test_a_page_break_is_one_line(self) -> None:
        assert Element(Kind.PAGE_BREAK, "", lines=(9,)).line == 9


class TestRows:
    @pytest.mark.parametrize(
        ("changes", "rows"),
        [
            ({"text": "one"}, [Row(0, "one")]),
            ({"text": "one", "lines": (7,)}, [Row(7, "one")]),
            ({"text": "a\nb", "lines": (4, 6)}, [Row(4, "a"), Row(6, "b")]),
            ({"text": "a\nb"}, [Row(0, "a"), Row(0, "b")]),
            (
                {"text": "a\n  \nb", "kind": Kind.DIALOGUE, "lines": (1, 2, 3)},
                [Row(1, "a"), Row(2, "  "), Row(3, "b")],
            ),
        ],
    )
    def test_an_element_gives_each_line_of_its_text_with_its_line_in_the_file(
        self, make_element: MakeElement, changes: dict[str, object], rows: list[Row]
    ) -> None:
        assert list(make_element(**changes).rows()) == rows

    def test_a_page_break_gives_one_empty_row(self) -> None:
        assert list(Element(Kind.PAGE_BREAK, "", lines=(9,)).rows()) == [Row(9, "")]

    def test_a_row_is_read_by_name(self) -> None:
        row = Row(3, "text")

        assert (row.line, row.text) == (3, "text")


class TestScriptWhere:
    @pytest.mark.parametrize(
        ("source", "line", "place"),
        [
            (DEFAULT_SOURCE, 12, "script.fountain:12"),
            (DEFAULT_SOURCE, 1, "script.fountain:1"),
            ("scripts/harbour.fountain", 7, "scripts/harbour.fountain:7"),
            (DEFAULT_SOURCE, 0, "script.fountain"),
            ("scripts/harbour.fountain", 0, "scripts/harbour.fountain"),
        ],
    )
    def test_a_line_is_placed_in_its_file_and_line_zero_by_the_file_alone(
        self, source: str, line: int, place: str
    ) -> None:
        assert Script(source=source).where(line) == place

    @pytest.mark.parametrize("line", [-1, 1.5, "3", None, True])
    def test_a_line_that_cannot_exist_is_refused(self, line: object) -> None:
        with pytest.raises(ValueError, match="the line to place must be a whole number"):
            Script().where(line)  # type: ignore[arg-type]


class TestScriptRows:
    @pytest.fixture
    def script(self, make_element: MakeElement) -> Script:
        return Script(
            elements=(
                make_element(kind=Kind.SCENE_HEADING, text="INT. HALL", lines=(1,)),
                make_element(text="Mara waits.\nShe looks up.", lines=(3, 4)),
                make_element(kind=Kind.CHARACTER, text="MARA", lines=(6,)),
                make_element(kind=Kind.DIALOGUE, text="Hello.", lines=(7,)),
                make_element(text="Rain.", lines=(9,)),
            )
        )

    def test_without_a_kind_every_row_comes_in_order(self, script: Script) -> None:
        assert [row.line for row in script.rows()] == [1, 3, 4, 6, 7, 9]

    def test_one_kind_keeps_only_its_rows(self, script: Script) -> None:
        assert [row.text for row in script.rows(Kind.ACTION)] == [
            "Mara waits.",
            "She looks up.",
            "Rain.",
        ]

    def test_two_kinds_keep_the_rows_of_both_in_script_order(self, script: Script) -> None:
        rows = script.rows(Kind.DIALOGUE, Kind.SCENE_HEADING)

        assert [row.text for row in rows] == ["INT. HALL", "Hello."]

    def test_a_kind_the_script_lacks_gives_nothing(self, script: Script) -> None:
        assert list(script.rows(Kind.TRANSITION)) == []

    def test_an_empty_script_gives_nothing(self) -> None:
        assert list(Script().rows()) == []


class TestTitleEntry:
    def test_an_entry_holds_a_key_a_value_and_where_it_is(self) -> None:
        entry = TitleEntry("Draft date", "2026-10-24", 3)

        assert (entry.key, entry.value, entry.line) == ("Draft date", "2026-10-24", 3)

    def test_a_value_may_be_empty_or_run_over_lines(self) -> None:
        assert [TitleEntry("Title", "").value, TitleEntry("Contact", "a\nb").value] == ["", "a\nb"]

    @pytest.mark.parametrize(
        ("key", "value", "line", "message"),
        [
            ("", "x", 0, "the key of a title page entry must be a non-empty text"),
            ("  ", "x", 0, "the key of a title page entry must be a non-empty text"),
            ("Ti:tle", "x", 0, "one line without a colon"),
            ("Ti\ntle", "x", 0, "one line without a colon"),
            ("Title", None, 0, "must be a string"),
            ("Title", "x", -1, "line of a title page entry must be a whole number"),
        ],
    )
    def test_a_malformed_entry_is_refused(
        self, key: str, value: object, line: int, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            TitleEntry(key, value, line)  # type: ignore[arg-type]


class TestHiddenAndProblem:
    def test_hidden_text_knows_its_line(self) -> None:
        assert Hidden(4, "make it louder").line == 4

    @pytest.mark.parametrize("line", [0, -1, True, 1.5])
    def test_hidden_text_sits_on_a_real_line(self, line: object) -> None:
        with pytest.raises(
            ValueError, match="line of hidden text must be a whole number, 1 or more"
        ):
            Hidden(line, "x")  # type: ignore[arg-type]

    def test_hidden_text_is_text(self) -> None:
        with pytest.raises(ValueError, match="hidden text must be a string"):
            Hidden(1, None)  # type: ignore[arg-type]

    def test_a_problem_may_concern_the_whole_file(self) -> None:
        assert Problem(0, "The script has no text.", "the file holds nothing").line == 0

    @pytest.mark.parametrize(
        ("line", "message", "quote", "complaint"),
        [
            (-1, "m", "q", "line of a problem must be a whole number"),
            (1, "", "q", "message of a problem must be a non-empty text"),
            (1, "m", " ", "quote of a problem must be a non-empty text"),
        ],
    )
    def test_a_problem_says_what_where_and_what_was_found(
        self, line: int, message: str, quote: str, complaint: str
    ) -> None:
        with pytest.raises(ValueError, match=complaint):
            Problem(line, message, quote)


class TestScript:
    def test_an_empty_script_is_valid_and_named_by_default(self) -> None:
        script = Script()

        assert (script.elements, script.title_page, script.words, script.body_words) == (
            (),
            (),
            0,
            0,
        )
        assert script.source == DEFAULT_SOURCE

    def test_lists_become_tuples(self, make_element: MakeElement) -> None:
        script = Script(
            elements=[make_element()],  # type: ignore[arg-type]
            title_page=[TitleEntry("Title", "x")],  # type: ignore[arg-type]
            notes=[Hidden(1, "n")],  # type: ignore[arg-type]
            boneyards=[Hidden(2, "b")],  # type: ignore[arg-type]
            problems=[Problem(0, "m", "q")],  # type: ignore[arg-type]
        )

        assert [
            type(part)
            for part in (
                script.elements,
                script.title_page,
                script.notes,
                script.boneyards,
                script.problems,
            )
        ] == [tuple] * 5

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"words": -1}, "word count of a script must be a whole number"),
            ({"words": 1.5}, "word count of a script must be a whole number"),
            ({"body_words": -1}, "word count of a script body must be a whole number"),
            ({"body_words": 1.5}, "word count of a script body must be a whole number"),
            ({"source": ""}, "source of a script must be a non-empty text"),
        ],
    )
    def test_a_script_refuses_a_bad_count_or_source(
        self, make_script: MakeScript, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            make_script(**changes)

    def test_scenes_are_the_headings_in_order(self, make_element: MakeElement) -> None:
        first = make_element(kind=Kind.SCENE_HEADING, text="INT. HALL - DAY")
        second = make_element(kind=Kind.SCENE_HEADING, text="EXT. PIER - DAWN")
        script = Script(elements=(first, make_element(), second))

        assert script.scenes == (first, second)

    def test_speakers_are_distinct_names_in_order_of_first_appearance(
        self, make_element: MakeElement
    ) -> None:
        cues = [
            make_element(kind=Kind.CHARACTER, text=name)
            for name in ("MARA", "JOE", "MARA", "Joe", "Ann")
        ]

        assert Script(elements=tuple(cues)).speakers == ("MARA", "JOE", "Ann")

    def test_a_dialogue_text_is_not_a_speaker(self, make_element: MakeElement) -> None:
        script = Script(elements=(make_element(kind=Kind.DIALOGUE, text="MARA"),))

        assert script.speakers == ()

    @pytest.mark.parametrize(
        ("kinds", "empty"),
        [
            ((), True),
            ((Kind.SECTION, Kind.SYNOPSIS), True),
            ((Kind.SECTION, Kind.ACTION), False),
            ((Kind.PAGE_BREAK,), False),
            ((Kind.SYNOPSIS, Kind.SCENE_HEADING), False),
        ],
    )
    def test_a_script_is_empty_when_nothing_would_be_printed(
        self, kinds: tuple[Kind, ...], empty: bool
    ) -> None:
        elements = tuple(
            Element(
                kind, "" if kind is Kind.PAGE_BREAK else "x", level=1 if kind is Kind.SECTION else 0
            )
            for kind in kinds
        )

        assert Script(elements=elements).is_empty is empty

    def test_a_title_page_alone_prints_nothing(self) -> None:
        assert Script(title_page=(TitleEntry("Title", "x"),)).is_empty is True
