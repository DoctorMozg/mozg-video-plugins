"""The small pieces of wording the prompts are put together from."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

_STOPS = (".", "!", "?", "\N{HORIZONTAL ELLIPSIS}")


def tidy_number(value: float) -> int | float:
    """A whole number as an int, so a document says 16 and not 16.0."""
    return int(value) if float(value).is_integer() else value


def seconds_of(value: float) -> int | float:
    """A time in seconds to the millisecond, so sums of floats do not show their noise."""
    return tidy_number(round(value, 3))


def one_line_text(text: str) -> str:
    return " ".join(text.split())


def text_or_none(text: str | None) -> str | None:
    """The text on one line, or None when it is missing or only whitespace, which says nothing."""
    return None if text is None or not text.strip() else one_line_text(text)


def sentence(text: str) -> str:
    """The text as one sentence: on one line, and closed by a full stop unless it has a stop."""
    line = one_line_text(text)
    return line if line.endswith(_STOPS) else f"{line}."


def optional_sentence(text: str | None, label: str | None = None) -> list[str]:
    """One sentence for the text, led by its label; none when the text says nothing."""
    line = text_or_none(text)
    if line is None:
        return []
    return [sentence(line if label is None else f"{label}: {line}")]


def comma_list(parts: Iterable[str | None]) -> str:
    """The parts that say something, joined by commas."""
    return ", ".join(one_line_text(part) for part in parts if part and part.strip())


def tokens_phrase(tokens: Sequence[str]) -> str:
    """`@Image1`, `@Image1 and @Image2` or `@Image1, @Image2 and @Image3`; names read the same."""
    if len(tokens) <= 1:
        return "".join(tokens)
    return f"{', '.join(tokens[:-1])} and {tokens[-1]}"


def pronoun(count: int) -> str:
    return "it" if count == 1 else "them"


def capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]


def mid_sentence(name: str) -> str:
    """A name inside a sentence: the article of a name such as `The fisherman` is not capital."""
    return f"the {name[4:]}" if name.startswith("The ") else name


_NO_ARTICLE = ("the ", "his ", "her ", "their ", "its ", "my ", "your ", "our ", "this ", "that ")


def prop_called(name: str) -> str:
    """`the wooden bat` for `Wooden bat`; a name that starts with an acronym keeps its capitals."""
    name = mid_sentence(name)
    if name.startswith(_NO_ARTICLE):
        return name
    keeps_capitals = len(name) > 1 and name[1].isupper()
    return f"the {name if keeps_capitals else name[:1].lower() + name[1:]}"


def possessive(name: str) -> str:
    """`Mara's`, and `the dancers'` for a name that ends in s."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"
