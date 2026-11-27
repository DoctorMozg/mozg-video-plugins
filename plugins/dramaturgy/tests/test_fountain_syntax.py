"""The line recognizers of Fountain: what each line is taken to be, and what it is not."""

from __future__ import annotations

import pytest
from dramakit import fountain_syntax as syntax
from dramakit.fountain_syntax import Cue, Heading

CURLY = "\N{RIGHT SINGLE QUOTATION MARK}"
ZHE = "\N{CYRILLIC CAPITAL LETTER ZHE}"
ZHE_SMALL = "\N{CYRILLIC SMALL LETTER ZHE}"
CUE_LIMIT = 80


class TestHeading:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("INT. KITCHEN - DAY", "INT. KITCHEN - DAY"),
            ("EXT. HARBOUR PIER - DAWN", "EXT. HARBOUR PIER - DAWN"),
            ("EXT HARBOUR - DAWN", "EXT HARBOUR - DAWN"),
            ("EST. LONDON - 1793", "EST. LONDON - 1793"),
            ("INT./EXT. CAR - DAY", "INT./EXT. CAR - DAY"),
            ("INT/EXT CAR - DAY", "INT/EXT CAR - DAY"),
            ("EXT./INT. HOUSE - NIGHT", "EXT./INT. HOUSE - NIGHT"),
            ("EXT/INT HOUSE - NIGHT", "EXT/INT HOUSE - NIGHT"),
            ("I/E. CAR", "I/E. CAR"),
            ("I/E CAR", "I/E CAR"),
            ("int. kitchen - day", "int. kitchen - day"),
            ("Int. Kitchen - Day", "Int. Kitchen - Day"),
            ("  INT. HALL - DAY  ", "INT. HALL - DAY"),
            ("INT.HALL", "INT.HALL"),
            ("INT.\tHALL", "INT.\tHALL"),
        ],
    )
    def test_a_line_that_begins_with_a_place_prefix_is_a_heading(
        self, line: str, text: str
    ) -> None:
        assert syntax.heading(line) == Heading(text, None)

    @pytest.mark.parametrize(
        ("line", "text"),
        [
            (".KITCHEN", "KITCHEN"),
            (".kitchen, later", "kitchen, later"),
            (".12 DAYS LATER", "12 DAYS LATER"),
            ("  .KITCHEN  ", "KITCHEN"),
            (f".{ZHE}{ZHE_SMALL}", f"{ZHE}{ZHE_SMALL}"),
            (
                f".{ZHE}\N{CYRILLIC CAPITAL LETTER A}. KITCHEN - DAY",
                f"{ZHE}\N{CYRILLIC CAPITAL LETTER A}. KITCHEN - DAY",
            ),
        ],
    )
    def test_a_period_and_a_letter_or_digit_force_a_heading(self, line: str, text: str) -> None:
        assert syntax.heading(line) == Heading(text, None)

    @pytest.mark.parametrize(
        ("line", "text", "number"),
        [
            ("INT. HALL - DAY #12#", "INT. HALL - DAY", "12"),
            ("INT. HALL - DAY#12#", "INT. HALL - DAY", "12"),
            ("INT. HALL - DAY   #12A#   ", "INT. HALL - DAY", "12A"),
            ("INT. HALL #2.1#", "INT. HALL", "2.1"),
            ("INT. HALL #A-3#", "INT. HALL", "A-3"),
            (".KITCHEN #5#", "KITCHEN", "5"),
            ("INT. HALL #1# #2#", "INT. HALL #1#", "2"),
        ],
    )
    def test_a_number_between_hashes_at_the_end_is_not_part_of_the_text(
        self, line: str, text: str, number: str
    ) -> None:
        assert syntax.heading(line) == Heading(text, number)

    @pytest.mark.parametrize(
        "line",
        [
            "INT. HALL #1 2#",
            "INT. HALL # 12 #",
            "INT. HALL #1_2#",
            "INT. HALL #12",
            "INT. #12# HALL",
        ],
    )
    def test_a_number_that_is_not_one_stays_in_the_text(self, line: str) -> None:
        assert syntax.heading(line) == Heading(line.strip(), None)

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "   ",
            "INT",
            "INT.",
            "INT.   ",
            "EXT",
            "I/E",
            "INTERIOR KITCHEN",
            "INTRO",
            "Interview with Mara",
            "EXTRA",
            "ESTATE",
            "I/EX",
            "KITCHEN - DAY",
            f"{ZHE}\N{CYRILLIC CAPITAL LETTER A}. KITCHEN - DAY",
            ". KITCHEN",
            ".",
            "..",
            "...",
            "...and then",
            "._",
            ".#5#",
            "!INT. HALL",
            "-INT. HALL",
            "> INT. HALL",
            "Mara says INT. HALL",
        ],
    )
    def test_anything_else_is_not_a_heading(self, line: str) -> None:
        assert syntax.heading(line) is None


