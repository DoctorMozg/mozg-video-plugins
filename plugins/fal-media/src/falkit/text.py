"""Text from files and the web is data: it is made printable before a person sees it."""

from __future__ import annotations

import json
import shlex
from collections.abc import Mapping

# A line made from data can be endless, so it is cut to this many characters.
MAX_MESSAGE = 240
# A value quoted inside a message needs only enough characters to be recognised.
QUOTE_LIMIT = 60
_ELLIPSIS = "..."


def one_line(text: str) -> str:
    """Folds whitespace and shows control characters as `?`, so data cannot steer a terminal."""
    return "".join(char if char.isprintable() else "?" for char in " ".join(text.split()))


def clipped(text: str, limit: int = MAX_MESSAGE) -> str:
    """`one_line`, cut to `limit` characters with three dots as the last ones."""
    if limit < len(_ELLIPSIS) + 1:
        raise ValueError(f"limit must be at least {len(_ELLIPSIS) + 1}, got {limit}")
    text = one_line(text)
    return text if len(text) <= limit else text[: limit - len(_ELLIPSIS)] + _ELLIPSIS


def quoted(value: object, limit: int = QUOTE_LIMIT) -> str:
    """`repr` of a value that came from data, folded and cut, for a message that quotes it."""
    return clipped(repr(value), limit)


def shell_word(text: str) -> str:
    """The text as one word of a command line that a message suggests, as it is when readable."""
    return shlex.quote(text if text.isprintable() else one_line(text))


def exact_json(
    values: Mapping[str, object], *, sort_keys: bool = False, indent: int | None = 2
) -> str:
    """JSON that keeps readable text and escapes unprintable marks; with no indent, one line."""
    if not isinstance(values, Mapping):
        raise ValueError(f"values must be a mapping, got {quoted(values)}")
    text = json.dumps(values, indent=indent, ensure_ascii=False, sort_keys=sort_keys)
    return "".join(c if c.isprintable() or c == "\n" else json.dumps(c)[1:-1] for c in text)
