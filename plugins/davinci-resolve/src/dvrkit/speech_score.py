"""How a transcript says a scripted line: the words heard, audio tags spoken, punctuation read.
Digits from 0 to 999 are read as English number words on both sides, so "48" heard for a scripted
"forty-eight" counts; a larger number, or one spelled out in another language, is compared as
written. British and American spellings and a compound written apart or together count as heard."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

# Script-side set overlap, as OpenMontage scores narration (read 2026-11-04); the bar is UNTESTED.
WORD_ACCURACY_MIN = 0.9
# The share of one or two distinct words flips on a single misheard word, so such a line is heard
# but not judged by its words. Measured on one film's six lines (2026-11-05), UNTESTED beyond it.
MIN_JUDGED_WORDS = 3
_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
# A word is letters and digits of any script, with an inner apostrophe kept ("don't", "l'eau").
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_TAG = re.compile(r"\[([^\[\]]*)\]")
# -ise/-ize, -yse/-yze and -our/-or read one way; stem minimums keep prise/prize, four/for apart.
_SPELLINGS = (
    (re.compile(r"^(\w{4,})is(e|ed|es|ing|ation|ations|er|ers)$"), r"\1iz\2"),
    (re.compile(r"^(\w{3,})ys(e|ed|es|ing)$"), r"\1yz\2"),
    (re.compile(r"^(\w{3,})our(s|ed|ing|ite|ites|able|ful)?$"), r"\1or\2"),
)
# The names a speech model gives punctuation it reads aloud; English and Russian.
PUNCTUATION_WORDS = (
    ("comma",),
    ("period",),
    ("full", "stop"),
    ("question", "mark"),
    ("exclamation", "mark"),
    ("exclamation", "point"),
    ("ellipsis",),
    ("dash",),
    ("hyphen",),
    ("semicolon",),
    ("colon",),
    ("quote",),
    ("unquote",),
    ("запятая",),
    ("точка",),
    ("вопросительный", "знак"),
    ("восклицательный", "знак"),
    ("многоточие",),
    ("тире",),
    ("двоеточие",),
    ("кавычки",),
)


def words(text: str) -> list[str]:
    """Case-folded word tokens; the Russian yo is read as ye, since texts mix the two."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {type(text).__name__}")
    # A curly apostrophe is read as a straight one, so "it\u2019s" and "it's" are one word.
    folded = text.casefold().replace("\u0451", "\u0435").replace("\u2019", "'")
    return _WORD.findall(folded)


def spoken_number(number: int) -> list[str]:
    """The English words of 0 to 999 as a script spells them: 48 is forty eight."""
    if not 0 <= number <= 999:
        raise ValueError(f"only 0 to 999 can be spelled out, got {number}")
    if number < 20:
        return [_ONES[number]]
    if number < 100:
        tens, ones = divmod(number, 10)
        return [_TENS[tens - 2], *([_ONES[ones]] if ones else [])]
    hundreds, rest = divmod(number, 100)
    return [_ONES[hundreds], "hundred", *(spoken_number(rest) if rest else [])]


def folded(tokens: Sequence[str]) -> list[str]:
    """The tokens with each number of 0 to 999 written out in words."""
    return [
        word
        for token in tokens
        for word in (
            spoken_number(int(token)) if token.isdecimal() and int(token) <= 999 else [token]
        )
    ]


def _spelling(word: str) -> str:
    for pattern, replacement in _SPELLINGS:
        word = pattern.sub(replacement, word)
    return word


def _heard_words(said: Sequence[str], heard: Sequence[str]) -> set[str]:
    """The scripted words the transcript holds, in either spelling, apart or run together."""
    spelled = {_spelling(word) for word in heard}
    # Compounds match letter for letter: folding a joined pair let "the prise" pass as "the prize".
    joined = {*heard, *(first + second for first, second in pairwise(heard))}
    found = {word for word in said if _spelling(word) in spelled or word in joined}
    for first, second in pairwise(said):
        if first + second in joined:
            found |= {first, second}
    return found


def _count(phrase: Sequence[str], tokens: Sequence[str]) -> int:
    width = len(phrase)
    return sum(
        1
        for start in range(len(tokens) - width + 1)
        if tuple(tokens[start : start + width]) == tuple(phrase)
    )


@dataclass(frozen=True)
class SpeechScore:
    """One line against its transcript; `accuracy` is the share of the script's `distinct_words`
    heard, judged only from MIN_JUDGED_WORDS of them."""

    accuracy: float
    missed: tuple[str, ...]
    spoken_tags: tuple[str, ...]
    read_punctuation: tuple[str, ...]
    distinct_words: int

    @property
    def judged(self) -> bool:
        return self.distinct_words >= MIN_JUDGED_WORDS

    @property
    def words_short(self) -> bool:
        return self.judged and self.accuracy < WORD_ACCURACY_MIN

    @property
    def passed(self) -> bool:
        return not self.words_short and not self.spoken_tags and not self.read_punctuation


def score(script: str, transcript: str) -> SpeechScore:
    """Scores a line; the script's bracketed audio tags are directions, not words to be heard."""
    tags = [tag.strip() for tag in _TAG.findall(script) if tag.strip()]
    said = folded(words(_TAG.sub(" ", script)))
    if not said:
        raise ValueError(f"the script line has no words to check: {script!r}")
    heard = folded(words(transcript))
    found = _heard_words(said, heard)
    expected = list(dict.fromkeys(said))
    missed = tuple(word for word in expected if word not in found)
    accuracy = (len(expected) - len(missed)) / len(expected)
    # A tag or a punctuation name counts only where the transcript holds it more often than the
    # script's own words do, so "he laughs" in the text never flags a [laughs] tag.
    spoken = tuple(
        dict.fromkeys(
            tag
            for tag in tags
            if (phrase := words(tag)) and _count(phrase, heard) > _count(phrase, said)
        )
    )
    punctuation = tuple(
        " ".join(phrase)
        for phrase in PUNCTUATION_WORDS
        if _count(phrase, heard) > _count(phrase, said)
    )
    return SpeechScore(round(accuracy, 4), missed, spoken, punctuation, len(expected))
