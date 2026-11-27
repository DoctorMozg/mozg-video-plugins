"""JSON Schema patterns are ECMA-262 expressions; Python's engine reads them after a fix-up."""

from __future__ import annotations

import re
import warnings

# What ECMA-262 counts as white space for `\s`; Python's own set differs at both ends.
_SPACE = (
    "\t\n\v\f\r \N{NO-BREAK SPACE}\N{OGHAM SPACE MARK}\N{EN QUAD}-\N{HAIR SPACE}"
    "\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}\N{NARROW NO-BREAK SPACE}"
    "\N{MEDIUM MATHEMATICAL SPACE}\N{IDEOGRAPHIC SPACE}\N{ZERO WIDTH NO-BREAK SPACE}"
)
# The four line terminators of ECMA-262, which `.` does not match.
_LINE_ENDS = "\n\r\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}"
# Inside a class these open a set operation in Python and mean themselves in ECMA-262.
_CLASS_SYMBOLS = "[&~|"
# The only `(?` groups both dialects share: non-capturing, lookahead and lookbehind.
_GROUP_OPENERS = (":", "=", "!", "<=", "<!")


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """The pattern as ECMA-262 reads it, for `search`; one Python cannot read the same is refused.
    Python differs on `\\d`, `\\s`, `$` (matches before a final newline) and `.` (matches `\\r`).
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            return re.compile(_translate(pattern), re.ASCII)
    except (re.error, FutureWarning, ValueError) as error:
        raise ValueError(f"the pattern {pattern!r} cannot be read: {error}") from error


def _translate(pattern: str) -> str:
    out: list[str] = []
    in_class = False
    index = 0
    while index < len(pattern):
        char = pattern[index]
        step = 1
        if char == "\\":
            out.append(_escape(pattern[index + 1 : index + 2], in_class))
            step = 2
        elif in_class:
            in_class = char != "]"
            out.append("\\" + char if char in _CLASS_SYMBOLS else char)
        elif char == "[":
            _require_filled_class(pattern, index)
            in_class = True
            out.append(char)
        elif char == "(" and pattern[index + 1 : index + 2] == "?":
            _require_shared_group(pattern, index)
            out.append(char)
        elif char == "$":
            out.append(r"\Z")
        elif char == ".":
            out.append(f"[^{_LINE_ENDS}]")
        else:
            out.append(char)
        index += step
    return "".join(out)


def _escape(letter: str, in_class: bool) -> str:
    if letter == "s":
        return _SPACE if in_class else f"[{_SPACE}]"
    if letter == "S":
        if in_class:
            raise ValueError(r"\S inside a character class cannot be translated to Python")
        return f"[^{_SPACE}]"
    if letter in ("A", "Z"):
        raise ValueError(rf"\{letter} is an anchor of Python, not an escape of ECMA-262")
    return "\\" + letter


def _require_filled_class(pattern: str, index: int) -> None:
    # ECMA-262 reads `[]` as an empty set and `[^]` as any character; Python reads a literal `]`.
    after = pattern[index + 1 :]
    if after.removeprefix("^").startswith("]"):
        raise ValueError("an empty character class reads differently in Python and ECMA-262")


def _require_shared_group(pattern: str, index: int) -> None:
    if not pattern[index + 2 :].startswith(_GROUP_OPENERS):
        raise ValueError(
            f"the group at position {index} is Python syntax or a named group, which ECMA-262 "
            "patterns of the contracts do not use"
        )