class TestTransition:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("CUT TO:", "CUT TO:"),
            ("SMASH CUT TO:", "SMASH CUT TO:"),
            ("  DISSOLVE TO:  ", "DISSOLVE TO:"),
            ("TO:", "TO:"),
            ("> FADE OUT.", "FADE OUT."),
            (">FADE OUT", "FADE OUT"),
            ("> cut to:", "cut to:"),
            (">   padded   ", "padded"),
            ("> arrow > inside", "arrow > inside"),
        ],
    )
    def test_all_caps_to_colon_or_a_forced_arrow_is_a_transition(
        self, line: str, text: str
    ) -> None:
        assert syntax.transition(line) == text

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "cut to:",
            "Cut to:",
            "CUT To:",
            "CUT TO",
            "CUT TO: BLACK",
            "FADE IN:",
            "FADE OUT.",
            "123:",
            ":",
            ">",
            ">   ",
            "> THE END <",
            ">THE END<",
            "> <",
            "><",
            "Mara goes TO:",
            "!CUT TO:",
            "@CUT TO:",
            "~CUT TO:",
            ".CUT TO:",
            "#CUT TO:",
            "=CUT TO:",
            "  !CUT TO:",
        ],
    )
    def test_anything_else_is_not_a_transition(self, line: str) -> None:
        assert syntax.transition(line) is None


class TestCentered:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("> THE END <", "THE END"),
            (">THE END<", "THE END"),
            ("  >  A  <  ", "A"),
            ("> a < b <", "a < b"),
            ("> a > b <", "a > b"),
        ],
    )
    def test_text_between_an_arrow_and_a_closing_arrow_is_centered(
        self, line: str, text: str
    ) -> None:
        assert syntax.centered(line) == text

    @pytest.mark.parametrize(
        "line", ["", "> <", "><", ">x", "x<", "> text", "text <", "<x>", "THE END", ">  \t<"]
    )
    def test_anything_else_is_not_centered(self, line: str) -> None:
        assert syntax.centered(line) is None


class TestSection:
    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("# Act one", (1, "Act one")),
            ("## Sequence 2", (2, "Sequence 2")),
            ("###x", (3, "x")),
            ("  # indented  ", (1, "indented")),
            ("#hashtag", (1, "hashtag")),
            ("# a # b", (1, "a # b")),
            ("#12#", (1, "12#")),
        ],
    )
    def test_hashes_set_the_depth_and_the_rest_is_the_title(
        self, line: str, expected: tuple[int, str]
    ) -> None:
        assert syntax.section(line) == expected

    @pytest.mark.parametrize("line", ["", "#", "# ", "###", "###   ", "a # b", "!# x", "# a\nb"])
    def test_hashes_alone_or_not_first_are_not_a_section(self, line: str) -> None:
        assert syntax.section(line) is None


class TestSynopsis:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("= Mara returns.", "Mara returns."),
            ("=x", "x"),
            ("  =  padded ", "padded"),
            ("= a = b", "a = b"),
        ],
    )
    def test_one_equals_sign_and_text_are_a_synopsis(self, line: str, text: str) -> None:
        assert syntax.synopsis(line) == text

    @pytest.mark.parametrize(
        "line", ["", "=", "= ", "== x", "==", "===", "a = b", "!= x", "= a\nb"]
    )
    def test_anything_else_is_not_a_synopsis(self, line: str) -> None:
        assert syntax.synopsis(line) is None


