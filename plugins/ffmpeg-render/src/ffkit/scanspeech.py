"""Speech mode of `ffkit scan`: motion candidates lifted by what is said, plus spoken windows.

In footage where someone speaks to the camera, motion and sound peaks mark handling and breath as
much as content. Here a peak that follows a named word or a demonstrative cue ("look at this")
by a beat is lifted, and phrases with a keyword or a cue that points at a word become windows of
their own; edges fall in the gaps between words. Word lists are per-language data files under
`data/speech_words/`. Every number below is a heuristic, UNTESTED beyond one clip.
"""

from __future__ import annotations

import json
import re
import unicodedata
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache, reduce
from itertools import islice
from operator import add
from pathlib import Path

import numpy as np

from ffkit.scandata import ScanError
from ffkit.scansignal import (
    Candidate,
    Floats,
    Peak,
    Phrase,
    Settings,
    _overlap,
    rank_candidates,
    shot_bounds,
)
from ffkit.scantranscript import Word

WORD_LISTS = Path(__file__).resolve().parents[2] / "data" / "speech_words"
LIST_KEYS = ("stop", "cues", "emphatic")
MIN_LANGUAGE_HITS = 3
MODES = ("auto", "speech", "motion")
SENTENCE_END = (".", "!", "?", "…")
_NOT_LETTER = re.compile(r"[^\w'-]")


@dataclass(frozen=True)
class SpeechSettings:
    """Heuristics of speech mode; the weights sum to 1."""

    # Speech over this share of the source makes `auto` choose speech mode.
    min_share: float = 0.4
    # A pause this long always ends a phrase; a shorter one only after the minimum window.
    hard_gap_s: float = 1.5
    break_gap_s: float = 0.5
    comma_break_s: float = 2.5
    max_unit_s: float = 3.5
    lead_s: float = 0.3
    # A product or a face is shown a beat after it is named, so the window reaches this far past
    # the phrase, to the end of the word it falls in.
    tail_s: float = 2.5
    min_content_len: int = 4
    # A word said again within this many seconds counts as repeated.
    repeat_s: float = 20.0
    reveal_before_s: float = 1.0
    reveal_unit: float = 0.3
    # A word this many cue words after a cue is taken as its object.
    cue_reach: int = 3
    min_voiced_s: float = 0.15
    keyword_weight: float = 0.35
    content_weight: float = 0.20
    cue_weight: float = 0.15
    emphasis_weight: float = 0.05
    repetition_weight: float = 0.10
    reveal_weight: float = 0.10
    motion_weight: float = 0.05
    content_full: int = 3
    # A motion peak this far after a named word or cue is taken as the reveal of what was named.
    reveal_min_s: float = 0.5
    reveal_max_s: float = 3.5
    boost_weight: float = 0.4
    # Bare cues ("this") are too common to name a reveal; keywords and cue objects count.
    min_anchor_weight: float = 0.8
    # Each earlier candidate naming the same item multiplies a later one's rank by this.
    repeat_discount: float = 0.7


@dataclass(frozen=True)
class Vocabulary:
    stop: frozenset[str]
    cues: frozenset[str]
    emphatic: frozenset[str]


def normalise(text: str) -> str:
    """Lower case without accents (so a diaeresis or an acute never splits a word) and without
    punctuation; no language is assumed."""
    folded = "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)
    )
    return _NOT_LETTER.sub("", folded).strip("-'")


EMPTY = Vocabulary(frozenset(), frozenset(), frozenset())


def available_languages() -> list[str]:
    return sorted(p.stem for p in WORD_LISTS.glob("*.json"))


