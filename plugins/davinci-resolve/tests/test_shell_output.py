"""echo and printf rendering: what ends up in a file when a script is written from the shell."""

from __future__ import annotations

import pytest
from dvrkit.shell_output import echo_text, printf_text, unescape
from dvrkit.shell_parse import Word, parse_shell


def args(text: str) -> list[Word]:
    """Arguments of the first command in `text`, after the command name."""
    return list(parse_shell(text).commands[0].words[1:])


class TestUnescape:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (r"a\nb", "a\nb"),
            (r"a\tb", "a\tb"),
            (r"a\\b", "a\\b"),
            (r"say \"hi\"", 'say "hi"'),
            (r"\x41\x4a", "AJ"),
            (r"\101", "A"),
            (r"\0101", "A"),
            (r"é", "é"),
            (r"\U0001F600", "😀"),
            (r"\0", "\0"),
            (r"\q", r"\q"),
            ("trailing\\", "trailing\\"),
            ("plain", "plain"),
            ("", ""),
        ],
    )
    def test_escapes(self, text: str, expected: str) -> None:
        assert unescape(text) == expected

    def test_an_out_of_range_code_point_vanishes_instead_of_crashing(self) -> None:
        assert unescape(r"a\UFFFFFFFFb") == "ab"


class TestEcho:
    @pytest.mark.parametrize("escapes", [False, True])
    def test_plain_words_end_with_a_newline(self, escapes: bool) -> None:
        assert echo_text(args("echo hello   world"), interpret_escapes=escapes) == "hello world\n"

    def test_n_drops_the_newline(self) -> None:
        assert echo_text(args("echo -n hi"), interpret_escapes=False) == "hi"

    def test_a_bare_echo_prints_a_newline(self) -> None:
        assert echo_text(args("echo"), interpret_escapes=False) == "\n"

    def test_the_shell_default_decides_about_escapes(self) -> None:
        words = args(r"echo 'a\nb'")
        assert echo_text(words, interpret_escapes=False) == "a\\nb\n"
        assert echo_text(words, interpret_escapes=True) == "a\nb\n"

    def test_e_and_capital_e_override_the_default(self) -> None:
        assert echo_text(args(r"echo -e 'a\nb'"), interpret_escapes=False) == "a\nb\n"
        assert echo_text(args(r"echo -E 'a\nb'"), interpret_escapes=True) == "a\\nb\n"

    def test_flags_combine(self) -> None:
        assert echo_text(args(r"echo -ne 'a\tb'"), interpret_escapes=False) == "a\tb"

    def test_a_word_that_only_looks_like_a_flag_is_printed(self) -> None:
        assert echo_text(args("echo -x -nope"), interpret_escapes=False) == "-x -nope\n"

    def test_flags_after_the_first_word_are_text(self) -> None:
        assert echo_text(args("echo hi -n"), interpret_escapes=False) == "hi -n\n"

    def test_an_unknown_word_makes_the_output_unknown(self) -> None:
        assert echo_text(args("echo $UNSET"), interpret_escapes=False) is None


class TestPrintf:
    def test_the_format_is_the_output(self) -> None:
        assert printf_text(args(r"printf 'import x\nprint(1)\n'")) == "import x\nprint(1)\n"

    def test_the_format_is_reused_for_extra_arguments(self) -> None:
        assert printf_text(args(r"printf '%s\n' a b c")) == "a\nb\nc\n"

    def test_missing_arguments_print_as_empty(self) -> None:
        assert printf_text(args("printf '[%s|%s]' a")) == "[a|]"

    def test_a_format_without_conversions_ignores_extra_arguments(self) -> None:
        assert printf_text(args(r"printf 'hi\n' a b")) == "hi\n"

    def test_percent_percent_is_a_percent(self) -> None:
        assert printf_text(args("printf '100%%'")) == "100%"

    def test_b_reads_escapes_in_the_argument(self) -> None:
        assert printf_text(args(r"printf '%b' 'a\nb'")) == "a\nb"

    def test_s_leaves_escapes_in_the_argument_alone(self) -> None:
        assert printf_text(args(r"printf '%s' 'a\nb'")) == "a\\nb"

    @pytest.mark.parametrize(("value", "expected"), [("42", "42"), ("0x1f", "31"), ("abc", "0")])
    def test_numbers(self, value: str, expected: str) -> None:
        assert printf_text(args(f"printf '%d' {value}")) == expected

    def test_widths_and_flags_are_accepted(self) -> None:
        assert printf_text(args("printf '%-5s|%05d' a 7")) == "a|7"

    def test_no_arguments_at_all_is_unknown(self) -> None:
        assert printf_text([]) is None

    def test_an_unknown_word_makes_the_output_unknown(self) -> None:
        assert printf_text(args("printf '%s' $UNSET")) is None