class TestPageBreak:
    @pytest.mark.parametrize("line", ["===", "=====", "  ===  ", "=" * 40])
    def test_three_or_more_equals_signs_alone_are_a_page_break(self, line: str) -> None:
        assert syntax.is_page_break(line) is True

    @pytest.mark.parametrize("line", ["", "=", "==", "== =", "=== x", "x ===", "---", "= = ="])
    def test_anything_else_is_not(self, line: str) -> None:
        assert syntax.is_page_break(line) is False


class TestLyric:
    @pytest.mark.parametrize(
        ("line", "text"),
        [("~La la", "La la"), ("~ La la", "La la"), ("~", ""), ("  ~x  ", "x"), ("~~x", "~x")],
    )
    def test_a_tilde_marks_a_lyric_and_the_rest_is_sung(self, line: str, text: str) -> None:
        assert syntax.lyric(line) == text

    @pytest.mark.parametrize("line", ["", "x~", "La la", " (~)"])
    def test_a_line_without_a_leading_tilde_is_not_a_lyric(self, line: str) -> None:
        assert syntax.lyric(line) is None


class TestParenthetical:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("(beat)", "beat"),
            ("( beat )", "beat"),
            ("  (beat)  ", "beat"),
            ("(a) (b)", "a) (b"),
            ("((x))", "(x)"),
        ],
    )
    def test_a_line_in_brackets_is_a_parenthetical(self, line: str, text: str) -> None:
        assert syntax.parenthetical(line) == text

    @pytest.mark.parametrize("line", ["", "()", "( )", "(beat", "beat)", "beat", "(beat) and more"])
    def test_anything_else_is_not(self, line: str) -> None:
        assert syntax.parenthetical(line) is None


class TestForcedAction:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("!text", "text"),
            ("  !text", "text"),
            ("!", ""),
            ("! text", " text"),
            ("!!x", "!x"),
            ("!text  ", "text  "),
        ],
    )
    def test_an_exclamation_mark_first_is_dropped(self, line: str, text: str) -> None:
        assert syntax.forced_action(line) == text

    @pytest.mark.parametrize("line", ["", "text!", "text", " . !"])
    def test_a_line_without_one_first_is_not_forced(self, line: str) -> None:
        assert syntax.forced_action(line) is None


class TestActionText:
    @pytest.mark.parametrize(
        ("line", "text"),
        [
            ("Mara waits.", "Mara waits."),
            ("Mara waits.   ", "Mara waits."),
            ("\tMara waits.", "    Mara waits."),
            ("  Mara waits.", "  Mara waits."),
            ("a\tb", "a    b"),
            ("a\t\tb\t", "a        b"),
            ("", ""),
            (f"{ZHE_SMALL}\t", ZHE_SMALL),
        ],
    )
    def test_tabs_become_four_spaces_and_the_end_is_trimmed(self, line: str, text: str) -> None:
        assert syntax.action_text(line) == text


class TestLongLines:
    """Whitespace runs and repeats that would make a careless pattern quadratic stay quick."""

    @pytest.mark.parametrize("size", [200_000])
    def test_a_long_run_of_whitespace_inside_a_line_is_read_in_one_pass(self, size: int) -> None:
        gap = " " * size
        results = [
            syntax.heading(f"INT. A{gap}B"),
            syntax.heading(f"INT. A{gap}#1"),
            syntax.centered(f">x{gap}y"),
            syntax.transition(f">x{gap}y"),
            syntax.section(f"#{gap}"),
            syntax.synopsis(f"={gap}x"),
            syntax.cue(f"A{gap}B"),
        ]

        assert [result is None for result in results] == [
            False,
            False,
            True,
            False,
            True,
            False,
            True,
        ]

    @pytest.mark.parametrize("size", [200_000])
    def test_many_hashes_are_read_in_one_pass(self, size: int) -> None:
        assert (syntax.section("#" * size), syntax.heading("INT. A" + "#a" * size)) == (
            None,
            Heading("INT. A" + "#a" * size, None),
        )


