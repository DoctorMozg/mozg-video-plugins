"""Texts as words: the words of a text, and the one contradiction two states show to words alone."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.text import folded, words

# Articles and forms of `be` and `do` say nothing of the state; place, person and manner words do.
_PLAIN = frozenset(
    {"a", "an", "the", "am", "is", "are", "was", "were", "be", "been", "being", "do", "does", "did"}
)
# Only a negation that can be dropped from a sentence and leave a sentence behind is one here.
_NEGATIONS = frozenset({"no", "not", "never"})
# The words are folded, so a typographic apostrophe is a straight one by now.
_CONTRACTED = "n't"


@dataclass(frozen=True)
class Opposition:
    """Two texts that say the same with opposite polarity: their shared words and the negation."""

    words: tuple[str, ...]
    negation: str
    first_is_negated: bool


def words_of(text: str) -> list[str]:
    """The words of a text in lower case; punctuation and the width of spaces do not count."""
    return words(folded(text))


def holds_run(text_words: Sequence[str], run: Sequence[str]) -> bool:
    """Whether the run of words stands in the text next to each other and in the same order."""
    size = len(run)
    return any(
        tuple(text_words[start : start + size]) == tuple(run)
        for start in range(len(text_words) - size + 1)
    )


def opposition(first: str, second: str) -> Opposition | None:
    """The opposition of two texts: one is negated, the rest is the same words in the same order."""
    kept_first, negations_first = _split(words_of(first))
    kept_second, negations_second = _split(words_of(second))
    if not kept_first or kept_first != kept_second:
        return None
    if bool(negations_first) == bool(negations_second):
        return None
    return Opposition(
        words=tuple(kept_first),
        negation=(negations_first or negations_second)[0],
        first_is_negated=bool(negations_first),
    )


def _split(words: list[str]) -> tuple[list[str], list[str]]:
    """The words that state something, and the negations among the words."""
    negations = [word for word in words if _is_negation(word)]
    kept = [word for word in words if word not in _PLAIN and not _is_negation(word)]
    return kept, negations


def _is_negation(word: str) -> bool:
    return word in _NEGATIONS or word.endswith(_CONTRACTED)
