"""Writing a Script back as Fountain: the layout, the forcing marks, and what is refused."""

# Cyrillic names that look like Latin ones are the point of these cases.
# ruff: noqa: RUF001

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from dramakit.fountain import Element, Hidden, Kind, Script, TitleEntry
from dramakit.fountain_parser import parse
from dramakit.fountain_writer import write

MakeElement = Callable[..., Element]
MakeScript = Callable[..., Script]
Fields = dict[str, object]
Written = Callable[..., str]

BRICK_AND_STEEL = """\
Title:
    _**BRICK & STEEL**_
    _**FULL RETIRED**_
Credit: Written by
Author: Stu Maschwitz
Contact:
    Next Level Productions
    Solvang, CA 93463

EXT. BRICK'S PATIO - DAY #7#

A gorgeous day.  The sun is shining.

STEEL
Beer's ready!

BRICK
(a beat, then)
Do you ever think about the case?

BRICK ^
Screw retirement.

STEEL (O.S.)
Screw retirement.

CUT TO:

INT. GARAGE - NIGHT

> THE END <

# ACT ONE

= Brick relaxes
"""


def el(kind: Kind, text: str = "", **fields: object) -> Fields:
    return {"kind": kind, "text": text, **fields}


def content(script: Script) -> tuple[Sequence[tuple[object, ...]], Sequence[tuple[str, str]]]:
    elements = [
        (e.kind, e.text, e.extension, e.dual, e.scene_number, e.level) for e in script.elements
    ]
    return elements, [(entry.key, entry.value) for entry in script.title_page]


@pytest.fixture
def written(make_element: MakeElement, make_script: MakeScript) -> Written:
    def build(*elements: Fields, **changes: object) -> str:
        made = tuple(make_element(**fields) for fields in elements)
        return write(make_script(elements=made, **changes))

    return build


