"""What `echo` and `printf` would print, so text written to a file can be scanned before it runs."""

from __future__ import annotations

import re
from collections.abc import Sequence

from dvrkit.shell_parse import Word

_SIMPLE_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    '"': '"',
    "'": "'",
}
_ESCAPE = re.compile(
    r"\\(?:x([0-9a-fA-F]{1,2})|u([0-9a-fA-F]{1,4})|U([0-9a-fA-F]{1,8})|0?([0-7]{1,3})|(.))",
    re.DOTALL,
)
_ECHO_FLAGS = re.compile(r"-[neE]+")
_CONVERSION = re.compile(r"%(?:%|[-+ #0]*\d*(?:\.\d+)?[diouxXeEfgGcsb])")


def unescape(text: str) -> str:
    """Resolve backslash escapes the way `printf` and `echo -e` do; unknown ones stay as written."""

    def replace(match: re.Match[str]) -> str:
        hex2, hex4, hex8, octal, other = match.groups()
        for digits, base in ((hex2, 16), (hex4, 16), (hex8, 16), (octal, 8)):
            if digits:
                try:
                    return chr(int(digits, base))
                except (ValueError, OverflowError):
                    return ""
        return _SIMPLE_ESCAPES.get(other, match.group())

    return _ESCAPE.sub(replace, text)


def echo_text(args: Sequence[Word], *, interpret_escapes: bool) -> str | None:
    """Output of `echo [-neE] words`, or None if a word is not fully known."""
    if any(word.dynamic for word in args):
        return None
    index, newline = 0, True
    while index < len(args) and _ECHO_FLAGS.fullmatch(args[index].text):
        flags = args[index].text[1:]
        newline = newline and "n" not in flags
        if "e" in flags:
            interpret_escapes = True
        if "E" in flags:
            interpret_escapes = False
        index += 1
    body = " ".join(word.text for word in args[index:])
    return (unescape(body) if interpret_escapes else body) + ("\n" if newline else "")


def printf_text(args: Sequence[Word]) -> str | None:
    """Output of `printf format args...`; the format is reused until the arguments run out."""
    if not args or any(word.dynamic for word in args):
        return None
    template = unescape(args[0].text)
    values = [word.text for word in args[1:]]
    pieces: list[str] = []
    while True:
        text, used = _one_pass(template, values)
        pieces.append(text)
        values = values[used:]
        if not values or used == 0:
            return "".join(pieces)


def _one_pass(template: str, values: Sequence[str]) -> tuple[str, int]:
    """Fill the conversions once; returns the text and how many arguments were used."""
    used = 0

    def convert(match: re.Match[str]) -> str:
        nonlocal used
        spec = match.group()
        if spec == "%%":
            return "%"
        value = values[used] if used < len(values) else ""
        used += 1
        return _convert(spec[-1], value)

    return _CONVERSION.sub(convert, template), used


def _convert(kind: str, value: str) -> str:
    if kind == "b":
        return unescape(value)
    if kind in "diouxX":
        try:
            return str(int(value, 0))
        except ValueError:
            return "0"
    return value
