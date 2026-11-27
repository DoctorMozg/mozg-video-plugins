"""Text from files and tools is data: shown on one safe line, compared in one folded form."""

from __future__ import annotations

import re

# A line made from data can be endless, so it is cut to this many characters.
MAX_MESSAGE = 240
# How much of an id, a name or a phrase taken from a package one message shows.
SHOWN_LIMIT = 60
_ELLIPSIS = "..."

# Word processors type a curly mark for the apostrophe, so a name has two spellings.
_APOSTROPHES = str.maketrans(
    {
        "\N{LEFT SINGLE QUOTATION MARK}": "'",
        "\N{RIGHT SINGLE QUOTATION MARK}": "'",
        "\N{MODIFIER LETTER APOSTROPHE}": "'",
    }
)
# Letters and digits of any alphabet; an apostrophe inside a word keeps "don't" in one piece.
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_HYPHENATED_WORD = re.compile(r"[^\W_]+(?:['-][^\W_]+)*")
_ID_BREAKS = re.compile(r"[-_.]+")


def require_str(value: object, what: str) -> str:
    """The value itself when it is a string, even an empty one; else a ValueError naming `what`."""
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a string, got {value!r}")
    return value


def one_line(text: str) -> str:
    """Folds whitespace and shows control characters as `?`, so data cannot steer a terminal."""
    return "".join(char if char.isprintable() else "?" for char in " ".join(text.split()))


def counted(number: int, noun: str, plural: str | None = None) -> str:
    """`1 rule` or `3 rules`: an s is added unless there is exactly one or `plural` is given."""
    if number < 0:
        raise ValueError(f"a count cannot be negative, got {number}")
    if not noun.strip():
        raise ValueError("the noun to count cannot be empty")
    if plural is not None and not plural.strip():
        raise ValueError("the plural to count with cannot be empty")
    return f"{number} {noun}" if number == 1 else f"{number} {plural or noun + 's'}"


def _require_room(limit: int) -> None:
    if limit < len(_ELLIPSIS) + 1:
        raise ValueError(f"limit must be at least {len(_ELLIPSIS) + 1}, got {limit}")


def clipped(text: str, limit: int = MAX_MESSAGE) -> str:
    """`one_line`, cut to `limit` characters with three dots as the last ones."""
    _require_room(limit)
    text = one_line(text)
    return text if len(text) <= limit else text[: limit - len(_ELLIPSIS)] + _ELLIPSIS


def cut_middle(text: str, limit: int) -> str:
    """The text cut to `limit` characters with the middle left out, so a bad end stays in view.
    It is not folded: pass a repr, which spells out the newline or no-break space a reader must see.
    """
    _require_room(limit)
    text = require_str(text, "the text to cut")
    if len(text) <= limit:
        return text
    tail = (limit - len(_ELLIPSIS)) // 2
    return text[: limit - len(_ELLIPSIS) - tail] + _ELLIPSIS + text[len(text) - tail :]


def shown(text: str, limit: int = SHOWN_LIMIT) -> str:
    """A phrase from a package for a message: one line, cut short and quoted."""
    return repr(clipped(text, limit))


def title_of(package_id: str) -> str:
    """The id as a name for people: `harbour-morning` is `Harbour Morning`."""
    parts = [part for part in _ID_BREAKS.split(package_id) if part]
    return " ".join(part[:1].upper() + part[1:] for part in parts) or package_id


def is_blank(text: str | None) -> bool:
    """Nothing at all, or nothing but whitespace."""
    return text is None or not require_str(text, "the text to test").strip()


def folded(text: str) -> str:
    """The form two spellings are compared in: lower case, single spaces, straight apostrophes."""
    straight = require_str(text, "the text to fold").translate(_APOSTROPHES)
    return " ".join(straight.casefold().split())


def words(text: str, *, hyphenated: bool = False) -> list[str]:
    """The words of a text as written, apostrophes straightened; `words(folded(text))` compares.
    A hyphen splits a word unless `hyphenated`, which keeps `Mara-Jane` in one piece.
    """
    straight = require_str(text, "the text to split into words").translate(_APOSTROPHES)
    return (_HYPHENATED_WORD if hyphenated else _WORD).findall(straight)


def spelling_key(text: str) -> str:
    """The words of a term without case, hyphens or spacing, so `Close up` is `close-up`."""
    return " ".join(words(folded(text)))