class TestOneElement:
    @pytest.mark.parametrize(
        ("fields", "text"),
        [
            (el(Kind.SCENE_HEADING, "INT. HALL - DAY"), "INT. HALL - DAY\n"),
            (el(Kind.SCENE_HEADING, "INT. HALL", scene_number="12A"), "INT. HALL #12A#\n"),
            (el(Kind.SCENE_HEADING, "KITCHEN"), ".KITCHEN\n"),
            (el(Kind.SCENE_HEADING, "KITCHEN", scene_number="3"), ".KITCHEN #3#\n"),
            (el(Kind.SCENE_HEADING, "int. hall"), "int. hall\n"),
            (el(Kind.SCENE_HEADING, "КУХНЯ - ДЕНЬ"), ".КУХНЯ - ДЕНЬ\n"),
            (el(Kind.ACTION, "Mara waits."), "Mara waits.\n"),
            (el(Kind.ACTION, "Mara waits.\nThe kettle sings."), "Mara waits.\nThe kettle sings.\n"),
            (el(Kind.ACTION, "  Mara waits."), "  Mara waits.\n"),
            (el(Kind.ACTION, "THE END"), "THE END\n"),
            (el(Kind.ACTION, "INT. HALL"), "!INT. HALL\n"),
            (el(Kind.ACTION, "  INT. HALL"), "!  INT. HALL\n"),
            (el(Kind.ACTION, "CUT TO:"), "!CUT TO:\n"),
            (el(Kind.ACTION, "# Act"), "!# Act\n"),
            (el(Kind.ACTION, "= Plan"), "!= Plan\n"),
            (el(Kind.ACTION, "==="), "!===\n"),
            (el(Kind.ACTION, "> THE END <"), "!> THE END <\n"),
            (el(Kind.ACTION, "~la la"), "!~la la\n"),
            (el(Kind.ACTION, "!wow"), "!!wow\n"),
            (el(Kind.ACTION, "Title: Dawn"), "!Title: Dawn\n"),
            (el(Kind.ACTION, "Mara waits.\nINT. HALL"), "Mara waits.\nINT. HALL\n"),
            (el(Kind.ACTION, "Mara waits.\n!wow"), "Mara waits.\n!wow\n"),
            (el(Kind.TRANSITION, "CUT TO:"), "CUT TO:\n"),
            (el(Kind.TRANSITION, "FADE OUT."), "> FADE OUT.\n"),
            (el(Kind.TRANSITION, "cut to black"), "> cut to black\n"),
            (el(Kind.CENTERED, "THE END"), "> THE END <\n"),
            (el(Kind.PAGE_BREAK), "===\n"),
            (el(Kind.SECTION, "Act one", level=1), "# Act one\n"),
            (el(Kind.SECTION, "Beat", level=3), "### Beat\n"),
            (el(Kind.SYNOPSIS, "Mara returns."), "= Mara returns.\n"),
            (el(Kind.LYRICS, "la la"), "~la la\n"),
            (el(Kind.LYRICS, "la la\nlo lo"), "~la la\n~lo lo\n"),
        ],
        ids=[
            "heading",
            "heading with a number",
            "heading without a place prefix",
            "heading with a number and no prefix",
            "heading in lower case",
            "heading in another alphabet",
            "action",
            "action of two lines",
            "action indented",
            "a shouted action line",
            "action that looks like a heading",
            "indented action that looks like a heading",
            "action that looks like a transition",
            "action that looks like a section",
            "action that looks like a synopsis",
            "action that looks like a page break",
            "action that looks like a centered line",
            "action that looks like lyrics",
            "action that starts with a forcing mark",
            "action that looks like a title page",
            "heading inside a paragraph",
            "forcing mark inside a paragraph",
            "transition",
            "transition that does not end in TO:",
            "transition in lower case",
            "centered",
            "page break",
            "section",
            "deep section",
            "synopsis",
            "lyrics",
            "lyrics of two lines",
        ],
    )
    def test_each_kind_is_written_plainly_unless_that_reads_back_as_another_kind(
        self, written: Written, fields: Fields, text: str
    ) -> None:
        assert written(fields) == text


