"""Reading Fountain text into elements: what each construct becomes, and what stays action."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.fountain import DEFAULT_SOURCE, DIALOGUE_PARTS, Element, Kind, Script
from dramakit.fountain_parser import parse

ZHE = "\N{CYRILLIC CAPITAL LETTER ZHE}"
BOM = "\N{ZERO WIDTH NO-BREAK SPACE}"
Json = dict[str, object]


def kinds(text: str) -> list[tuple[str, str]]:
    return [(element.kind.value, element.text) for element in parse(text).elements]


def numbered(text: str) -> list[tuple[str, tuple[int, ...]]]:
    return [(element.kind.value, element.lines) for element in parse(text).elements]


def only(text: str) -> Element:
    elements = parse(text).elements
    assert len(elements) == 1
    return elements[0]


def promises_broken(text: str) -> list[str]:
    """What every parsed script must keep true, whatever the text was."""
    script = parse(text)
    line_count = len(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    numbers = [number for element in script.elements for number in element.lines]
    found = []
    if numbers != sorted(set(numbers)):
        found.append(f"line numbers do not increase: {numbers}")
    if any(not 1 <= number <= line_count for number in numbers):
        found.append(f"a line number is outside 1..{line_count}")
    found += _stray_dialogue(script)
    return found


def _stray_dialogue(script: Script) -> list[str]:
    found = []
    inside = False
    for element in script.elements:
        if element.kind is Kind.CHARACTER:
            inside = True
        elif element.kind not in DIALOGUE_PARTS:
            inside = False
        elif not inside and element.kind is not Kind.LYRICS:
            found.append(f"{element.kind.value} {element.text!r} has no character before it")
    return found


class TestSceneHeadings:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("INT. KITCHEN - DAY", [("scene_heading", "INT. KITCHEN - DAY")]),
            (
                "INT. KITCHEN - DAY\n\nMara pours coffee.",
                [("scene_heading", "INT. KITCHEN - DAY"), ("action", "Mara pours coffee.")],
            ),
            (
                "INT. KITCHEN - DAY\nMara pours coffee.",
                [("scene_heading", "INT. KITCHEN - DAY"), ("action", "Mara pours coffee.")],
            ),
            ("Mara waits.\nINT. HALL - DAY", [("action", "Mara waits.\nINT. HALL - DAY")]),
            (
                "INT. HALL\nMARA\nHello",
                [("scene_heading", "INT. HALL"), ("character", "MARA"), ("dialogue", "Hello")],
            ),
            (".KITCHEN", [("scene_heading", "KITCHEN")]),
            (f"{ZHE}{ZHE}. {ZHE}", [("action", f"{ZHE}{ZHE}. {ZHE}")]),
            (f".{ZHE}{ZHE}. {ZHE}", [("scene_heading", f"{ZHE}{ZHE}. {ZHE}")]),
            ("int. hall - day", [("scene_heading", "int. hall - day")]),
            ("EXT. A\nINT. B", [("scene_heading", "EXT. A"), ("scene_heading", "INT. B")]),
        ],
        ids=[
            "alone",
            "action after a blank line",
            "action directly under",
            "a heading directly under action is action",
            "a cue directly under",
            "forced",
            "another alphabet is action",
            "another alphabet forced",
            "lower case",
            "two in a row",
        ],
    )
    def test_a_heading_is_recognised_where_a_block_starts(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        assert kinds(text) == expected

    def test_a_number_between_hashes_is_the_scene_number_and_not_the_text(self) -> None:
        heading = only("INT. HALL - DAY #12A#")

        assert (heading.text, heading.scene_number) == ("INT. HALL - DAY", "12A")

    def test_a_heading_without_a_number_has_none(self) -> None:
        assert only("INT. HALL - DAY").scene_number is None

    def test_scenes_are_the_headings_of_the_script(self) -> None:
        script = parse("INT. A\n\nx\n\nEXT. B\n\ny")

        assert [scene.text for scene in script.scenes] == ["INT. A", "EXT. B"]


class TestAction:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Mara waits.", [("action", "Mara waits.")]),
            ("Mara waits.\nThe kettle sings.", [("action", "Mara waits.\nThe kettle sings.")]),
            (
                "Mara waits.\n\nThe kettle sings.",
                [("action", "Mara waits."), ("action", "The kettle sings.")],
            ),
            (
                "Mara waits.\n  \nThe kettle sings.",
                [("action", "Mara waits."), ("action", "The kettle sings.")],
            ),
            ("\tMara waits.", [("action", "    Mara waits.")]),
            ("  Mara waits.   ", [("action", "  Mara waits.")]),
            ("a\tb", [("action", "a    b")]),
            ("!INT. HALL", [("action", "INT. HALL")]),
            ("!MARA\nHello", [("action", "MARA\nHello")]),
            ("!CUT TO:", [("action", "CUT TO:")]),
            ("!  indented", [("action", "  indented")]),
            ("!", []),
            ("a\n!b", [("action", "a\n!b")]),
            ("!\nMara waits.", [("action", "Mara waits.")]),
            ("Mara waits.\nSHE SPEAKS\nHello", [("action", "Mara waits.\nSHE SPEAKS\nHello")]),
            ("THE END", [("action", "THE END")]),
            (
                "Mara waits.\n# not a section\n= nor this",
                [("action", "Mara waits.\n# not a section\n= nor this")],
            ),
            (f"{ZHE}{ZHE.lower()} waits.", [("action", f"{ZHE}{ZHE.lower()} waits.")]),
            ("...and then", [("action", "...and then")]),
            ("INT.", [("action", "INT.")]),
            ("Mara: hello", [("action", "Mara: hello")]),
        ],
        ids=[
            "one line",
            "two lines are one paragraph",
            "a blank line splits paragraphs",
            "two spaces split paragraphs too",
            "tab becomes four spaces",
            "leading spaces stay and trailing go",
            "tab inside",
            "forced keeps a heading as action",
            "forced keeps a cue as action",
            "forced keeps a transition as action",
            "forced keeps indentation",
            "a lone exclamation mark is nothing",
            "an exclamation mark inside a paragraph",
            "an exclamation mark line then action",
            "a cue-like line inside a paragraph",
            "a shouted line alone",
            "markers inside a paragraph",
            "another alphabet",
            "an ellipsis",
            "a prefix with nothing after it",
            "a speaker label with a colon",
        ],
    )
    def test_anything_else_is_action_with_its_lines_kept_together(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        assert kinds(text) == expected

    def test_every_line_of_a_paragraph_keeps_its_own_number(self) -> None:
        assert numbered("x\n\na\nb\nc") == [("action", (1,)), ("action", (3, 4, 5))]

    def test_a_forced_first_line_leaves_the_numbers_of_the_rest_alone(self) -> None:
        assert numbered("!a\nb") == [("action", (1, 2))]

    def test_a_dropped_forced_line_leaves_the_number_of_the_rest(self) -> None:
        assert numbered("!\nb") == [("action", (2,))]


class TestDialogue:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("MARA\nHello.", [("character", "MARA"), ("dialogue", "Hello.")]),
            (
                "MARA\nHello.\nAgain.",
                [("character", "MARA"), ("dialogue", "Hello.\nAgain.")],
            ),
            (
                "MARA\n(quietly)\nHello.",
                [("character", "MARA"), ("parenthetical", "quietly"), ("dialogue", "Hello.")],
            ),
            (
                "MARA\nHello.\n(beat)\nAgain.",
                [
                    ("character", "MARA"),
                    ("dialogue", "Hello."),
                    ("parenthetical", "beat"),
                    ("dialogue", "Again."),
                ],
            ),
            (
                "MARA\n(a)\n(b)",
                [("character", "MARA"), ("parenthetical", "a"), ("parenthetical", "b")],
            ),
            ("MARA\n(beat)", [("character", "MARA"), ("parenthetical", "beat")]),
            (
                "MARA\nHello.\n  \nAgain.",
                [("character", "MARA"), ("dialogue", "Hello.\n\nAgain.")],
            ),
            (
                "MARA\nHello.\n  \n  \nAgain.",
                [("character", "MARA"), ("dialogue", "Hello.\n\n\nAgain.")],
            ),
            ("MARA\nHello.\n  ", [("character", "MARA"), ("dialogue", "Hello.")]),
            ("MARA\n  \nHello.", [("character", "MARA"), ("dialogue", "Hello.")]),
            ("MARA\n   indented.", [("character", "MARA"), ("dialogue", "indented.")]),
            (
                "MARA\nINT. HALL\n# x\n> THE END <",
                [("character", "MARA"), ("dialogue", "INT. HALL\n# x\n> THE END <")],
            ),
            (
                "MARA\nHello.\n\nThere.",
                [("character", "MARA"), ("dialogue", "Hello."), ("action", "There.")],
            ),
            (
                "MARA\n~la la\n~lo lo",
                [("character", "MARA"), ("lyrics", "la la\nlo lo")],
            ),
            (
                "MARA\nHello.\n~la la\nBye.",
                [
                    ("character", "MARA"),
                    ("dialogue", "Hello."),
                    ("lyrics", "la la"),
                    ("dialogue", "Bye."),
                ],
            ),
            ("MARA\n~\nHello.", [("character", "MARA"), ("dialogue", "Hello.")]),
            ("@CUT TO:\nHi", [("character", "CUT TO:"), ("dialogue", "Hi")]),
            ("MARA\nHello.\n~\nBye.", [("character", "MARA"), ("dialogue", "Hello.\nBye.")]),
            ("MARA\n~la\n  \n~lo", [("character", "MARA"), ("lyrics", "la"), ("lyrics", "lo")]),
            ("MARA\n()", [("character", "MARA"), ("dialogue", "()")]),
        ],
        ids=[
            "one line",
            "two lines",
            "delivery first",
            "delivery in the middle",
            "two deliveries",
            "delivery alone",
            "two spaces keep one speech",
            "two lines of two spaces",
            "two spaces at the end are dropped",
            "two spaces at the start are dropped",
            "indentation is dropped",
            "lines that look like other elements are speech",
            "a blank line ends the speech",
            "sung lines",
            "sung between speech",
            "a lone tilde",
            "a forced cue that ends in TO:",
            "a lone tilde between spoken lines",
            "a line of two spaces ends a song",
            "empty brackets are speech",
        ],
    )
    def test_the_lines_under_a_cue_are_its_speech(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        assert kinds(text) == expected

    @pytest.mark.parametrize(
        ("text", "name", "extension", "dual"),
        [
            ("MARA\nHi", "MARA", None, False),
            ("MARA (V.O.)\nHi", "MARA", "(V.O.)", False),
            ("MARA (V.O.) (CONT'D)\nHi", "MARA", "(V.O.) (CONT'D)", False),
            ("MARA ^\nHi", "MARA", None, True),
            ("MARA (O.S.)^\nHi", "MARA", "(O.S.)", True),
            ("@McCLANE\nHi", "McCLANE", None, False),
            ("@mara (V.O.)\nHi", "mara", "(V.O.)", False),
            (f"{ZHE}{ZHE}\nHi", f"{ZHE}{ZHE}", None, False),
            ("MR. SMITH\nHi", "MR. SMITH", None, False),
        ],
    )
    def test_a_cue_carries_its_name_extension_and_dual_mark(
        self, text: str, name: str, extension: str | None, dual: bool
    ) -> None:
        script = parse(text if not dual else f"X\nHi\n\n{text}")
        cue = next(e for e in script.elements if e.kind is Kind.CHARACTER and e.text == name)

        assert (cue.extension, cue.dual) == (extension, dual)

    @pytest.mark.parametrize(
        "text",
        [
            "MARA",
            "MARA\n",
            "MARA\n  ",
            "MARA\n~",
            "MARA:\nHello",
            "Mara\nHello",
            "MARA says\nHello",
            "STOP!\nHello",
            "@\nHello",
            "23\nHello",
        ],
    )
    def test_a_cue_needs_speech_and_a_proper_name(self, text: str) -> None:
        assert Kind.CHARACTER not in [e.kind for e in parse(text).elements]

    def test_the_speakers_of_a_script_are_its_distinct_cue_names(self) -> None:
        script = parse("MARA\nHi\n\nJOE (V.O.)\nHo\n\nmara is not a cue\n\nMARA\nBye")

        assert script.speakers == ("MARA", "JOE")

    def test_every_line_of_a_speech_keeps_its_own_number(self) -> None:
        assert numbered("MARA\n(beat)\nHello.\n  \nAgain.\n~la") == [
            ("character", (1,)),
            ("parenthetical", (2,)),
            ("dialogue", (3, 4, 5)),
            ("lyrics", (6,)),
        ]


class TestDualDialogue:
    @pytest.mark.parametrize(
        "before",
        ["MARA\nHi", "MARA\nHi\n(beat)", "MARA\n(beat)", "MARA\n~la"],
        ids=["speech", "ending in a delivery note", "a delivery note only", "a song"],
    )
    def test_a_second_speaker_after_speech_is_fine(self, before: str) -> None:
        assert parse(f"{before}\n\nJOE ^\nHo").problems == ()

    @pytest.mark.parametrize(
        ("text", "line", "previous"),
        [
            ("JOE ^\nHo", 1, "missing"),
            ("Mara waits.\n\nJOE ^\nHo", 3, "of kind 'action'"),
            ("INT. HALL\n\nJOE ^\nHo", 3, "of kind 'scene_heading'"),
            ("MARA\nHi\n\n# Act\n\nJOE ^\nHo", 6, "of kind 'section'"),
            ("MARA\nHi\n\nCUT TO:\n\nJOE ^\nHo", 6, "of kind 'transition'"),
        ],
    )
    def test_a_dual_mark_with_no_first_speaker_is_a_problem(
        self, text: str, line: int, previous: str
    ) -> None:
        problems = parse(text).problems

        assert [(p.line, p.message, p.quote) for p in problems] == [
            (
                line,
                "A dual-dialogue mark (^) has no first speaker before it.",
                f"line {line} is a character cue ending in ^, "
                f"and the element before it is {previous}",
            )
        ]

    def test_the_cue_is_still_read_when_its_mark_is_a_problem(self) -> None:
        assert kinds("JOE ^\nHo") == [("character", "JOE"), ("dialogue", "Ho")]


class TestOtherElements:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("CUT TO:", [("transition", "CUT TO:")]),
            ("> FADE OUT.", [("transition", "FADE OUT.")]),
            ("> THE END <", [("centered", "THE END")]),
            ("# Act one", [("section", "Act one")]),
            ("= Mara returns.", [("synopsis", "Mara returns.")]),
            ("===", [("page_break", "")]),
            ("~la la\n~lo lo", [("lyrics", "la la\nlo lo")]),
            ("~", []),
            ("# Act\nINT. HALL", [("section", "Act"), ("scene_heading", "INT. HALL")]),
            ("CUT TO:\nINT. HALL", [("transition", "CUT TO:"), ("scene_heading", "INT. HALL")]),
            (
                "INT. A\n===\nINT. B",
                [("scene_heading", "INT. A"), ("page_break", ""), ("scene_heading", "INT. B")],
            ),
            ("~la\nMara waits.", [("lyrics", "la"), ("action", "Mara waits.")]),
            ("> a <\n> b <", [("centered", "a"), ("centered", "b")]),
            ("INT.TO:", [("scene_heading", "INT.TO:")]),
            (".CUT TO:", [("scene_heading", "CUT TO:")]),
            ("~CUT TO:", [("lyrics", "CUT TO:")]),
            ("#TO:", [("section", "TO:")]),
            ("=TO:", [("synopsis", "TO:")]),
        ],
        ids=[
            "transition",
            "forced transition",
            "centered",
            "section",
            "synopsis",
            "page break",
            "lyrics",
            "a lone tilde",
            "section then heading",
            "transition then heading",
            "page break between",
            "lyrics then action",
            "two centered lines",
            "a heading before a transition",
            "a forced heading that ends in TO:",
            "lyrics that end in TO:",
            "a section before a transition",
            "a synopsis before a transition",
        ],
    )
    def test_each_single_line_kind_is_read_on_its_own(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        assert kinds(text) == expected

    @pytest.mark.parametrize(("text", "level"), [("# a", 1), ("## a", 2), ("#### a", 4)])
    def test_a_section_knows_its_depth(self, text: str, level: int) -> None:
        assert only(text).level == level

    def test_sections_and_synopses_alone_leave_the_script_empty(self) -> None:
        assert parse("# Act\n= Plan").is_empty

    def test_a_page_break_has_a_line(self) -> None:
        assert numbered("a\n\n===\n\nb") == [
            ("action", (1,)),
            ("page_break", (3,)),
            ("action", (5,)),
        ]


class TestHiddenText:
    def test_notes_and_boneyards_are_kept_apart_from_the_elements(self) -> None:
        script = parse("INT. A [[note]]\n\n/* old */\nMara waits.")

        assert (
            [(e.kind.value, e.text) for e in script.elements],
            [(n.line, n.text) for n in script.notes],
            [(b.line, b.text) for b in script.boneyards],
        ) == (
            [("scene_heading", "INT. A"), ("action", "Mara waits.")],
            [(1, "note")],
            [(3, "old")],
        )

    def test_a_note_line_inside_a_speech_does_not_end_it(self) -> None:
        assert kinds("MARA\n[[louder]]\nHello.") == [("character", "MARA"), ("dialogue", "Hello.")]

    def test_a_note_line_inside_a_paragraph_does_not_split_it(self) -> None:
        assert kinds("a\n[[x]]\nb") == [("action", "a\nb")]

    def test_a_boneyard_over_several_blocks_removes_them_all(self) -> None:
        assert kinds("a\n\n/* b\n\nc */\n\nd") == [("action", "a"), ("action", "d")]

    def test_the_numbers_of_the_text_after_a_cut_are_the_numbers_in_the_file(self) -> None:
        assert numbered("/* a\nb */\nMara waits.") == [("action", (3,))]


class TestTitlePage:
    def test_a_title_page_is_read_apart_from_the_body(self) -> None:
        script = parse("Title: Dawn\nAuthor: A. Writer\n\nINT. HALL - DAY\n\nMara waits.")

        assert (
            [(t.key, t.value, t.line) for t in script.title_page],
            [(e.kind.value, e.text) for e in script.elements],
        ) == (
            [("Title", "Dawn", 1), ("Author", "A. Writer", 2)],
            [("scene_heading", "INT. HALL - DAY"), ("action", "Mara waits.")],
        )

    def test_the_words_of_a_title_page_count_in_the_file(self) -> None:
        assert parse("Title: Dawn\n\nMara waits.").words == 4

    def test_text_that_is_not_a_title_page_is_the_script(self) -> None:
        assert kinds("Title: Dawn\nMara waits.") == [("action", "Title: Dawn\nMara waits.")]

    def test_a_title_page_alone_is_an_empty_script(self) -> None:
        assert [p.line for p in parse("Title: Dawn").problems] == [0]


class TestEmptyScript:
    @pytest.mark.parametrize(
        ("text", "counted"),
        [
            ("", "0 words"),
            ("   ", "0 words"),
            ("\n\n", "0 words"),
            ("# Act\n= Plan", "4 words"),
            ("Title: x", "2 words"),
            ("!", "1 word"),
            ("[[note]]", "1 word"),
        ],
        ids=[
            "nothing",
            "spaces",
            "line breaks",
            "sections",
            "title page",
            "empty forced action",
            "note only",
        ],
    )
    def test_nothing_to_print_is_a_problem_of_the_whole_file(self, text: str, counted: str) -> None:
        assert [(p.line, p.message, p.quote) for p in parse(text).problems] == [
            (
                0,
                "The script is empty: it has no scene heading, action or dialogue.",
                f"the file has {counted}, and none of them is in an element that is printed",
            )
        ]

    @pytest.mark.parametrize("text", ["a", "INT. A", "===", "~la", "> a <"])
    def test_any_printed_element_makes_the_script_not_empty(self, text: str) -> None:
        assert parse(text).problems == ()


class TestProblemsFromReading:
    def test_unclosed_notes_and_boneyards_are_passed_on(self) -> None:
        assert [p.line for p in parse("Mara waits.\n\n[[open\n\n/* open").problems] == [3, 5]

    @pytest.mark.parametrize(
        ("text", "lines"),
        [("JOE ^\nHo\n\n[[open", [1, 4]), ("[[open\n\nJOE ^\nHo", [1, 3])],
        ids=["reading problem first", "cleaning problem first"],
    )
    def test_problems_come_in_the_order_of_the_file(self, text: str, lines: list[int]) -> None:
        assert [problem.line for problem in parse(text).problems] == lines

    def test_the_whole_file_problem_comes_first(self) -> None:
        assert [p.line for p in parse("/* open").problems] == [0, 1]

    def test_an_unclosed_note_stays_in_the_text_so_the_script_is_not_empty(self) -> None:
        assert [p.line for p in parse("[[open").problems] == [1]


class TestWords:
    @pytest.mark.parametrize(
        ("text", "words"),
        [
            ("", 0),
            ("a b\nc", 3),
            ("INT. HALL - DAY", 4),
            ("  a   b  ", 2),
            ("a\tb\r\nc", 3),
            (f"{BOM}a b", 2),
            (f"{BOM}\na b", 2),
            ("a [[two words]] /* three whole words */", 8),
            ("Title: x\n\n# Act", 4),
            ("a\N{NO-BREAK SPACE}b", 2),
        ],
        ids=[
            "nothing",
            "lines",
            "markup counts",
            "extra spaces",
            "tabs and windows line breaks",
            "byte order mark",
            "byte order mark before a line break",
            "notes and boneyards count",
            "title page and sections count",
            "no-break space",
        ],
    )
    def test_the_words_are_whitespace_separated_chunks_of_the_whole_file(
        self, text: str, words: int
    ) -> None:
        assert parse(text).words == words


class TestBodyWords:
    @pytest.mark.parametrize(
        ("text", "words"),
        [
            ("", 0),
            ("a b\nc", 3),
            ("INT. HALL - DAY", 4),
            ("# Act\n= Plan\n\n*a* **b**", 6),
            (f"{BOM}a b", 2),
            ("Title: Dawn\n\nMara waits.", 2),
            ("Title: Dawn\nAuthor: A. Writer\n   and Co\n\nMara waits.", 2),
            ("Title: Dawn\nMara waits.", 4),
            ("Title: Dawn", 0),
            ("Title: Dawn [[draft]]\n\nMara waits.", 2),
            ("a [[two words]] b", 2),
            ("a /* three whole words */ b", 2),
            ("a [[two\nwords]]\nb", 2),
            ("/* a boneyard\nover two lines */\nMara waits.", 2),
            ("[[note]] /* boneyard */", 0),
        ],
        ids=[
            "nothing",
            "lines",
            "markup counts",
            "sections and emphasis count",
            "byte order mark",
            "title page does not count",
            "title page of entries and a continuation",
            "text that is no title page counts",
            "title page alone",
            "note in the title page",
            "notes do not count",
            "boneyards do not count",
            "note over two lines",
            "boneyard over two lines",
            "hidden text alone",
        ],
    )
    def test_the_body_is_the_words_left_after_the_title_page_and_the_hidden_text(
        self, text: str, words: int
    ) -> None:
        assert parse(text).body_words == words

    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_a_script_with_neither_has_the_words_of_the_file(
        self, examples_dir: Path, name: str
    ) -> None:
        script = parse((examples_dir / f"{name}.fountain").read_text(encoding="utf-8"))

        assert script.body_words == script.words


class TestSource:
    def test_a_script_is_named_script_fountain_by_default(self) -> None:
        assert parse("a").source == DEFAULT_SOURCE

    def test_the_name_of_the_file_is_kept(self) -> None:
        assert parse("a", "scripts/harbour.fountain").source == "scripts/harbour.fountain"

    def test_a_name_cannot_be_empty(self) -> None:
        with pytest.raises(ValueError, match="source of a script must be a non-empty text"):
            parse("a", " ")

    @pytest.mark.parametrize(
        ("text", "type_name"), [(None, "NoneType"), (b"a", "bytes"), (5, "int")]
    )
    def test_the_text_must_be_a_string(self, text: object, type_name: str) -> None:
        with pytest.raises(ValueError, match=f"the script text must be a string, got {type_name}"):
            parse(text)  # type: ignore[arg-type]


class TestShippedExamples:
    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_an_example_script_reads_without_a_problem(self, examples_dir: Path, name: str) -> None:
        script = parse((examples_dir / f"{name}.fountain").read_text(encoding="utf-8"), name)

        assert (script.problems, script.notes, script.boneyards) == ((), (), ())

    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_the_word_count_is_the_one_the_package_states(
        self, examples_dir: Path, harbour: Json, kitchen: Json, name: str
    ) -> None:
        package = {"harbour-morning": harbour, "kitchen-recap": kitchen}[name]
        script = parse((examples_dir / f"{name}.fountain").read_text(encoding="utf-8"))

        assert script.words == package["script"]["words"]  # type: ignore[index]

    def test_the_harbour_script_is_two_scenes_and_a_narrator(self, examples_dir: Path) -> None:
        script = parse((examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8"))

        assert (
            [scene.text for scene in script.scenes],
            script.speakers,
            [e.kind.value for e in script.elements],
        ) == (
            ["EXT. HARBOUR PIER - DAWN", "EXT. HARBOUR WATER - DAWN"],
            ("NARRATOR",),
            [
                "scene_heading",
                "action",
                "character",
                "dialogue",
                "action",
                "scene_heading",
                "action",
                "action",
            ],
        )

    def test_the_kitchen_script_keeps_its_end_card_line_as_action(self, examples_dir: Path) -> None:
        script = parse((examples_dir / "kitchen-recap.fountain").read_text(encoding="utf-8"))

        assert script.elements[-1].text == "An end card reads: New kitchen, six weeks."
        assert script.elements[-1].kind is Kind.ACTION

    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_every_beat_anchor_is_a_phrase_of_the_script(
        self, examples_dir: Path, harbour: Json, kitchen: Json, name: str
    ) -> None:
        package = {"harbour-morning": harbour, "kitchen-recap": kitchen}[name]
        script = parse((examples_dir / f"{name}.fountain").read_text(encoding="utf-8"))
        anchors = [beat["anchor"] for beat in package["script"]["beats"]]  # type: ignore[index]

        assert [a for a in anchors if not any(a in e.text for e in script.elements)] == []


class TestAnyText:
    @pytest.mark.parametrize("seed", range(120))
    def test_any_mix_of_lines_reads_with_ordered_numbers_and_no_stray_speech(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        assert promises_broken(odd_text(seed)) == []

    @pytest.mark.parametrize(
        "text",
        [
            "MARA\n" * 5000,
            "INT. A\n" * 5000,
            "[[x]]\n" * 5000,
            "a\n\n" * 5000,
            "# x\n" * 5000,
            "(a)\n" * 5000,
            "MARA\n(a)\nb\n~c\n  \n" * 2000,
            "x" * 200_000,
            " " * 200_000,
            "\n" * 200_000,
        ],
        ids=[
            "cues",
            "headings",
            "notes",
            "paragraphs",
            "sections",
            "deliveries",
            "speech mix",
            "a long line",
            "spaces",
            "line breaks",
        ],
    )
    def test_a_large_odd_text_reads_without_trouble(self, text: str) -> None:
        assert promises_broken(text) == []