@cache
def load_vocabulary(language: str) -> Vocabulary:
    """The word lists of `data/speech_words/<code>.json`; `language` may carry a region."""
    code = language.lower().split("-")[0].split("_")[0]
    path = WORD_LISTS / f"{code}.json"
    if not path.is_file():
        raise ScanError(
            f"no speech word list for language {language!r}; shipped: "
            f"{', '.join(available_languages())}. Add data/speech_words/{code}.json with "
            '"stop", "cues" and "emphatic" lists, or pass --language none'
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return Vocabulary(*(frozenset(normalise(w) for w in raw[k]) for k in LIST_KEYS))
    except (OSError, ValueError, KeyError) as error:
        raise ScanError(f"cannot read the speech word list {path}: {error}") from error


def detect_language(words: list[Word]) -> str | None:
    """The shipped language whose stop and cue words cover most of `words`, or None when no list
    matches clearly (fewer than 3 hits, or a tie)."""
    norms = [normalise(w.text) for w in words]
    scores = {}
    for code in available_languages():
        known = load_vocabulary(code)
        scores[code] = sum(n in known.stop or n in known.cues for n in norms)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < MIN_LANGUAGE_HITS:
        return None
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def pick_vocabulary(
    requested: str | None, transcript_language: str | None, words: list[Word]
) -> tuple[str | None, Vocabulary]:
    """The language and word lists to use: the parameter, else the language the transcript
    names, else the best match among the shipped lists, else none (keywords and word length
    only). `none` asks for no list."""
    code = requested or transcript_language
    if code is not None and code.lower() == "none":
        return None, EMPTY
    if code is None:
        code = detect_language(words)
    if code is None:
        return None, EMPTY
    return code.lower().split("-")[0].split("_")[0], load_vocabulary(code)


def same_stem(a: str, b: str) -> bool:
    """True when the shared beginning of two words is all but their last two letters, which is
    enough for the endings that inflect a noun in many languages; crude by design."""
    shared = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        shared += 1
    return shared >= max(3, min(len(a), len(b)) - 2)


def speech_share(phrases: list[Phrase], duration: float) -> float:
    covered, end = 0.0, 0.0
    for phrase in sorted(phrases, key=lambda p: p.start):
        start = max(phrase.start, end)
        if phrase.end > start:
            covered += phrase.end - start
            end = phrase.end
    return covered / max(duration, 1e-9)


def choose_mode(mode: str, phrases: list[Phrase], duration: float, speech: SpeechSettings) -> str:
    if mode == "motion":
        return "motion"
    if not phrases:
        if mode == "speech":
            raise ScanError("speech mode needs a transcript: pass --transcript")
        return "motion"
    if mode == "speech" or speech_share(phrases, duration) >= speech.min_share:
        return "speech"
    return "motion"


def place_words(phrases: list[Phrase], silences: list[tuple[float, float]]) -> list[Word]:
    """Words of cues that time no word: spread over the voiced part of each cue by letter count.

    Cue edges are padded and long cues hold pauses, so the pauses `silencedetect` found are taken
    out first. Approximate: on 97 words of synthetic voice lines (2026-11-19) a word start sat a
    median 0.16 s and at most 0.9 s off in cues of 1.7 to 7.6 s, and up to 2.4 s off (8 to 20 % of
    words over 1 s) in cues of two to four lines (8 to 20 s).
    """
    placed: list[Word] = []
    for phrase in phrases:
        tokens = phrase.text.split()
        if tokens:
            placed.extend(_spread(tokens, _voiced(phrase, silences)))
    return placed


def _voiced(phrase: Phrase, silences: list[tuple[float, float]]) -> list[tuple[float, float]]:
    spans, at = [], phrase.start
    for a, b in sorted(silences):
        if b <= phrase.start or a >= phrase.end:
            continue
        if a > at:
            spans.append((at, min(a, phrase.end)))
        at = max(at, b)
    if at < phrase.end:
        spans.append((at, phrase.end))
    spans = [s for s in spans if s[1] - s[0] >= 0.15]
    if sum(b - a for a, b in spans) < 0.3 * (phrase.end - phrase.start):
        return [(phrase.start, phrase.end)]
    return spans


def _spread(tokens: list[str], spans: list[tuple[float, float]]) -> list[Word]:
    sizes = [len(t) + 1 for t in tokens]
    total, length = sum(sizes), sum(b - a for a, b in spans)
    # Each token goes to the span that holds the middle of its share of the voiced time.
    owner: list[list[int]] = [[] for _ in spans]
    done = 0.0
    for index, size in enumerate(sizes):
        middle = (done + size / 2) / total * length
        done += size
        edge = 0.0
        for slot, (a, b) in enumerate(spans):
            edge += b - a
            if middle <= edge + 1e-9 or slot == len(spans) - 1:
                owner[slot].append(index)
                break
    words: list[Word] = []
    for (a, b), indices in zip(spans, owner, strict=True):
        if not indices:
            continue
        weight = sum(sizes[i] for i in indices)
        at = a
        for i in indices:
            end = at + (b - a) * sizes[i] / weight
            words.append(Word(tokens[i], round(at, 3), round(end - 0.03, 3)))
            at = end
    return words


def _units(
    words: list[Word],
    cuts: list[float],
    duration: float,
    speech: SpeechSettings,
    settings: Settings,
) -> list[list[Word]]:
    """Runs of words that end at a pause, a sentence end, a source cut or the length limit."""
    shots = shot_bounds(cuts, duration)
    kept = [w for w in words if not any(w.start < c < w.end for c in cuts)]
    units: list[list[Word]] = []
    for word in kept:
        if units and not _breaks(units[-1], word, shots, speech, settings):
            units[-1].append(word)
        else:
            units.append([word])
    return units


def _shot_of(word: Word, shots: list[tuple[float, float]]) -> int:
    middle = (word.start + word.end) / 2
    return next((i for i, s in enumerate(shots) if s[0] <= middle < s[1] + 1e-9), -1)


def _breaks(
    unit: list[Word],
    word: Word,
    shots: list[tuple[float, float]],
    speech: SpeechSettings,
    settings: Settings,
) -> bool:
    last, gap = unit[-1], word.start - unit[-1].end
    if _shot_of(word, shots) != _shot_of(last, shots) or gap >= speech.hard_gap_s:
        return True
    if word.end - unit[0].start > speech.max_unit_s:
        return True
    if unit[-1].end - unit[0].start < settings.min_window_s:
        return False
    ends = last.text.endswith(SENTENCE_END)
    comma = last.text.endswith(",") and last.end - unit[0].start >= speech.comma_break_s
    return ends or comma or gap >= speech.break_gap_s


def _window(
    unit: list[Word],
    before: float,
    ahead: Iterable[Word],
    shot: tuple[float, float],
    speech: SpeechSettings,
    settings: Settings,
) -> tuple[float, float] | None:
    """The window of a unit: its start stays out of the word ahead (`before` is where that word
    ends) and its end is snapped to a word boundary (`ahead` holds the words behind the unit)."""
    lo, hi = max(shot[0], before), shot[1]
    start = max(lo, unit[0].start - speech.lead_s)
    end = _snap_end(
        min(hi, unit[-1].end + speech.tail_s, start + settings.max_window_s),
        unit[-1].end,
        ahead,
        min(hi, start + settings.max_window_s),
    )
    missing = settings.min_window_s - (end - start)
    if missing > 0:
        end = _snap_end(
            min(hi, end + missing, start + settings.max_window_s),
            unit[-1].end,
            ahead,
            min(hi, start + settings.max_window_s),
        )
        start = max(lo, min(start, end - settings.min_window_s))
    if end - start < settings.min_window_s * 0.999:
        return None
    return round(start, 3), round(end, 3)


def _classify(
    words: list[Word], keywords: tuple[str, ...], vocab: Vocabulary, speech: SpeechSettings
) -> tuple[list[str], list[bool], list[str]]:
    """The normalised words, which of them count as content, and the normalised keywords."""
    norms = [normalise(w.text) for w in words]
    wanted = [
        n for n in (normalise(t) for k in keywords for t in k.split()) if n and n not in vocab.stop
    ]
    is_content = [
        len(n) >= speech.min_content_len
        and n not in vocab.stop
        and n not in vocab.cues
        and n not in vocab.emphatic
        for n in norms
    ]
    return norms, is_content, wanted


def _snap_end(limit: float, floor: float, ahead: Iterable[Word], cap: float) -> float:
    """`limit`, moved out of the word it falls in: to that word's end when `cap` allows, else to
    its start (never before `floor`, the end of the unit)."""
    for word in ahead:
        if word.start >= limit:
            break
        if limit < word.end:
            return word.end if word.end <= cap else max(word.start, floor)
    return limit


def _repeated(words: list[Word], stems: list[str | None], speech: SpeechSettings) -> set[int]:
    starts = [w.start for w in words]
    found: set[int] = set()
    for i, stem in enumerate(stems):
        if stem is None:
            continue
        lo = bisect_left(starts, words[i].start - speech.repeat_s)
        for j in range(lo, len(words)):
            if words[j].start > words[i].start + speech.repeat_s:
                break
            other = stems[j]
            if j != i and other is not None and same_stem(stem, other):
                found.update((i, j))
    return found


def rank_speech(
    words: list[Word],
    motion: Floats,
    spread: Floats,
    step: float,
    cuts: list[float],
    duration: float,
    keywords: tuple[str, ...],
    vocab: Vocabulary,
    settings: Settings,
    speech: SpeechSettings,
    top: int,
) -> list[Candidate]:
    """Windows around spoken phrases, best first. A phrase without a keyword, a content word, a
    cue or an emphasis is no candidate. The score sums the weights of `SpeechSettings` times signals
    from 0 to 1; a window in which much of the frame changes loses up to `spread_weight`, and its
    motion and reveal signals are scaled down by the same share."""
    words = sorted(words, key=lambda w: w.start)
    norms, is_content, wanted = _classify(words, keywords, vocab, speech)
    stems = [n if c else None for n, c in zip(norms, is_content, strict=True)]
    repeated = _repeated(words, stems, speech)
    index = {id(w): i for i, w in enumerate(words)}
    shots = shot_bounds(cuts, duration)
    scored: list[Candidate | None] = []
    for unit in _units(words, cuts, duration, speech, settings):
        first, last = index[id(unit[0])], index[id(unit[-1])]
        shot = shots[max(_shot_of(unit[0], shots), 0)]
        window = _window(
            unit,
            words[first - 1].end if first else 0.0,
            islice(words, last + 1, None),
            shot,
            speech,
            settings,
        )
        if window is None:
            continue
        scored.append(
            _score_unit(
                unit,
                [norms[index[id(w)]] for w in unit],
                [is_content[index[id(w)]] for w in unit],
                [index[id(w)] in repeated for w in unit],
                wanted,
                vocab,
                window,
                motion,
                spread,
                step,
                settings,
                speech,
            )
        )
    return _pick([c for c in scored if c is not None], settings, speech, top)


def _pick(
    made: list[Candidate], settings: Settings, speech: SpeechSettings, top: int
) -> list[Candidate]:
    """Best first, each later mention of an already listed item discounted so that a shortlist
    covers different items before it repeats one."""
    kept: list[Candidate] = []
    listed: list[str] = []
    pool = [c for c in made]
    while pool and len(kept) < top:
        value = {
            id(c): c.score * speech.repeat_discount ** sum(w in listed for w in c.details["named"])
            for c in pool
        }
        best = max(pool, key=lambda c: value[id(c)])
        pool.remove(best)
        if all(_overlap(best, k) <= settings.overlap_limit for k in kept):
            kept.append(replace(best, details={**best.details, "rank_score": value[id(best)]}))
            listed.extend(best.details["named"])
    return kept


def _score_unit(
    unit: list[Word],
    norms: list[str],
    content: list[bool],
    again: list[bool],
    wanted: list[str],
    vocab: Vocabulary,
    window: tuple[float, float],
    motion: Floats,
    spread: Floats,
    step: float,
    settings: Settings,
    speech: SpeechSettings,
) -> Candidate | None:
    hits = [i for i, n in enumerate(norms) if any(same_stem(n, k) for k in wanted)]
    cue_at = [i for i, n in enumerate(norms) if n in vocab.cues]
    nouns = [i for i, c in enumerate(content) if c]
    stressed = [i for i, n in enumerate(norms) if n in vocab.emphatic or unit[i].text.endswith("!")]
    if not (hits or cue_at or nouns or stressed):
        return None
    pointed = []
    for c in cue_at:
        reach = range(c + 1, min(c + 1 + speech.cue_reach, len(norms)))
        if (noun := next((j for j in reach if content[j]), None)) is not None:
            pointed.append((c, noun))
    anchor = unit[pointed[0][0] if pointed else (cue_at or hits or nouns or [0])[0]]
    a, b = round(window[0] / step), round(window[1] / step) + 1
    moved = float(np.percentile(spread[a:b], 75)) if spread.size and b > a else 0.0
    crowding = min(1.0, moved / settings.spread_full)
    seen = round(anchor.start / step)
    before = motion[max(0, seen - round(speech.reveal_before_s / step)) : seen]
    after = motion[seen:b]
    rise = (float(after.mean()) if after.size else 0.0) - (
        float(before.mean()) if before.size else 0.0
    )
    reveal_raw = min(1.0, max(0.0, rise / speech.reveal_unit))
    reveal = reveal_raw * (1 - crowding)
    peak = min(1.0, float(motion[a:b].max())) * (1 - crowding) if motion[a:b].size else 0.0
    signals = {
        "keyword": 1.0 if hits else 0.0,
        "content": min(1.0, len(nouns) / speech.content_full),
        "cue": 1.0 if cue_at else 0.0,
        "emphasis": 1.0 if stressed else 0.0,
        "repetition": 1.0 if any(again[i] for i in nouns) else 0.0,
        "reveal": reveal,
        "motion": peak,
    }
    terms = {
        "keyword": speech.keyword_weight * signals["keyword"],
        "content": speech.content_weight * signals["content"],
        "cue": speech.cue_weight * signals["cue"],
        "emphasis": speech.emphasis_weight * signals["emphasis"],
        "repetition": speech.repetition_weight * signals["repetition"],
        "visual_reveal": speech.reveal_weight * reveal,
        "motion": speech.motion_weight * peak,
        "frame_change_penalty": -settings.spread_weight * crowding * (1 - reveal_raw),
    }
    score = reduce(add, terms.values())
    reasons = [f"keyword: {norms[i]}" for i in hits]
    reasons += [f"cue '{norms[c]}' before '{norms[n]}'" for c, n in pointed]
    if nouns:
        reasons.append("content words: " + ", ".join(norms[i] for i in nouns[:4]))
    if stressed:
        reasons.append("emphasis: " + ", ".join(norms[i] for i in stressed[:3]))
    repeats = [norms[i] for i in nouns if again[i]]
    if repeats:
        reasons.append("repeated nearby: " + ", ".join(dict.fromkeys(repeats)))
    if reveal > 0.5:
        reasons.append("visual change after the cue (reveal)")
    if crowding * settings.spread_weight >= 0.1:
        reasons.append("much of the frame changes: near-lens movement or shake (penalised)")
    driving = [norms[i] for i in hits + [n for _, n in pointed] + nouns[:4] + stressed[:3]]
    details = {
        "mode": "speech",
        "words": list(dict.fromkeys(driving)) or [norms[i] for i in cue_at[:3]],
        "named": list(dict.fromkeys([norms[i] for i in hits] + [norms[n] for _, n in pointed])),
        "text": " ".join(w.text for w in unit),
        "signals": {k: round(v, 3) for k, v in signals.items()},
        "speech_anchor": {"time": round(anchor.start, 3), "text": anchor.text},
        "frame_change_p75": round(moved, 4),
        "score_terms": {name: round(value, 6) for name, value in terms.items()},
    }
    return Candidate(window[0], window[1], round(max(score, 0.0), 4), tuple(reasons), details)


@dataclass(frozen=True)
class Anchor:
    """A word that names or points at something: the thing is shown a beat later."""

    t: float
    label: str
    weight: float


def find_anchors(
    words: list[Word], keywords: tuple[str, ...], vocab: Vocabulary, speech: SpeechSettings
) -> list[Anchor]:
    """Keyword hits (weight 1), cue words with the word they point at (.8) and bare cues (.5)."""
    words = sorted(words, key=lambda w: w.start)
    norms, content, wanted = _classify(words, keywords, vocab, speech)
    found: list[Anchor] = []
    for i, norm in enumerate(norms):
        if any(same_stem(norm, k) for k in wanted):
            found.append(Anchor(words[i].start, norm, 1.0))
        elif norm in vocab.cues:
            reach = range(i + 1, min(i + 1 + speech.cue_reach, len(norms)))
            noun = next((j for j in reach if content[j]), None)
            found.append(Anchor(words[i].start, norm, 0.5 if noun is None else 0.8))
            if noun is not None:
                found.append(Anchor(words[noun].start, norms[noun], 0.8))
    return found


def rank_hybrid(
    words: list[Word],
    peaks: list[Peak],
    motion: Floats,
    spread: Floats,
    silent: Floats,
    step: float,
    cuts: list[float],
    duration: float,
    phrases: list[Phrase],
    keywords: tuple[str, ...],
    vocab: Vocabulary,
    settings: Settings,
    speech: SpeechSettings,
    top: int,
) -> list[Candidate]:
    """Motion candidates, those whose peak follows a named word or cue lifted and freed of the
    shake penalty (the reveal follows the name), plus windows of phrases with a keyword or a cue
    that points at a word, which need no motion. Best first, like `rank_candidates`."""
    pool = max(top * 6, 60)
    base = [
        _out_of_words(c, words, settings)
        for c in rank_candidates(
            peaks, motion, spread, silent, step, cuts, duration, [], settings, pool
        )
    ]
    chosen = _reveals(base, find_anchors(words, keywords, vocab, speech), speech)
    made = [_lift(c, chosen.get(i), spread, step, settings, speech) for i, c in enumerate(base)]
    spoken = rank_speech(
        words, motion, spread, step, cuts, duration, keywords, vocab, settings, speech, pool
    )
    for c in spoken:
        if c.details["named"]:
            made.append(
                Candidate(c.start, c.end, c.score, c.reasons, {**c.details, "source": "speech"})
            )
    return _pick(made, settings, speech, top)


def _out_of_words(candidate: Candidate, words: list[Word], settings: Settings) -> Candidate:
    """The window with each edge that falls inside a word moved inward to the edge of that word,
    which keeps it short; an edge that cannot move inward without breaking the minimum stays."""
    start, end = candidate.start, candidate.end
    for word in words:
        if word.start < start < word.end and end - word.end >= settings.min_window_s:
            start = word.end
        if word.start < end < word.end and word.start - start >= settings.min_window_s:
            end = word.start
    return Candidate(
        round(start, 3), round(end, 3), candidate.score, candidate.reasons, candidate.details
    )


def _reveals(
    base: list[Candidate], anchors: list[Anchor], speech: SpeechSettings
) -> dict[int, Anchor]:
    """For each strong anchor, the best motion candidate whose peak comes 0.5 to 3.5 s after it:
    one reveal for each name, not every movement near a cue."""
    chosen: dict[int, Anchor] = {}
    for anchor in anchors:
        if anchor.weight < speech.min_anchor_weight:
            continue
        after = [
            i
            for i, c in enumerate(base)
            if speech.reveal_min_s <= c.details["peak_t"] - anchor.t <= speech.reveal_max_s
        ]
        if after:
            best = max(after, key=lambda i: base[i].score)
            if best not in chosen or anchor.weight > chosen[best].weight:
                chosen[best] = anchor
    return chosen


def _lift(
    candidate: Candidate,
    best: Anchor | None,
    spread: Floats,
    step: float,
    settings: Settings,
    speech: SpeechSettings,
) -> Candidate:
    plain = {**candidate.details, "mode": "speech", "source": "motion", "words": [], "named": []}
    if best is None:
        return Candidate(candidate.start, candidate.end, candidate.score, candidate.reasons, plain)
    peak_t = candidate.details["peak_t"]
    a, b = round(candidate.start / step), round(candidate.end / step) + 1
    moved = float(np.percentile(spread[a:b], 75)) if spread.size and b > a else 0.0
    freed = settings.spread_weight * min(1.0, moved / settings.spread_full)
    reasons = [r for r in candidate.reasons if not r.startswith("much of the frame changes")]
    reasons.insert(
        0, f"peak follows '{best.label}' by {peak_t - best.t:.1f} s (a reveal follows its name)"
    )
    if freed >= 0.1:
        reasons.append("much of the frame changes after the name: kept as a possible reveal")
    bonus = speech.boost_weight * best.weight
    named = {
        **plain,
        "source": "motion+speech",
        "words": [best.label],
        "named": [best.label],
        "speech_anchor": {"time": round(best.t, 3), "text": best.label},
        "score_adjustments": {
            "frame_change_waiver": round(freed, 6),
            "reveal_bonus": round(bonus, 6),
        },
    }
    score = candidate.score + freed + bonus
    return Candidate(candidate.start, candidate.end, round(score, 4), tuple(reasons), named)
