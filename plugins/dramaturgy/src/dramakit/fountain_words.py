"""The words that a Fountain script prints, each with its line, and where two such lists part."""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.fountain import NOT_PRINTED, Kind, Script
from dramakit.fountain_syntax import opener
from dramakit.text import words

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Word:
    """A printed word as it is written, and the line of the file it stands on (0 when unknown)."""

    text: str
    line: int
    # An INT or EXT that opens a scene heading: it makes the line a heading and may be added.
    opens_heading: bool = False

    @property
    def key(self) -> str:
        """The form two words are compared in: case does not make a different word."""
        return self.text.casefold()


@dataclass(frozen=True)
class Differs:
    """Both lists have a word at `index`, counted from 0, and the two are not the same word."""

    index: int
    script: Word
    source: Word


@dataclass(frozen=True)
class Stops:
    """The script ended at `index`, where the source still has a word."""

    index: int
    source: Word


@dataclass(frozen=True)
class GoesOn:
    """The source ended at `index`, where the script still has a word."""

    index: int
    script: Word


Parting = Differs | Stops | GoesOn


def printed_words(script: Script) -> list[Word]:
    """Every word of the elements the script prints, in order. Markup, scene numbers, notes,
    boneyards, sections and the title page are not words of the script, and nor is punctuation.
    """
    found: list[Word] = []
    for element in script.elements:
        if element.kind in NOT_PRINTED:
            continue
        for row in element.rows():
            # The same word can be typed with a letter and an accent or with one composed letter.
            composed = unicodedata.normalize("NFC", row.text)
            lead = opener(composed) if element.kind is Kind.SCENE_HEADING else ""
            found.extend(Word(word, row.line, opens_heading=True) for word in words(lead))
            found.extend(Word(word, row.line) for word in words(composed[len(lead) :]))
    return found


def drop_added_openers(script: Sequence[Word], source: Sequence[Word]) -> list[Word]:
    """The words of the script without the INT or EXT of a heading where the source has a plain
    word. Heading markup is form, so a writer may add it to a line the user wrote plain; an opener
    that stands against another opener, or against the same word, stays: EXT for INT is a change.
    """
    kept: list[Word] = []
    # The place in the source that the next kept word of the script is read against.
    place = 0
    for word in script:
        if word.opens_heading and not _answered(word, source, place):
            continue
        kept.append(word)
        place += 1
    if len(kept) < len(script):
        LOG.debug("%d added heading openers are not counted as words", len(script) - len(kept))
    return kept


def _answered(opener_word: Word, source: Sequence[Word], place: int) -> bool:
    """Whether the source has an opener or the same word where the opener of the script stands."""
    if place >= len(source):
        return False
    there = source[place]
    return there.opens_heading or there.key == opener_word.key


def first_parting(script: Sequence[Word], source: Sequence[Word]) -> Parting | None:
    """The first place where the script does not read as the source, or None where it does."""
    for index, (kept, wanted) in enumerate(zip(script, source, strict=False)):
        if kept.key != wanted.key:
            return Differs(index, kept, wanted)
    shared = min(len(script), len(source))
    if len(script) > shared:
        return GoesOn(shared, script[shared])
    if len(source) > shared:
        return Stops(shared, source[shared])
    return None
