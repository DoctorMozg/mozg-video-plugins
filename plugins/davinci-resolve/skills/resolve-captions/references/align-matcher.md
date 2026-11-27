# The matcher behind known-text timing

<!-- toc:start -->

## Contents

- What it solves
- The script
- What it does, in order
- What it did on the test cases
- Not covered

<!-- toc:end -->

Provenance: `captionalign.py` never contacts Resolve. It ran for real on 2026-10-21 through `align_to_srt.py` (align-known-text.md) on the short film's transcript and on nine hand-made cases, listed below with their observed results. Checked offline: `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and 43 tests pass (not shipped).

## What it solves

A voice generated from a script is transcribed by a speech model that drops, adds and changes words. The cue text must stay as written; only its times come from the transcript. The matcher finds, for every cue in order, the stretch of heard words that corresponds to it.

It is a text match, not acoustic forced alignment: nothing listens to the audio, so the times are only as good as the transcript's word times (UNTESTED against audio-level alignment, `captions-cue-timing-needs-alignment`).

## The script

Save as `captionalign.py`, beside `transcripts.py` (transcript-to-srt.md). Its only caller here is `align_to_srt.py`.

```python
"""Matches known caption text to heard words in order; cues that cannot be placed are reported."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cache
from itertools import pairwise

from transcripts import Heard

MIN_MATCH = 0.6  # share of a cue's words that must be heard; a choice of these scripts, no source
AMBIGUITY_S = 0.5  # two best alignments that start or end further apart leave the cue unplaced
YO, YE = "\N{CYRILLIC SMALL LETTER IO}", "\N{CYRILLIC SMALL LETTER IE}"
_WORD = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+(?:'[^\W\d_]+)*")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
UNITS = {
    word: value
    for value, word in enumerate(
        [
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
        ]
    )
}
TENS = {
    word: 20 + 10 * index
    for index, word in enumerate(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
    )
}


@dataclass(frozen=True)
class Tok:
    """A normalised word and the seconds it was heard at; known text has no times."""

    text: str
    start: float = 0.0
    end: float = 0.0


@dataclass(frozen=True)
class Placement:
    """Where one cue was heard, as (start, end) seconds, or None with the reason in `note`."""

    number: int
    text: str
    span: tuple[float, float] | None
    note: str


@dataclass(frozen=True)
class Found:
    matched: int
    start: float
    end: float
    hole: float
    leading: int
    trailing: int


def tokens(text: str) -> list[str]:
    """Lower-case words and numbers: punctuation and hyphens split, apostrophes vanish, e is yo."""
    plain = text.casefold().replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").replace(YO, YE)
    return [word.replace("'", "") for word in _WORD.findall(_THOUSANDS.sub("", plain))]


def _tail(words: Sequence[str], at: int) -> tuple[int, int]:
    """Value and length of a number below 100 that starts at `at`, or (0, 0)."""
    word = words[at] if at < len(words) else ""
    unit = UNITS.get(words[at + 1], 0) if at + 1 < len(words) else 0
    if word in TENS:
        return (TENS[word] + unit, 2) if 1 <= unit <= 9 else (TENS[word], 1)
    return (UNITS[word], 1) if word in UNITS else (0, 0)


def _number_at(words: Sequence[str], at: int) -> tuple[int, int]:
    """Value and length of an English number below 1000 that starts at `at`, or (0, 0)."""
    start, total = at, 0
    unit = UNITS.get(words[at], 0)
    if 1 <= unit <= 9 and words[at + 1 : at + 2] == ["hundred"]:
        total, at = unit * 100, at + 2
        if words[at : at + 1] == ["and"] and _tail(words, at + 1)[1]:
            at += 1
    elif words[at] == "hundred":
        total, at = 100, at + 1
    value, used = _tail(words, at)
    return (total + value, at + used - start) if at + used > start else (0, 0)


def merge_numbers(toks: Sequence[Tok]) -> list[Tok]:
    """Spelled-out numbers become digits, so "Forty-eight" and "48" meet; scales stay words."""
    texts = [tok.text for tok in toks]
    merged: list[Tok] = []
    at = 0
    while at < len(toks):
        value, used = _number_at(texts, at)
        if used:
            merged.append(Tok(str(value), toks[at].start, toks[at + used - 1].end))
        else:
            merged.append(toks[at])
        at += max(used, 1)
    return merged


@cache
def similarity(a: str, b: str) -> int:
    """2 for equal words, 1 for near ones (a misheard ending), else 0."""
    if a == b:
        return 2
    return 1 if min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8 else 0


def _table(known: Sequence[str], heard: Sequence[str]) -> list[list[int]]:
    table = [[0] * (len(heard) + 1) for _ in range(len(known) + 1)]
    for i in range(1, len(known) + 1):
        table[i][0] = -i
    for j in range(1, len(heard) + 1):
        table[0][j] = -j
    for i in range(1, len(known) + 1):
        for j in range(1, len(heard) + 1):
            gain = similarity(known[i - 1], heard[j - 1])
            best = max(table[i - 1][j], table[i][j - 1]) - 1
            table[i][j] = max(best, table[i - 1][j - 1] + gain) if gain else best
    return table


def _trace(
    table: list[list[int]], known: Sequence[str], heard: Sequence[str], match_first: bool
) -> list[int | None]:
    """One best alignment; the flag decides which of several equally good ones is walked back."""
    pairs: list[int | None] = [None] * len(known)
    i, j = len(known), len(heard)
    while i and j:
        gain = similarity(known[i - 1], heard[j - 1])
        diagonal = bool(gain) and table[i][j] == table[i - 1][j - 1] + gain
        skip_known = table[i][j] == table[i - 1][j] - 1
        if diagonal and (match_first or not (skip_known or table[i][j] == table[i][j - 1] - 1)):
            pairs[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif skip_known:
            i -= 1
        else:
            j -= 1
    return pairs


def _found(
    pairs: Sequence[int | None], first: int, last: int, heard: Sequence[Tok]
) -> Found | None:
    hits = [(k - first, pairs[k]) for k in range(first, last) if pairs[k] is not None]
    if not hits:
        return None
    seen = [heard[j] for _, j in hits if j is not None]
    holes = [after.start - before.end for before, after in pairwise(seen)]
    return Found(
        len(hits),
        seen[0].start,
        seen[-1].end,
        max(holes, default=0.0),
        hits[0][0],
        last - first - 1 - hits[-1][0],
    )


def _place(
    number: int, text: str, count: int, found: list[Found | None], min_match: float, hole: float
) -> Placement:
    if not count:
        return Placement(number, text, None, "no words to match")
    good = [f for f in found if f and f.matched / count >= min_match]
    if not good:
        best = max((f.matched for f in found if f), default=0)
        return Placement(number, text, None, f"only {best} of {count} words heard")
    starts, ends = [f.start for f in good], [f.end for f in good]
    if len(good) < len(found):
        return Placement(number, text, None, "the two best alignments disagree on its words")
    if max(starts) - min(starts) > AMBIGUITY_S or max(ends) - min(ends) > AMBIGUITY_S:
        where = f"{min(starts):.2f} s and {max(starts):.2f} s"
        return Placement(number, text, None, f"two equally good matches, starting at {where}")
    one, notes = good[0], []
    if one.matched < count:
        notes.append(f"{count - one.matched} of {count} words not heard")
    if one.leading:
        notes.append(f"the start is that of word {one.leading + 1}")
    if one.trailing:
        notes.append(f"the end is that of word {count - one.trailing}")
    if hole and one.hole > hole:
        notes.append(f"its words lie {one.hole:.1f} s apart")
    return Placement(number, text, (one.start, one.end), "; ".join(notes))


def align_cues(
    texts: Sequence[str], words: Sequence[Heard], min_match: float = MIN_MATCH, hole: float = 2.0
) -> list[Placement]:
    """One Placement per cue, in the order of `texts`; a cue that is not heard is not guessed."""
    if not 0 < min_match <= 1:
        raise ValueError(f"min_match must be above 0 and at most 1, got {min_match}")
    per_cue = [merge_numbers([Tok(word) for word in tokens(text)]) for text in texts]
    known = [tok.text for toks in per_cue for tok in toks]
    heard = merge_numbers([Tok(t, w.start, w.end) for w in words for t in tokens(w.text)])
    table = _table(known, [tok.text for tok in heard])
    runs = [
        _trace(table, known, [tok.text for tok in heard], match_first)
        for match_first in (True, False)
    ]
    placements: list[Placement] = []
    first = 0
    for number, (text, toks) in enumerate(zip(texts, per_cue, strict=True), start=1):
        last = first + len(toks)
        found = [_found(pairs, first, last, heard) for pairs in runs]
        placements.append(_place(number, text, len(toks), found, min_match, hole))
        first = last
    return placements
```