class TestSpeech:
    @pytest.mark.parametrize(
        ("elements", "text"),
        [
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hello.")],
                "MARA\nHello.\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA", extension="(V.O.)"), el(Kind.DIALOGUE, "Hello.")],
                "MARA (V.O.)\nHello.\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA", extension="(V.O.) (CONT'D)"),
                    el(Kind.DIALOGUE, "Hello."),
                ],
                "MARA (V.O.) (CONT'D)\nHello.\n",
            ),
            (
                [
                    el(Kind.ACTION, "x"),
                    el(Kind.CHARACTER, "MARA", dual=True),
                    el(Kind.DIALOGUE, "Hi"),
                ],
                "x\n\nMARA ^\nHi\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA", extension="(O.S.)", dual=True),
                    el(Kind.DIALOGUE, "Hi"),
                ],
                "MARA (O.S.) ^\nHi\n",
            ),
            (
                [el(Kind.CHARACTER, "Mara"), el(Kind.DIALOGUE, "Hello.")],
                "@Mara\nHello.\n",
            ),
            (
                [el(Kind.CHARACTER, "McCLANE", extension="(V.O.)"), el(Kind.DIALOGUE, "Hi")],
                "@McCLANE (V.O.)\nHi\n",
            ),
            (
                [el(Kind.CHARACTER, "МАРА"), el(Kind.DIALOGUE, "Привет.")],
                "МАРА\nПривет.\n",
            ),
            (
                [el(Kind.CHARACTER, "Мара"), el(Kind.DIALOGUE, "Привет.")],
                "@Мара\nПривет.\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.PARENTHETICAL, "quietly"),
                    el(Kind.DIALOGUE, "Hello."),
                ],
                "MARA\n(quietly)\nHello.\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.DIALOGUE, "Hello."),
                    el(Kind.PARENTHETICAL, "beat"),
                    el(Kind.DIALOGUE, "Again."),
                ],
                "MARA\nHello.\n(beat)\nAgain.\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.PARENTHETICAL, "a"),
                    el(Kind.PARENTHETICAL, "b"),
                ],
                "MARA\n(a)\n(b)\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hello.\n\nAgain.")],
                "MARA\nHello.\n  \nAgain.\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hello.\n\n\nAgain.")],
                "MARA\nHello.\n  \n  \nAgain.\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.LYRICS, "la la\nlo lo")],
                "MARA\n~la la\n~lo lo\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.LYRICS, "la"), el(Kind.LYRICS, "lo")],
                "MARA\n~la\n  \n~lo\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.DIALOGUE, "Hi"),
                    el(Kind.LYRICS, "la"),
                    el(Kind.LYRICS, "lo"),
                    el(Kind.LYRICS, "li"),
                ],
                "MARA\nHi\n~la\n  \n~lo\n  \n~li\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.DIALOGUE, "Hello."),
                    el(Kind.LYRICS, "la la"),
                    el(Kind.DIALOGUE, "Bye."),
                ],
                "MARA\nHello.\n~la la\nBye.\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hi"), el(Kind.LYRICS, "la")],
                "MARA\nHi\n~la\n",
            ),
            (
                [
                    el(Kind.CHARACTER, "MARA"),
                    el(Kind.DIALOGUE, "Hi"),
                    el(Kind.CHARACTER, "JOE"),
                    el(Kind.DIALOGUE, "Ho"),
                ],
                "MARA\nHi\n\nJOE\nHo\n",
            ),
            (
                [el(Kind.LYRICS, "la"), el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hi")],
                "~la\n\nMARA\nHi\n",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "Hi"), el(Kind.ACTION, "She sits.")],
                "MARA\nHi\n\nShe sits.\n",
            ),
        ],
        ids=[
            "cue and line",
            "extension",
            "two extensions",
            "dual",
            "dual with an extension",
            "name with lower case",
            "name with mixed case and an extension",
            "name in another alphabet",
            "lower case name in another alphabet",
            "delivery before speech",
            "delivery between speeches",
            "two deliveries",
            "empty row in speech",
            "two empty rows in speech",
            "song",
            "two songs",
            "three songs after speech",
            "song between speeches",
            "song at the end of speech",
            "two speakers",
            "song before a speaker",
            "action after speech",
        ],
    )
    def test_a_cue_and_what_follows_it_are_one_block(
        self, written: Written, elements: list[Fields], text: str
    ) -> None:
        assert written(*elements) == text


