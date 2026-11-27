"""Caption cards: words cut into short groups on the output timeline, and the ASS events that
show them with the spoken word highlighted."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from ffkit.assfile import AssWriter, StyleSheet, TextStyle, ass_override_colour
from ffkit.captionwords import Word
from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

# Measured on one reel, probed on 10 languages (2026-11-19, captions.md); options set all three.
MAX_WORDS = 4
MAX_CHARS = 14
PAUSE_S = 0.6
HOLD_S = 0.35
MIN_EVENT_S = 0.02
SENTENCE_END = re.compile(r"[.!?…]+$")
# Edge punctuation goes, but a sign that belongs to its number stays: "$5", "96%".
_SHOWN_EDGES = re.compile(r"^(?:(?![$€£¥₹₽]\d)[^\w])+|(?:(?<!\d)[%‰]|[^\w%‰])+$")
NO_END_LISTS = Path(__file__).resolve().parents[2] / "data" / "card_no_end"


class WindowError(FfkitError):
    """A windows file that cannot be used; the message names it."""


@dataclass(frozen=True)
class Window:
    source_in: float
    source_out: float
    offset: float

    def contains(self, moment: float) -> bool:
        return self.source_in <= moment < self.source_out

    def to_output(self, moment: float) -> float:
        return self.offset + moment - self.source_in

    @property
    def output_end(self) -> float:
        return self.to_output(self.source_out)


def load_windows(path: Path) -> list[Window]:
    """`[[source_in, source_out], ...]` in output order, as the windows of a built edit."""
    try:
        pairs = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise WindowError(f"cannot read the windows file {path}: {error}") from error
    if not isinstance(pairs, list):
        raise WindowError(f"{path}: expected a list of [source_in, source_out] pairs")
    windows, offset = [], 0.0
    for index, pair in enumerate(pairs):
        try:
            begin, end = float(pair[0]), float(pair[1])
        except (IndexError, KeyError, TypeError, ValueError) as error:
            raise WindowError(
                f"{path}: window {index} is not a [source_in, source_out] pair"
            ) from error
        if begin < 0 or end <= begin:
            raise WindowError(f"{path}: window {index} runs {begin:g} to {end:g} s")
        windows.append(Window(begin, end, offset))
        offset += end - begin
    return windows


@dataclass(frozen=True)
class Placed:
    """A word on the output timeline and the number of the window it was spoken in."""

    word: Word
    window: int


def place(words: list[Word], windows: list[Window] | None) -> list[Placed]:
    """Words in output time. A word belongs to the first window holding its midpoint and is
    clipped to it; words in no window are dropped. The result is in output order, which can differ
    from source order. Without windows the times are kept."""
    if windows is None:
        return [Placed(word, 0) for word in words]
    placed = []
    for word in words:
        middle = (word.start + word.end) / 2
        for number, window in enumerate(windows):
            if window.contains(middle):
                begin = window.to_output(max(word.start, window.source_in))
                end = window.to_output(min(word.end, window.source_out))
                placed.append(Placed(replace(word, start=begin, end=end), number))
                break
    placed.sort(key=lambda each: (each.window, each.word.start))
    dropped = len(words) - len(placed)
    if dropped:
        LOG.info("%d word(s) lie outside the windows and get no caption", dropped)
    return placed


def shown(text: str, upper: bool = True) -> str:
    """Punctuation cut from both edges, which captions read cleaner without, and by default
    uppercase."""
    bare = _SHOWN_EDGES.sub("", text)
    return bare.upper() if upper else bare


@cache
def load_no_end(language: str | None) -> frozenset[str]:
    """Words that must not end a card, from `data/card_no_end/<code>.json`; `language` may carry
    a region. A language without a file, or none, gives an empty set."""
    if not language:
        return frozenset()
    code = language.lower().split("-")[0].split("_")[0]
    path = NO_END_LISTS / f"{code}.json"
    if not path.is_file():
        LOG.info(
            "no card_no_end list for language %r; cards end wherever the limits put them", code
        )
        return frozenset()
    try:
        return frozenset(
            word.lower() for word in json.loads(path.read_text(encoding="utf-8"))["words"]
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise WindowError(f"cannot read the card word list {path}: {error}") from error


@dataclass(frozen=True)
class Card:
    words: tuple[Word, ...]
    texts: tuple[str, ...]
    window: int
    end: float

    @property
    def start(self) -> float:
        return self.words[0].start


class CardCutter:
    """Groups words into cards of at most `max_words` words and `max_chars` characters (spaces
    included). A card ends at a sentence end, at a pause, and at a window edge. A word longer
    than the limit gets a card of its own."""

    def __init__(
        self,
        max_words: int = MAX_WORDS,
        max_chars: int = MAX_CHARS,
        pause_s: float = PAUSE_S,
        cuts: list[float] | None = None,
        no_end: frozenset[str] = frozenset(),
    ) -> None:
        self.max_words, self.max_chars, self.pause_s = max_words, max_chars, pause_s
        self.no_end = no_end
        # Output times of the picture cuts: a card is split at each and hidden when one comes.
        self.cuts = sorted(cuts or [])

    def cut(self, placed: list[Placed], windows_end: dict[int, float] | None = None) -> list[Card]:
        groups = self._groups(placed)
        cards = []
        for number, group in enumerate(groups):
            window = group[0].window
            following = groups[number + 1] if number + 1 < len(groups) else None
            limit = (windows_end or {}).get(window, float("inf"))
            end = group[-1].word.end + HOLD_S
            after_start = [at for at in self.cuts if at > group[0].word.start + MIN_EVENT_S]
            if after_start:
                end = min(end, after_start[0])
            if following is not None and following[0].window == window:
                end = min(end, following[0].word.start)
            cards.append(
                Card(
                    tuple(each.word for each in group),
                    tuple(shown(each.word.text) for each in group),
                    window,
                    min(end, limit),
                )
            )
        return cards

    def _groups(self, placed: list[Placed]) -> list[list[Placed]]:
        kept = [each for each in placed if shown(each.word.text)]
        groups: list[list[Placed]] = []
        for each in kept:
            if groups and self._joins(groups[-1], each):
                groups[-1].append(each)
            else:
                groups.append([each])
        return self._without_dangling(groups) if self.no_end else groups

    def _without_dangling(self, groups: list[list[Placed]]) -> list[list[Placed]]:
        """Moves a word that must not end a card to the front of the next card when the limits,
        the window, the cuts, the pauses and the sentence ends allow it."""
        for number in range(len(groups) - 1):
            group, following = groups[number], groups[number + 1]
            while group and shown(group[-1].word.text, upper=False).lower() in self.no_end:
                if not self._moves(group[-1], following):
                    break
                following.insert(0, group.pop())
        return [group for group in groups if group]

    def _moves(self, last: Placed, following: list[Placed]) -> bool:
        if len(following) >= self.max_words or not self._joins([last], following[0]):
            return False
        return self._fits([last, *following])

    def _fits(self, group: list[Placed]) -> bool:
        return (
            len(group) <= self.max_words
            and len(" ".join(shown(member.word.text) for member in group)) <= self.max_chars
        )

    def _cut_between(self, first: Word, second: Word) -> bool:
        before, after = (first.start + first.end) / 2, (second.start + second.end) / 2
        return any(before < at <= after for at in self.cuts)

    def _joins(self, group: list[Placed], each: Placed) -> bool:
        last = group[-1]
        if each.window != last.window or len(group) >= self.max_words:
            return False
        if self._cut_between(last.word, each.word):
            return False
        if SENTENCE_END.search(last.word.text) or each.word.start - last.word.end > self.pause_s:
            return False
        return self._fits([*group, each])


class CardWriter:
    """Turns cards into ASS events: one event for each word, the spoken word in the highlight
    colour, and a scale pop on the first word of a card."""

    def __init__(self, sheet: StyleSheet, style: TextStyle, highlight: str | None = None) -> None:
        self._sheet, self._style = sheet, style
        self._highlight = highlight or style.highlight
        if self._highlight is None:
            raise FfkitError(
                f"style {style.name!r} has no highlight colour; pass --highlight #RRGGBB"
            )

    POP_TAG = r"\fscx{0}\fscy{0}\t(0,{1},\fscx100\fscy100)"

    def write(self, cards: list[Card]) -> AssWriter:
        writer = AssWriter(self._sheet)
        for card in cards:
            self._card(writer, card)
        return writer

    def _card(self, writer: AssWriter, card: Card) -> None:
        texts = card.texts
        if self._style.text_case == "keep":
            texts = tuple(shown(each.text, upper=False) for each in card.words)
        on = ass_override_colour(self._highlight or "")
        off = ass_override_colour(self._style.primary)
        for index, word in enumerate(card.words):
            start = word.start
            end = card.words[index + 1].start if index + 1 < len(card.words) else card.end
            if end - start < MIN_EVENT_S:
                continue
            text = " ".join(
                f"{{\\c{on}}}{each}{{\\c{off}}}" if i == index else each
                for i, each in enumerate(texts)
            )
            pop = ""
            if index == 0 and self._style.pop_ms:
                pop = "{" + self.POP_TAG.format(self._style.pop_from, self._style.pop_ms) + "}"
            writer.add(start, end, self._style.name, pop + text)