## What it does, in order

1. Splits every cue and every heard word into lower-case tokens: punctuation and hyphens split, apostrophes vanish, curly quotes count as plain ones and the Cyrillic yo counts as ye.
1. Merges spelled-out English numbers below 1000 into digits on both sides ("Forty-eight" and "48", "four hundred twelve" and "412"). Larger numbers and other languages are not merged.
1. Aligns all cue tokens, in the order given, against all heard tokens in one pass (dynamic programming): an equal word scores 2, a near word 1 (at least 4 letters and a 0.8 similarity ratio, which forgives a misheard ending), a gap costs 1.
1. Walks the table back twice, once preferring matches and once preferring skips. A cue whose two alignments land on different words is not placed.
1. For each cue, takes the first matched word's start and the last matched word's end. The cue is placed when at least `MIN_MATCH` (0.6) of its words were heard and the two alignments agree within `AMBIGUITY_S` (0.5 s). Both numbers are choices of these scripts with no source.
1. Adds a note to a placed cue: how many words were not heard, that the start or the end is that of a later or earlier word, or that its words lie more than `hole` seconds apart.
1. A cue that is not placed says why, and is never guessed.

## What it did on the test cases

Observed on 2026-10-21 at 24 fps through `align_to_srt.py --partial` on nine hand-made cases; the row about two equally good matches comes from a unit test only:

| Case                                                  | Result                                                                                                               |
| ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| One word dropped by the model                         | placed, note `1 of 8 words not heard`                                                                                |
| One word added by the model                           | placed, no note                                                                                                      |
| A cue said twice, both heard                          | each cue placed on its own occurrence                                                                                |
| The first of two identical cues lost                  | that cue `only 0 of 2 words heard`, the others placed                                                                |
| Two identical neighbouring cues, one occurrence heard | both `the two best alignments disagree on its words`                                                                 |
| A cue that was never said                             | `only 0 of 6 words heard`                                                                                            |
| Spelled-out and written numbers                       | matched in both directions                                                                                           |
| Cues listed out of spoken order                       | placed on similar speech with a note such as `the start is that of word 2`; that note is the only sign (known limit) |
| Two equally good matches far apart                    | `two equally good matches, starting at 1.00 s and 9.00 s`                                                            |
| Russian with a different yo and punctuation           | placed, no note                                                                                                      |

## Not covered

- Acoustic alignment, and anything that corrects the model's word times: a word the model pins on a pause keeps that time unless `transcripts.py` re-pins it (transcript-to-srt.md).
- Numbers written as words in Russian or any language but English: such a word counts as not heard when digits were heard (by construction, not exercised).
- Cue lists in an order other than the spoken one. The order is the contract; a manifest is sorted by its `start_s` first (align-known-text.md).
- Very long inputs: the table has one cell per cue token and heard token, so an hour of speech against a full script is large: 9000 words took 45 s and 2.9 GB, 4000 words 9 s and 0.6 GB (synthetic, 2026-11-19).
