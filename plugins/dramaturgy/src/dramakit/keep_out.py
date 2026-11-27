"""A thing the owner wants out of the picture, and the sentence that says what is there instead.

A prompt that names a thing, even to say it is out of frame, makes the generator draw it; so the
exporter cuts the clauses that name it and says what is there.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

LOG = logging.getLogger(__name__)

_SENTENCES = re.compile(r"((?<=[.!?])\s+)")
_CLAUSES = re.compile(r"([,;]\s+)")
_STOP = re.compile(r"[.!?]+$")


def _pattern(what: str) -> re.Pattern[str]:
    words = r"\s+".join(re.escape(word) for word in what.split())
    return re.compile(rf"(?<!\w){words}(?:'s|es|s)?(?!\w)", re.IGNORECASE)


@dataclass(frozen=True, kw_only=True)
class KeepOut:
    """What must not appear, and the sentence that says what is there in its place."""

    what: str
    instead: str

    def __post_init__(self) -> None:
        if not self.what.strip():
            raise ValueError("what must name the thing that is kept out, got blank text")
        if not self.instead.strip():
            raise ValueError(f"instead must say what is there in place of {self.what!r}, got blank")
        if self.names(self.instead):
            raise ValueError(f"instead names {self.what!r}, which would draw it: {self.instead!r}")

    def names(self, text: str) -> bool:
        return _pattern(self.what).search(text) is not None


def named_in(text: str, entries: Sequence[KeepOut]) -> tuple[KeepOut, ...]:
    """The entries whose thing the text names."""
    return tuple(each for each in entries if each.names(text))


def merged(*layers: Sequence[KeepOut]) -> tuple[KeepOut, ...]:
    """The entries of several layers, the place first and the shot last; a later layer that keeps
    out the same thing says what is there in its own words.
    """
    found: dict[str, KeepOut] = {}
    for layer in layers:
        for each in layer:
            found[each.what.casefold()] = each
    return tuple(found.values())


def scrub(text: str, entries: Sequence[KeepOut], *, say_instead: bool = True) -> str:
    """The text without the clauses that name a kept-out thing; each sentence that lost a clause
    is followed by the sentence that says what is there, once in the whole text. A text of facts
    for a judge is scrubbed with `say_instead` off, since it describes and does not prompt.
    """
    if not entries:
        return text
    protected = {each.instead for each in entries}
    body = text.rstrip()
    parts = _SENTENCES.split(body)
    said = {each.instead for each in entries if each.instead in text}
    out: list[tuple[str, str]] = []
    for index in range(0, len(parts), 2):
        sentence = parts[index]
        separator = parts[index + 1] if index + 1 < len(parts) else ""
        hit = [] if sentence in protected else named_in(sentence, entries)
        if not hit:
            out.append((sentence, separator))
            continue
        LOG.debug("a sentence naming %s is cut", [each.what for each in hit])
        added = [each.instead for each in hit if say_instead and each.instead not in said]
        said.update(added)
        replaced = " ".join(part for part in (_without_clauses(sentence, hit), *added) if part)
        if replaced:
            out.append((replaced, separator))
    joined = "".join(sentence + separator for sentence, separator in out[:-1])
    return joined + (out[-1][0] if out else "") + text[len(body) :]


def _without_clauses(sentence: str, entries: Sequence[KeepOut]) -> str:
    stop = _STOP.search(sentence)
    ending = stop.group() if stop else "."
    body = sentence[: stop.start()] if stop else sentence
    clauses = _CLAUSES.split(body)
    kept = [
        clauses[position]
        for position in range(0, len(clauses), 2)
        if not named_in(clauses[position], entries)
    ]
    if not kept:
        return ""
    joined = ", ".join(each.strip() for each in kept)
    first_dropped = bool(named_in(clauses[0], entries))
    return (joined[0].upper() + joined[1:] if first_dropped else joined) + ending
