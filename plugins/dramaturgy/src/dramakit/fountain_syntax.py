"""What one line of a Fountain script says about the element it begins."""

from __future__ import annotations

import re
from dataclasses import dataclass

from dramakit.fountain import SCENE_NUMBER

# A cue is a short label, so a longer all-caps line is action and the cue match stays cheap.
MAX_CUE_CHARS = 80
TAB_WIDTH = 4

# EXT./INT is not on the syntax page, but writers use it as often as INT./EXT.
_SCENE_PREFIX = re.compile(
    r"(?:INT|EXT|EST|INT\.?/EXT|EXT\.?/INT|I/E)(?:\.|\s)\s*\S", re.IGNORECASE
)
# The opening of a heading alone, the longer forms first so that INT./EXT. is not cut after INT.
_SCENE_OPENER = re.compile(r"(?:INT\.?/EXT|EXT\.?/INT|I/E|INT|EXT|EST)(?:\.|\s)\s*", re.IGNORECASE)
# No whitespace is matched here: a long run of it would make the search quadratic.
_TRAILING_NUMBER = re.compile(rf"#(?P<number>{SCENE_NUMBER.pattern})#\Z")
_SECTION = re.compile(r"(?P<hashes>#+)(?!#)\s*(?P<text>\S.*)")
_SYNOPSIS = re.compile(r"=(?!=)\s*(?P<text>\S.*)")
_PAGE_BREAK = re.compile(r"={3,}")
_CUE_NAME = re.compile(r"[^\W_][\w .'\N{RIGHT SINGLE QUOTATION MARK}&/#-]*")
_EXTENSION = re.compile(r"\([^()]*\)(?:\s*\([^()]*\))*")
# Each of these forces some other element, so a line that opens with one is not a plain transition.
_FORCING_MARKS = ("!", "@", "~", ".", "#", "=")


@dataclass(frozen=True)
class Heading:
    text: str
    number: str | None


@dataclass(frozen=True)
class Cue:
    name: str
    extension: str | None
    dual: bool


def heading(line: str) -> Heading | None:
    """A scene heading: starts with INT, EXT or alike, or is forced with a period and a letter."""
    text = line.strip()
    if text.startswith(".") and text[1:2].isalnum():
        body = text[1:]
    elif _SCENE_PREFIX.match(text):
        body = text
    else:
        return None
    number = None
    found = _TRAILING_NUMBER.search(body)
    if found:
        number = found["number"]
        body = body[: found.start()].rstrip()
    return Heading(body, number)


def opener(heading_text: str) -> str:
    """The INT. or EXT. that opens the text of a heading, spaces after it included, or an empty
    string for a heading that is forced and has none.
    """
    found = _SCENE_OPENER.match(heading_text)
    return found[0] if found else ""


def transition(line: str) -> str | None:
    """A transition: all caps and ending in `TO:`, or forced with `>`; `>text<` is centered."""
    text = line.strip()
    if text.startswith(">"):
        body = text[1:].strip()
        return body if body and not text.endswith("<") else None
    if text.startswith(_FORCING_MARKS):
        return None
    return text if text.endswith("TO:") and _shouted(text) else None


def centered(line: str) -> str | None:
    text = line.strip()
    if text.startswith(">") and text.endswith("<"):
        return text[1:-1].strip() or None
    return None


def section(line: str) -> tuple[int, str] | None:
    """The depth and title of a line that begins with hashes."""
    found = _SECTION.fullmatch(line.strip())
    return (len(found["hashes"]), found["text"]) if found else None


def synopsis(line: str) -> str | None:
    found = _SYNOPSIS.fullmatch(line.strip())
    return found["text"] if found else None


def is_page_break(line: str) -> bool:
    return _PAGE_BREAK.fullmatch(line.strip()) is not None


def lyric(line: str) -> str | None:
    """The text after a tilde, which is empty for a tilde alone."""
    text = line.strip()
    return text[1:].strip() if text.startswith("~") else None


def parenthetical(line: str) -> str | None:
    text = line.strip()
    if text.startswith("(") and text.endswith(")"):
        return text[1:-1].strip() or None
    return None


def forced_action(line: str) -> str | None:
    """The text of a line that starts with `!`, which keeps it from being read as anything else."""
    text = line.lstrip()
    return text[1:] if text.startswith("!") else None


def action_text(line: str) -> str:
    """Tabs become spaces and the end is trimmed, but leading spaces stay as the syntax asks."""
    return line.replace("\t", " " * TAB_WIDTH).rstrip()


def cue(line: str) -> Cue | None:
    """A character cue: a forced `@name`, or a short all-caps name with an optional extension.
    Whether a line follows it, which makes it a cue, is for the caller to decide.
    """
    text = line.strip()
    if len(text) > MAX_CUE_CHARS:
        return None
    forced = text.startswith("@")
    if forced:
        text = text[1:].strip()
    dual = text.endswith("^")
    if dual:
        text = text[:-1].rstrip()
    split = _split_extension(text)
    if split is None or not _is_name(split[0], forced):
        return None
    return Cue(split[0], split[1], dual)


def _split_extension(text: str) -> tuple[str, str | None] | None:
    name, opener, rest = text.partition("(")
    if not opener:
        return text, None
    extension = opener + rest
    return (name.rstrip(), extension) if _EXTENSION.fullmatch(extension) else None


def _is_name(name: str, forced: bool) -> bool:
    if not name or any(char in name for char in ")^"):
        return False
    return forced or (_CUE_NAME.fullmatch(name) is not None and _shouted(name))


def _shouted(text: str) -> bool:
    """Whether the text has a letter and no lowercase one, as a name or a transition must."""
    return any(char.isalpha() for char in text) and not any(char.islower() for char in text)