class TestCue:
    @pytest.mark.parametrize(
        "name",
        [
            "MARA",
            "MR. SMITH",
            "O'BRIEN",
            f"O{CURLY}BRIEN",
            "2ND OFFICER",
            "R2D2",
            "JOHN-PAUL",
            "AT&T REP",
            "A/B",
            "MARA #2",
            "A",
            f"{ZHE}\N{CYRILLIC CAPITAL LETTER A}",
            "THE VOICE.",
        ],
    )
    def test_a_short_all_caps_line_is_a_name(self, name: str) -> None:
        assert syntax.cue(name) == Cue(name, None, False)

    @pytest.mark.parametrize(
        ("line", "name", "extension"),
        [
            ("MARA (V.O.)", "MARA", "(V.O.)"),
            ("MARA(V.O.)", "MARA", "(V.O.)"),
            ("MARA (V.O.) (CONT'D)", "MARA", "(V.O.) (CONT'D)"),
            ("MARA (V.O.)(CONT'D)", "MARA", "(V.O.)(CONT'D)"),
            ("MARA (V.O.)   (CONT'D)", "MARA", "(V.O.)   (CONT'D)"),
            ("MARA (V.O.) ()", "MARA", "(V.O.) ()"),
            ("MARA (cont'd)", "MARA", "(cont'd)"),
            ("MARA ()", "MARA", "()"),
            ("MARA   (O.S.)   ", "MARA", "(O.S.)"),
        ],
    )
    def test_brackets_after_the_name_are_an_extension(
        self, line: str, name: str, extension: str
    ) -> None:
        assert syntax.cue(line) == Cue(name, extension, False)

    @pytest.mark.parametrize(
        ("line", "name", "extension"),
        [
            ("MARA ^", "MARA", None),
            ("MARA^", "MARA", None),
            ("MARA (V.O.)^", "MARA", "(V.O.)"),
            ("MARA (V.O.) ^", "MARA", "(V.O.)"),
            ("@McCLANE ^", "McCLANE", None),
        ],
    )
    def test_a_caret_at_the_end_marks_dual_dialogue(
        self, line: str, name: str, extension: str | None
    ) -> None:
        assert syntax.cue(line) == Cue(name, extension, True)

    @pytest.mark.parametrize(
        ("line", "name", "extension"),
        [
            ("@McCLANE", "McCLANE", None),
            ("@mara", "mara", None),
            ("@ Mara", "Mara", None),
            ("@MARA (O.S.)", "MARA", "(O.S.)"),
            ("@Mara Jones, Jr.", "Mara Jones, Jr.", None),
            ("@mara: hello", "mara: hello", None),
        ],
    )
    def test_an_at_sign_forces_a_name_whatever_its_case(
        self, line: str, name: str, extension: str | None
    ) -> None:
        assert syntax.cue(line) == Cue(name, extension, False)

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "   ",
            "Mara",
            "mara",
            "MARA says",
            "MaRA",
            "23",
            "MARA:",
            "SUPER: 3 DAYS LATER",
            "STOP!",
            "WHAT?",
            "HE RUNS, FALLS",
            "-MARA",
            "_MARA",
            "(V.O.)",
            "^",
            "MARA (V.O.",
            "MARA V.O.)",
            "MARA (V.O.) X",
            "MARA (A) (B",
            "MARA (A (B))",
            "MARA (A (B)",
            "MARA ((A))",
            "MARA^ (V.O.)",
            "MARA\tJONES",
            "R2d2",
            "@",
            "@  ",
            "@(V.O.)",
            "@^",
            "@MARA)",
            "@MA(RA",
            "@A^B",
            "@MARA^^",
        ],
    )
    def test_anything_else_is_not_a_cue(self, line: str) -> None:
        assert syntax.cue(line) is None

    def test_a_name_of_the_longest_allowed_length_is_a_cue(self) -> None:
        assert syntax.cue("A" * CUE_LIMIT) == Cue("A" * CUE_LIMIT, None, False)

    @pytest.mark.parametrize("line", ["A" * (CUE_LIMIT + 1), "@" + "a" * CUE_LIMIT])
    def test_a_longer_line_is_action(self, line: str) -> None:
        assert syntax.cue(line) is None

    def test_the_length_counts_the_stripped_line(self) -> None:
        assert syntax.cue("  " + "A" * CUE_LIMIT + "  ") is not None
