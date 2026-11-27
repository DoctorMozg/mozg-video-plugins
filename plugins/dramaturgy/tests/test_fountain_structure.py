"""The structural checks of a script: that it reads as Fountain, and that no metadata is left."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.findings import FixKind, Issue
from dramakit.fountain import DEFAULT_SOURCE
from dramakit.fountain_parser import parse
from dramakit.fountain_structure import no_metadata, parses

EN_DASH = chr(0x2013)
EM_DASH = chr(0x2014)


def places(text: str, source: str = DEFAULT_SOURCE) -> list[tuple[str, str]]:
    """Where each issue is and what it says, for a text read as a script."""
    return [(issue.path, issue.message) for issue in no_metadata(parse(text, source))]


def action(span: str) -> str:
    return f"Mara waits. {span}"


def one(line: int, message: str) -> list[tuple[str, str]]:
    return [(f"{DEFAULT_SOURCE}:{line}", message)]


NOTE_OPEN = "A note is opened and not closed before the next blank line."
BONEYARD_OPEN = "A boneyard is opened and not closed to the end of the file."
LONELY_DUAL = "A dual-dialogue mark (^) has no first speaker before it."
EMPTY = "The script is empty: it has no scene heading, action or dialogue."


class TestParses:
    @pytest.mark.parametrize(
        "text",
        [
            "INT. HALL - DAY\n\nMara waits.\n",
            "MARA\nHi.\n\nJOE ^\nHey.",
            "Title: x\n\nMara waits.",
            "# Act one\n\nMara waits.",
            "Mara waits. [[a closed note]]",
        ],
    )
    def test_a_script_that_reads_cleanly_has_no_issue(self, text: str) -> None:
        assert parses(parse(text)) == []

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("\n\n[[open", [("script.fountain:3", NOTE_OPEN)]),
            ("Mara waits.\n\n/* open", [("script.fountain:3", BONEYARD_OPEN)]),
            ("Mara waits.\n\nJOE ^\nHey.", [("script.fountain:3", LONELY_DUAL)]),
            ("JOE ^\nHey.", [("script.fountain:1", LONELY_DUAL)]),
            ("", [("script.fountain", EMPTY)]),
            ("  \n\n", [("script.fountain", EMPTY)]),
            ("[[a note]]", [("script.fountain", EMPTY)]),
            (
                "Mara waits.\n\n[[open\n\n/* x",
                [("script.fountain:3", NOTE_OPEN), ("script.fountain:5", BONEYARD_OPEN)],
            ),
        ],
    )
    def test_each_fault_is_an_issue_in_the_words_of_the_reader(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        issues = parses(parse(text))

        assert [(issue.path, issue.message) for issue in issues] == expected

    def test_the_quote_is_the_one_the_reader_gave(self) -> None:
        script = parse("Mara waits.\n\n[[open\n\n/* x")

        assert [issue.quote for issue in parses(script)] == [p.quote for p in script.problems]
        assert len(script.problems) == 2

    def test_the_place_names_the_file_it_was_read_from(self) -> None:
        issues = parses(parse("[[open", "scripts/harbour.fountain"))

        assert [issue.path for issue in issues] == ["scripts/harbour.fountain:1"]

    def test_a_fault_of_the_whole_file_is_placed_by_the_file_alone(self) -> None:
        issues = parses(parse("", "scripts/harbour.fountain"))

        assert [issue.path for issue in issues] == ["scripts/harbour.fountain"]

    def test_no_fix_is_offered_because_the_message_says_what_to_close(self) -> None:
        issues = parses(parse("[[open"))

        assert [(issue.fix_kind, issue.suggested_fix) for issue in issues] == [(None, None)]


class TestNotesAndBoneyards:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "Mara waits. [[check the light]]",
                one(1, "A note stays in the script: [[check the light]]"),
            ),
            (
                "Mara waits.\n\n[[check the light]]\n\nJoe waits.",
                one(3, "A note stays in the script: [[check the light]]"),
            ),
            (
                "Mara waits.\n\n[[first\nsecond]]\nJoe waits.",
                one(3, "A note stays in the script: [[first\nsecond]]".replace("\n", " ")),
            ),
            (
                "MARA\nHello [[say it slowly]] there.",
                one(2, "A note stays in the script: [[say it slowly]]"),
            ),
            ("Mara waits. [[]]", one(1, "A note stays in the script: [[]]")),
            ("Mara waits. [[   padded   ]]", one(1, "A note stays in the script: [[padded]]")),
            ("Mara waits. /* cut this */", one(1, "A boneyard stays in the script: /*cut this*/")),
            (
                "Mara waits.\n\n/* a\nb */\n\nJoe waits.",
                one(3, "A boneyard stays in the script: /*a b*/"),
            ),
            ("Mara waits. /**/", one(1, "A boneyard stays in the script: /**/")),
        ],
    )
    def test_each_one_is_an_issue_on_the_line_where_it_opens(
        self, text: str, expected: list[tuple[str, str]]
    ) -> None:
        assert places(text) == expected

    def test_every_note_and_boneyard_is_its_own_issue(self) -> None:
        text = "One. [[a]] [[b]] /* c */ /* d */"

        assert [message for _, message in places(text)] == [
            "A note stays in the script: [[a]]",
            "A note stays in the script: [[b]]",
            "A boneyard stays in the script: /*c*/",
            "A boneyard stays in the script: /*d*/",
        ]

    def test_a_long_note_is_quoted_in_part(self) -> None:
        issues = no_metadata(parse(f"Mara waits. [[{'a' * 200}]]"))

        assert [issue.message for issue in issues] == [
            f"A note stays in the script: [[{'a' * 57}...]]"
        ]

    def test_a_note_cannot_steer_the_terminal_through_the_message(self) -> None:
        issues = no_metadata(parse("Mara waits. [[a\x1b[31mb]]"))

        assert "\x1b" not in issues[0].message

    def test_the_fix_moves_the_content_so_that_a_writer_has_to_decide(self) -> None:
        issues = no_metadata(parse("Mara waits. [[x]] /* y */"))

        assert [(i.fix_kind, i.suggested_fix) for i in issues] == [
            (
                FixKind.CREATIVE,
                "Move what it says into the sidecar script map or into the action, then delete it.",
            )
        ] * 2

    def test_the_quote_says_what_was_checked_and_in_which_file(self) -> None:
        issues = no_metadata(parse("Mara waits. [[x]] /* y */", "a.fountain"))

        assert [issue.quote for issue in issues] == [
            "a.fountain: the script text has no note",
            "a.fountain: the script text has no boneyard",
        ]


class TestSceneNumbers:
    @pytest.mark.parametrize(
        ("text", "line", "heading", "number"),
        [
            ("INT. HALL - DAY #12#", 1, "INT. HALL - DAY", "12"),
            ("Mara waits.\n\nEXT. PIER - DAWN #A5#", 3, "EXT. PIER - DAWN", "A5"),
            (".KITCHEN #1-2#", 1, "KITCHEN", "1-2"),
            ("INT. HALL #1.2#\n\nMara waits.", 1, "INT. HALL", "1.2"),
        ],
    )
    def test_a_scene_number_is_an_issue_that_names_the_heading(
        self, text: str, line: int, heading: str, number: str
    ) -> None:
        expected = one(line, f"The scene heading {heading!r} carries the scene number #{number}#")

        assert places(text) == expected

    def test_a_heading_without_a_number_is_fine(self) -> None:
        assert places("INT. HALL - DAY\n\nMara waits.") == []

    def test_a_number_on_every_scene_is_an_issue_each(self) -> None:
        text = "INT. HALL #1#\n\nMara waits.\n\nEXT. PIER #2#"

        assert [path for path, _ in places(text)] == ["script.fountain:1", "script.fountain:5"]

    def test_the_number_is_deleted_by_a_machine(self) -> None:
        issues = no_metadata(parse("INT. HALL #1#"))

        assert [(i.fix_kind, i.suggested_fix) for i in issues] == [
            (
                FixKind.MECHANICAL,
                "Delete the scene number; the sidecar script map names the scenes.",
            )
        ]

    def test_the_quote_says_what_was_checked_and_in_which_file(self) -> None:
        issues = no_metadata(parse("INT. HALL #1#", "a.fountain"))

        assert [issue.quote for issue in issues] == [
            "a.fountain: a scene heading has no scene number"
        ]

    def test_a_long_heading_is_quoted_in_part(self) -> None:
        issues = no_metadata(parse(f"INT. {'L' * 200} #1#"))

        assert [issue.message for issue in issues] == [
            f"The scene heading 'INT. {'L' * 52}...' carries the scene number #1#"
        ]


BRACKETED_IDS = [
    "[b1]",
    "[B1]",
    "[s01]",
    "[sc2]",
    "[f01]",
    "[A001_C003]",
    "[line_s01]",
    "[narration_f03]",
    "[clip.7]",
    "[b1.2]",
    "[beat-3]",
    "{b1}",
    "[ b1 ]",
    "[Scene 4]",
    "[SCENE 4]",
    "[Sc. 4]",
    "[Sh 4]",
    "[Shot 12]",
    "[Beat 3]",
    "[Act 2]",
    "[Take 3b]",
    "[Ep 3]",
    "[Episode 3]",
    "[Seq 2]",
    "[Sequence 2]",
    "[Panel 5]",
    "[Frame 9]",
    "[Segment 2]",
    "{Clip 7}",
    "[cue #4]",
    "[line 12]",
    "[line: 12]",
]

BRACKETED_TIMINGS = [
    "(0:08)",
    "[0:08]",
    "{0:08}",
    "[00:00:08]",
    "(0:08.5)",
    "(1:02:03)",
    "(0:00-0:04)",
    "(0:00 - 0:04)",
    "[0:00 to 0:04]",
    f"[0:00 {EN_DASH} 0:04]",
    f"[0:00{EM_DASH}0:04]",
    "(8s)",
    "(8S)",
    "(8 s)",
    "(8 sec)",
    "(8 secs)",
    "(8 seconds)",
    "(1 second)",
    "(1.5s)",
    "(1,5 s)",
    "(0-4s)",
    "(0-4 s)",
    "(4 to 8 seconds)",
    "(~8s)",
    "(@0:08)",
    "(at 0:08)",
    "(about 8 seconds)",
    "(Approx. 8s)",
    "(approximately 8 seconds)",
    "(around 8s)",
    "(roughly 8 s)",
    "(2 min)",
    "(2 mins)",
    "(2 min.)",
    "(8 sec.)",
    "(2 minutes)",
    "(1 frame)",
    "(90 frames)",
    "(approx 8s)",
    "(~ 8s)",
    "(0:08,5)",
    "(12f)",
    "(250ms)",
    "( 8s )",
]

NOT_METADATA = [
    "[laughs]",
    "[sic]",
    "[V.O.]",
    "(beat)",
    "(quietly)",
    "(8 seconds of silence)",
    "(2 minutes later)",
    "(0:08 later)",
    "(about eight seconds)",
    "(8)",
    "(R2)",
    "(b1)",
    "(Scene 4)",
    "[3D]",
    "[4K]",
    "[2nd]",
    "[R]",
    "[b]",
    "[1]",
    "[12]",
    "[scene four]",
    "[scene]",
    "[beat]",
    "[take]",
    "[line]",
    "[scene 4 begins]",
    "[beat 3 of 5]",
    "[Act II]",
    "[take two]",
    "[a b1]",
    "[8 s long]",
    "[at 8:30 pm]",
    "[b1",
    "b1]",
    "[b1)",
    "[]",
    "()",
    "{}",
    "[ ]",
]


class TestBrackets:
    @pytest.mark.parametrize("span", BRACKETED_IDS)
    def test_a_bracket_holding_only_an_id_is_an_issue(self, span: str) -> None:
        assert places(action(span)) == one(1, f"A bracketed id stays in the script: {span}")

    @pytest.mark.parametrize("span", BRACKETED_TIMINGS)
    def test_a_bracket_holding_only_a_time_is_an_issue(self, span: str) -> None:
        assert places(action(span)) == one(1, f"A bracketed timing stays in the script: {span}")

    @pytest.mark.parametrize("span", NOT_METADATA)
    def test_any_other_bracket_is_the_writers_own_text(self, span: str) -> None:
        assert places(action(span)) == []

    @pytest.mark.parametrize(
        "text",
        [
            "The ferry leaves at 8:30.",
            "She counts to 10:30 and stops.",
            "It takes 8 seconds.",
            "Scene four starts.",
            "Beat 3 of the song.",
            "The 0:08 train.",
        ],
    )
    def test_a_time_or_a_number_outside_a_bracket_is_ordinary_text(self, text: str) -> None:
        assert places(text) == []

    def test_a_bracket_is_looked_at_whole_so_a_longer_one_is_left_alone(self) -> None:
        assert places(action("(about 8 seconds of rain)")) == []

    def test_a_long_bracket_is_quoted_in_part(self) -> None:
        issues = no_metadata(parse(action(f"[b{'1' * 200}]")))

        assert [issue.message for issue in issues] == [
            f"A bracketed id stays in the script: [b{'1' * 55}..."
        ]

    def test_the_fix_deletes_it_and_says_where_the_data_goes(self) -> None:
        id_issue, timing_issue = no_metadata(parse(action("[b1] (8s)")))

        assert (id_issue.fix_kind, id_issue.suggested_fix) == (
            FixKind.MECHANICAL,
            "Delete it; the sidecar script map keeps ids apart from the text.",
        )
        assert (timing_issue.fix_kind, timing_issue.suggested_fix) == (
            FixKind.MECHANICAL,
            "Delete it; the sidecar script map keeps durations apart from the text.",
        )

    def test_the_quote_says_what_was_checked_and_in_which_file(self) -> None:
        issues = no_metadata(parse(action("[b1] (8s)"), "a.fountain"))

        assert [issue.quote for issue in issues] == [
            "a.fountain: the script text has no bracketed id",
            "a.fountain: the script text has no bracketed timing",
        ]

    def test_two_brackets_in_a_row_are_two_issues_left_to_right(self) -> None:
        messages = [message for _, message in places(action("[b1][b2] (8s)"))]

        assert messages == [
            "A bracketed id stays in the script: [b1]",
            "A bracketed id stays in the script: [b2]",
            "A bracketed timing stays in the script: (8s)",
        ]

    def test_emphasis_around_a_bracket_does_not_hide_it(self) -> None:
        assert places(action("*[b1]*")) == one(1, "A bracketed id stays in the script: [b1]")


class TestWhereItLooks:
    @pytest.mark.parametrize(
        ("text", "line"),
        [
            ("INT. HALL - DAY [sc1]", 1),
            ("Mara waits.\nShe looks up. (8s)", 2),
            ("MARA\nHello [b1] there.", 2),
            ("MARA\n(8s)\nHello.", 2),
            ("MARA\nOne.\n\nTwo (8s).", 4),
            ("MARA\n~la la [b1]", 2),
            ("> THE END [b1] <", 1),
            ("CUT TO: [b1]", 1),
            ("# Act one [b1]", 1),
            ("= The hook [b1]", 1),
        ],
    )
    def test_the_text_of_every_kind_of_element_is_searched(self, text: str, line: int) -> None:
        assert [path for path, _ in places(text)] == [f"script.fountain:{line}"]

    def test_a_parenthetical_is_a_bracket_of_its_own(self) -> None:
        assert [path for path, _ in places("MARA\n(8s)\nHello.")] == ["script.fountain:2"]

    @pytest.mark.parametrize("delivery", ["beat", "quietly", "a long moment", "V.O.", "b1"])
    def test_a_delivery_that_is_no_timing_is_left_alone(self, delivery: str) -> None:
        assert places(f"MARA\n({delivery})\nHello.") == []

    def test_the_extension_of_a_cue_is_not_text_to_search(self) -> None:
        assert places("MARA (V.O.)\nHello.") == []

    def test_the_title_page_may_hold_dates_and_ids(self) -> None:
        text = "Title: Harbour [b1]\nDraft date: 2026-10-24 (0:08)\n\nMara waits."

        assert places(text) == []

    def test_each_row_of_a_paragraph_reports_its_own_line(self) -> None:
        text = "Mara waits. [b1]\nJoe waits. [b2]\nAnn waits. [b3]"

        assert [path for path, _ in places(text)] == [
            "script.fountain:1",
            "script.fountain:2",
            "script.fountain:3",
        ]

    def test_faults_of_every_kind_come_in_the_order_of_the_file(self) -> None:
        text = (
            "Mara waits. (8s)\n\nINT. HALL #1#\n\n[[a note]]\n\n"
            "Joe waits. /* x */\n\nShe nods. [b1]"
        )

        assert [path for path, _ in places(text)] == [
            "script.fountain:1",
            "script.fountain:3",
            "script.fountain:5",
            "script.fountain:7",
            "script.fountain:9",
        ]


class TestShippedExamples:
    @pytest.mark.parametrize("name", ["harbour-morning", "kitchen-recap"])
    def test_an_example_script_has_nothing_to_report(self, examples_dir: Path, name: str) -> None:
        script = parse((examples_dir / f"{name}.fountain").read_text(encoding="utf-8"), name)

        assert (parses(script), no_metadata(script)) == ([], [])


class TestHostileText:
    @pytest.mark.parametrize(
        "text",
        [
            "(" * 50_000,
            "[" * 50_000,
            "{" * 50_000,
            ")" * 50_000,
            "(a" * 30_000,
            "[b" * 30_000,
            "(" + "9" * 50_000 + ")",
            "(" + "0:" * 25_000 + ")",
            "(" + " " * 50_000 + "x)",
            "[" + "a1" * 25_000 + "]",
            "[" + "Scene " * 10_000 + "1]",
        ],
    )
    def test_a_long_run_of_brackets_or_digits_is_read_in_reasonable_time(self, text: str) -> None:
        issues = no_metadata(parse(f"Mara waits. {text}"))

        assert all(isinstance(issue, Issue) for issue in issues)

    @pytest.mark.parametrize("seed", range(100))
    def test_scripts_of_odd_lines_never_crash_a_check(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        script = parse(odd_text(seed))

        for issue in [*parses(script), *no_metadata(script)]:
            assert issue.path.startswith(script.source)
