"""Patterns as ECMA-262 reads them: where Python's `re` would let a text through, it must not."""

from __future__ import annotations

import pytest
from dramakit.schema_pattern import compile_pattern

NO_BREAK_SPACE = "\N{NO-BREAK SPACE}"
IDEOGRAPHIC_SPACE = "\N{IDEOGRAPHIC SPACE}"
BYTE_ORDER_MARK = "\N{ZERO WIDTH NO-BREAK SPACE}"
# Python's `\s` counts this control character as white space, ECMA-262 does not.
NEXT_LINE = chr(0x85)
ARABIC_THREE = "\N{ARABIC-INDIC DIGIT THREE}"
E_ACUTE = "\N{LATIN SMALL LETTER E WITH ACUTE}"

HASH = "^[0-9a-f]{64}$"
REVISIONED = r"^[^@\s]+@[^@\s]+$"
STAMP = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(\.\d+)?Z$"

SEARCHES = [
    pytest.param(
        "[0-9]+", "abc 12 def", True, id="a match is searched for, not demanded at the start"
    ),
    pytest.param("^[0-9]+$", "abc 12", False, id="anchors pin the whole text"),
    pytest.param(r"^\d+$", "123", True, id="ASCII digits"),
    pytest.param(r"^\d+$", ARABIC_THREE, False, id="an Arabic-Indic digit is no digit"),
    pytest.param(r"^\D$", ARABIC_THREE, True, id="an Arabic-Indic digit is a non-digit"),
    pytest.param(HASH, "a" * 64, True, id="exactly 64 hex digits"),
    pytest.param(HASH, "a" * 64 + "\n", False, id="a final newline is not the end of the text"),
    pytest.param(HASH, "a" * 63, False, id="one digit short"),
    pytest.param(REVISIONED, "seedance-2.5@1", True, id="a revisioned name"),
    pytest.param(REVISIONED, "seedance 2.5@1", False, id="a space inside a name"),
    pytest.param(REVISIONED, f"seedance{NO_BREAK_SPACE}2.5@1", False, id="a no-break space"),
    pytest.param(REVISIONED, f"seedance{IDEOGRAPHIC_SPACE}@1", False, id="an ideographic space"),
    pytest.param(REVISIONED, "seedance\n@1", False, id="a newline inside a name"),
    pytest.param(r"^\S+$", f"a{BYTE_ORDER_MARK}b", False, id="the byte order mark is white space"),
    pytest.param(r"^\S+$", f"a{NEXT_LINE}b", True, id="U+0085 is not white space"),
    pytest.param(r"^\s$", NEXT_LINE, False, id="U+0085 does not match \\s"),
    pytest.param(r"^a.b$", "axb", True, id="a dot matches a letter"),
    pytest.param(r"^a.b$", "a\rb", False, id="a dot stops at a carriage return"),
    pytest.param(r"^a.b$", "a\nb", False, id="a dot stops at a newline"),
    pytest.param(r"^a\.b$", "a.b", True, id="an escaped dot is a dot"),
    pytest.param(r"^a\.b$", "axb", False, id="an escaped dot is not any character"),
    pytest.param(r"^\w+$", f"caf{E_ACUTE}", False, id="\\w is ASCII"),
    pytest.param(r"^[[]$", "[", True, id="a bracket inside a class is itself"),
    pytest.param(r"^[a&&b]+$", "a&b", True, id="a set operator of Python is plain text"),
    pytest.param(r"^[a||b]+$", "a|b", True, id="a union sign of Python is plain text"),
    pytest.param(r"^[\d$]+$", "1$2", True, id="a dollar inside a class is itself"),
    pytest.param(r"^(?:ab)+$", "abab", True, id="a non-capturing group"),
    pytest.param(r"^a(?=b)", "ab", True, id="a lookahead"),
    pytest.param(r"^a(?!b)", "ab", False, id="a negative lookahead"),
    pytest.param(STAMP, "2026-10-25T12:00:00Z", True, id="a time stamp"),
    pytest.param(STAMP, "2026-13-25T12:00:00Z", False, id="a time stamp in month 13"),
    pytest.param(STAMP, "2026-10-25T12:00:00Z\n", False, id="a time stamp and a newline"),
]

UNREADABLE = [
    pytest.param("(?i)abc", id="inline flags"),
    pytest.param("(?P<name>a)", id="a Python named group"),
    pytest.param("(?<name>a)", id="an ECMA named group, which Python cannot read"),
    pytest.param(r"\Aabc", id="the Python anchor A"),
    pytest.param(r"abc\Z", id="the Python anchor Z"),
    pytest.param(r"[\S]", id="a negated class escape inside a class"),
    pytest.param("[]a", id="an empty class"),
    pytest.param("[^]", id="a class of anything"),
    pytest.param("(a", id="an unclosed group"),
    pytest.param("abc\\", id="a lone backslash"),
    pytest.param(r"\p{L}", id="a Unicode property"),
    pytest.param("a{2,1}", id="a quantifier that runs backwards"),
]


class TestSearching:
    @pytest.mark.parametrize(("pattern", "text", "found"), SEARCHES)
    def test_a_text_is_found_as_ecma_262_has_it(self, pattern: str, text: str, found: bool) -> None:
        assert (compile_pattern(pattern).search(text) is not None) is found


class TestUnreadablePatterns:
    @pytest.mark.parametrize("pattern", UNREADABLE)
    def test_a_construct_python_reads_differently_is_refused(self, pattern: str) -> None:
        with pytest.raises(ValueError, match="cannot be read"):
            compile_pattern(pattern)

    def test_the_refusal_names_the_pattern_and_the_reason(self) -> None:
        with pytest.raises(ValueError, match=r"'\(\?i\)abc' cannot be read: .*ECMA-262"):
            compile_pattern("(?i)abc")
