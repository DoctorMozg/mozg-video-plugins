"""JSON values as the input check sees them: their types, their equality and their text."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence

from falkit.text import QUOTE_LIMIT, clipped, quoted
from falkit.validate import is_number, is_whole

# A longer list of allowed values is cut, so that a message stays one line a person can read.
LISTED_VALUES = 16
# A run of whole numbers in a row this long is shown by its first two and its last: 4, 5, ..., 30.
MIN_RUN = 5
_ELLIPSIS = "..."
# Whole numbers as the schema writes them in an enum of texts: no sign but minus, no leading zero.
_WHOLE_TEXT = re.compile(r"0|-?[1-9][0-9]*")

_WORDS = {
    "object": "an object",
    "array": "an array",
    "string": "a string",
    "integer": "an integer",
    "number": "a number",
    "boolean": "true or false",
    "null": "null",
}
JSON_TYPES = tuple(_WORDS)


def json_types(value: object) -> tuple[str, ...]:
    """The JSON Schema types a value has: 5.0 is an integer and a number, a bool is neither."""
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("boolean",)
    if isinstance(value, str):
        return ("string",)
    if isinstance(value, Mapping):
        return ("object",)
    if isinstance(value, list | tuple):
        return ("array",)
    if is_whole(value) or (is_number(value) and float(value).is_integer()):
        return ("integer", "number")
    return ("number",) if is_number(value) else ()


def type_matches(value: object, name: str) -> bool:
    """A type name this module does not know matches nothing, so a typo cannot let a value in."""
    return name in json_types(value)


def json_equal(left: object, right: object) -> bool:
    """Equality as `enum` and `const` mean it: 1 equals 1.0, but a bool equals no number."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(
            json_equal(left[key], right[key]) for key in left
        )
    if isinstance(left, list | tuple) and isinstance(right, list | tuple):
        return len(left) == len(right) and all(
            json_equal(one, other) for one, other in zip(left, right, strict=True)
        )
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    return left is None and right is None


def distinct(values: Iterable[object]) -> tuple[object, ...]:
    """The values without repeats, in their order; values that are JSON-equal count as one."""
    kept: list[object] = []
    for value in values:
        if not any(json_equal(value, other) for other in kept):
            kept.append(value)
    return tuple(kept)


def shown(value: object) -> str:
    """The value as JSON text, cut short, for a message that quotes what was found."""
    try:
        text = json.dumps(value, ensure_ascii=False, default=repr)
    except (TypeError, ValueError):
        # A cycle, or a key JSON cannot spell: the message must still be made.
        text = repr(value)
    return clipped(text, QUOTE_LIMIT)


def type_words(names: Sequence[str]) -> str:
    """`a string or null`; a type name that is not one of JSON's seven is quoted as it stands."""
    return " or ".join(_WORDS.get(name) or quoted(name) for name in dict.fromkeys(names))


def _whole(value: object) -> int | None:
    if is_whole(value):
        return value
    if isinstance(value, str) and _WHOLE_TEXT.fullmatch(value):
        return int(value)
    return None


def _follows(left: object, right: object) -> bool:
    first, second = _whole(left), _whole(right)
    return first is not None and second == first + 1 and type(left) is type(right)


def _entries(values: Sequence[object]) -> list[str]:
    found: list[str] = []
    start = 0
    while start < len(values):
        end = start
        while end + 1 < len(values) and _follows(values[end], values[end + 1]):
            end += 1
        run = values[start : end + 1]
        if len(run) >= MIN_RUN:
            found += [shown(run[0]), shown(run[1]), _ELLIPSIS, shown(run[-1])]
        else:
            found += [shown(item) for item in run]
        start = end + 1
    return found


def values_text(values: Sequence[object], limit: int = LISTED_VALUES) -> str:
    """The allowed values on one line; whole numbers in a row and a list past `limit` are cut."""
    if not is_whole(limit) or limit < 1:
        raise ValueError(f"limit must be a whole number of 1 or more, got {quoted(limit)}")
    entries = _entries(values)
    if len(entries) > limit:
        entries = [*entries[:limit], f"{_ELLIPSIS} ({len(values)} in all)"]
    return ", ".join(entries)