class TestLayout:
    def test_blocks_are_a_blank_line_apart_and_the_text_ends_with_one_line_break(
        self, written: Written
    ) -> None:
        text = written(el(Kind.SCENE_HEADING, "INT. A"), el(Kind.ACTION, "x"), el(Kind.ACTION, "y"))

        assert text == "INT. A\n\nx\n\ny\n"

    def test_a_script_without_elements_or_title_is_an_empty_text(self, written: Written) -> None:
        assert written() == ""

    def test_the_title_page_comes_first_and_a_blank_line_follows_it(self, written: Written) -> None:
        text = written(
            el(Kind.ACTION, "x"),
            title_page=(TitleEntry("Title", "Dawn"), TitleEntry("Author", "A. Writer")),
        )

        assert text == "Title: Dawn\nAuthor: A. Writer\n\nx\n"

    @pytest.mark.parametrize(
        ("entry", "text"),
        [
            (TitleEntry("Title", ""), "Title:\n"),
            (TitleEntry("Title", "a: b"), "Title: a: b\n"),
            (TitleEntry("Title", "a\nb"), "Title:\n    a\n    b\n"),
            (TitleEntry("Draft date", "1/20/2012"), "Draft date: 1/20/2012\n"),
        ],
        ids=["empty value", "colon in the value", "several lines", "key of two words"],
    )
    def test_a_title_entry_is_one_line_or_a_key_with_indented_lines(
        self, written: Written, entry: TitleEntry, text: str
    ) -> None:
        assert written(title_page=(entry,)) == text

    @pytest.mark.parametrize(
        ("notes", "boneyards", "message"),
        [
            (2, 1, "left out 2 notes and 1 boneyard, which a written script does not carry"),
            (1, 0, "left out 1 note and 0 boneyards, which a written script does not carry"),
            (0, 3, "left out 0 notes and 3 boneyards, which a written script does not carry"),
        ],
        ids=["both", "notes only", "boneyards only"],
    )
    def test_hidden_text_is_not_written_and_the_omission_is_logged(
        self,
        written: Written,
        caplog: pytest.LogCaptureFixture,
        notes: int,
        boneyards: int,
        message: str,
    ) -> None:
        hidden = {
            "notes": tuple(Hidden(n + 1, "a") for n in range(notes)),
            "boneyards": tuple(Hidden(n + 1, "b") for n in range(boneyards)),
        }
        with caplog.at_level(logging.INFO, logger="dramakit.fountain_writer"):
            text = written(el(Kind.ACTION, "x"), **hidden)

        assert text == "x\n"
        assert [(r.levelname, r.getMessage()) for r in caplog.records] == [("INFO", message)]

    def test_nothing_is_logged_when_nothing_is_left_out(
        self, written: Written, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dramakit.fountain_writer"):
            written(el(Kind.ACTION, "x"))

        assert caplog.records == []

    def test_problems_do_not_change_the_text(self) -> None:
        script = parse("JOE ^\nHo")

        assert write(script) == "JOE ^\nHo\n"
        assert script.problems != ()


class TestRefused:
    @pytest.mark.parametrize(
        ("value", "type_name"), [("text", "str"), (None, "NoneType"), (["a"], "list")]
    )
    def test_only_a_script_can_be_written(self, value: object, type_name: str) -> None:
        with pytest.raises(
            ValueError, match=f"the script to write must be a Script, got {type_name}$"
        ):
            write(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            (el(Kind.DIALOGUE, "Hello."), "the dialogue 'Hello.' has no character cue before it"),
            (
                el(Kind.PARENTHETICAL, "beat"),
                "the parenthetical 'beat' has no character cue before it",
            ),
        ],
    )
    def test_speech_without_a_cue_is_refused(
        self, written: Written, fields: Fields, message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            written(fields)

    def test_speech_after_a_scene_heading_is_refused(self, written: Written) -> None:
        with pytest.raises(ValueError, match="has no character cue before it"):
            written(el(Kind.SCENE_HEADING, "INT. A"), el(Kind.DIALOGUE, "Hi"))

    @pytest.mark.parametrize(
        ("elements", "message"),
        [
            ([el(Kind.CHARACTER, "MARA")], "the character 'MARA'"),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "(beat)")],
                "the character 'MARA'",
            ),
            (
                [el(Kind.CHARACTER, "MARA"), el(Kind.DIALOGUE, "a"), el(Kind.DIALOGUE, "b")],
                "the character 'MARA'",
            ),
            ([el(Kind.TRANSITION, "FADE OUT <")], "the transition 'FADE OUT <'"),
            ([el(Kind.SCENE_HEADING, "-x")], "the scene heading '-x'"),
            ([el(Kind.ACTION, "a\tb")], "the action 'a b'"),
        ],
        ids=[
            "cue without speech",
            "line that reads as a delivery note",
            "two dialogue elements in a row",
            "transition that reads as centered",
            "heading no form can carry",
            "tab inside action",
        ],
    )
    def test_a_block_that_no_form_carries_is_refused_by_name(
        self, written: Written, elements: list[Fields], message: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{re.escape(message)}.* cannot be written without"):
            written(*elements)

    def test_the_line_of_the_file_is_named_when_known(self, written: Written) -> None:
        with pytest.raises(ValueError, match="the scene heading '-x' on line 7 cannot be written"):
            written(el(Kind.SCENE_HEADING, "-x", lines=(7,)))

    def test_a_long_text_is_cut_in_the_message(self, written: Written) -> None:
        with pytest.raises(ValueError, match=r"the action '.{37}\.\.\.' cannot"):
            written(el(Kind.ACTION, "a\t" + "b" * 100))

    @pytest.mark.parametrize(
        "entries",
        [
            (TitleEntry("Genre", "drama"),),
            (TitleEntry("Title", "x"), TitleEntry("1st", "y")),
            (TitleEntry("Title", "a\n\nb"),),
            (TitleEntry("Title", " leading"),),
            (TitleEntry("Title", "trailing "),),
            (TitleEntry("Title ", "x"),),
        ],
        ids=[
            "opening key not on the list",
            "key that does not start with a letter",
            "blank line inside a value",
            "value with a leading space",
            "value with a trailing space",
            "key with a trailing space",
        ],
    )
    def test_a_title_page_that_would_read_back_differently_is_refused(
        self, written: Written, entries: tuple[TitleEntry, ...]
    ) -> None:
        with pytest.raises(ValueError, match="the title page cannot be written without changing"):
            written(el(Kind.ACTION, "x"), title_page=entries)


class TestRoundTrip:
    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_the_shipped_examples_are_already_in_the_written_layout(
        self, examples_dir: Path, name: str
    ) -> None:
        text = (examples_dir / f"{name}.fountain").read_text(encoding="utf-8")

        assert write(parse(text)) == text

    def test_a_script_in_the_written_layout_is_written_unchanged(self) -> None:
        assert write(parse(BRICK_AND_STEEL)) == BRICK_AND_STEEL

    @pytest.mark.parametrize(
        "text",
        [
            "INT. A\nMara waits.\n\n\n\nFoo",
            "﻿Title: x\r\n\r\nINT. A\r\n",
            ".КУХНЯ - ДЕНЬ\n\nМАРА\nПривет.\n\n@Мара (V.O.)\nПока.\n\nИНТ. КУХНЯ\n",
            "MARA\n(quietly)\nHello.\n  \nAgain.\n~la\n\n~lo\n\nJOE ^\nHo",
            "!INT. HALL\n!CUT TO:\n!# x\n!!x\n",
            "> FADE OUT.\n\n> THE END <\n\n===\n\n# a\n## b\n= c",
            "Mara waits.\n[[note]]\n/* gone */\nIt rains.\n",
            "\tindented\n\n  INT. X\n",
            "INT. A #1#\n\nEXT. B #2A#\n\n.C #3#\n",
            "   \n\n  \nFoo\n  \n",
        ],
        ids=[
            "extra blank lines",
            "byte order mark and windows line breaks",
            "another alphabet",
            "speech with every part and a dual cue",
            "forcing marks",
            "single-line kinds",
            "hidden text",
            "tabs and indentation",
            "scene numbers",
            "lines of spaces",
        ],
    )
    def test_reading_what_was_written_gives_the_same_script_and_the_same_text(
        self, text: str
    ) -> None:
        script = parse(text)
        first = write(script)

        assert (content(parse(first)), write(parse(first))) == (content(script), first)

    @pytest.mark.parametrize("seed", range(150))
    def test_any_mix_of_lines_is_written_and_reads_back_the_same(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        script = parse(odd_text(seed))
        first = write(script)

        assert (content(parse(first)), write(parse(first))) == (content(script), first)

    def test_a_long_script_is_written_in_one_pass(self) -> None:
        block = "INT. A\n\nMARA\nHi\n\nShe sits.\n\n"
        text = block * 700

        assert write(parse(text)) == text.rstrip("\n") + "\n"
