"""Checks a caption file against a second transcription of the voice: cards with a word the
re-transcription does not hear are flagged, with their times."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from ffkit.captionwords import Word, fold
from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

SIMILARITY_MIN = 0.8
SLACK_S = 0.15
_TAGS = re.compile(r"\{[^}]*\}")
_POP = re.compile(r"\\fscx\d+")
_DIALOGUE = re.compile(
    r"Dialogue:\s*\d+,([\d:.]+),([\d:.]+),[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,(.*)$"
)


class CaptionFileError(FfkitError):
    """A caption file that cannot be read back; the message names it."""


@dataclass(frozen=True)
class ShownCard:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Flag:
    card: ShownCard
    number: int
    heard: str
    unmatched: tuple[str, ...]


def _seconds(text: str) -> float:
    hours, minutes, seconds = text.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def read_cards(path: Path) -> list[ShownCard]:
    """The cards of an ASS file: events are joined into one card from an event that carries the
    first-word pop (or whose text changes) up to the next such event."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as error:
        raise CaptionFileError(f"cannot read the caption file {path}: {error}") from error
    cards: list[ShownCard] = []
    for line in lines:
        match = _DIALOGUE.match(line)
        if match is None:
            continue
        start, end, raw = _seconds(match.group(1)), _seconds(match.group(2)), match.group(3)
        text = _TAGS.sub("", raw).strip()
        starts_card = bool(_POP.search(raw)) or not cards or cards[-1].text != text
        if starts_card:
            cards.append(ShownCard(start, end, text))
        else:
            cards[-1] = ShownCard(cards[-1].start, end, text)
    if not cards:
        raise CaptionFileError(f"{path} holds no Dialogue event")
    return cards


def _best(word: str, heard: list[str]) -> float:
    return max((SequenceMatcher(None, word, each).ratio() for each in heard), default=0.0)


def compare(
    cards: list[ShownCard], heard: list[Word], similarity_min: float = SIMILARITY_MIN
) -> list[Flag]:
    """A card is flagged when one of its words has no close match among the words heard while it
    was on screen. Words heard but not shown are not flagged: card edges are fuzzy."""
    flags = []
    for number, card in enumerate(cards, start=1):
        spoken = [
            word.text
            for word in heard
            if card.start - SLACK_S <= (word.start + word.end) / 2 <= card.end + SLACK_S
        ]
        keys = [fold(each) for each in spoken]
        missing = tuple(
            each for each in card.text.split() if _best(fold(each), keys) < similarity_min
        )
        if missing:
            flags.append(Flag(card, number, " ".join(spoken), missing))
    return flags


def stamp(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def report(flags: list[Flag], total: int) -> str:
    lines = [f"{len(flags)} of {total} cards disagree with the second transcription"]
    for flag in flags:
        lines.append(
            f"  card {flag.number} at {stamp(flag.card.start)}-{stamp(flag.card.end)}: "
            f"shown {flag.card.text!r}, heard {flag.heard!r}; "
            f"no match for {' '.join(flag.unmatched)}"
        )
    lines.append(
        "A flag is a place to listen, not a verdict: soft word endings and a second model's own "
        "errors give false alarms. Listen to the voice at each flagged time. This check reads the "
        "voice alone; a check on the final mix is still worth running for real masking by the "
        "music."
    )
    return "\n".join(lines)
