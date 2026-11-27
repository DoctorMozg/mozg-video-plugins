"""The tone of a listing: requests to the viewer, machine phrasing, hype, stray Latin, sameness."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Final

from pubkit.findings import Issue
from pubkit.listing_issue import issue_at
from pubkit.listing_model import ListedText, Listing, Target
from pubkit.listing_prose import HASHTAG, prose_of
from pubkit.listing_subject import ListingSubject
from pubkit.listing_words import BAIT, CYRILLIC_LANGUAGES, DENIAL, HYPE, TONE
from pubkit.text import words

# The share of an earlier text's four-word runs above which a new text counts as the same.
# Measured 2026-11-19: distinct episodes of two series read up to 0.29 (182 description pairs), a
# copy 1.0, a copy with one word in eight changed 0.52; real half-rewritten pairs between 0.3 and
# 0.9 are UNTESTED.
SAME_SHARE: Final = 0.5
RUN_WORDS: Final = 4

_DASH = re.compile(r"[\u2014\u2013]| -- ")
_EMOJI = re.compile(r"(?:[\U0001f300-\U0001faff\u2600-\u27bf][\ufe0f\u200d]*){3,}")
_LIST_LINE = re.compile(
    r"^\s*(?:[-*\u2022\u25aa\u2705\u2714\u27a1\U0001f449]|\d+[.)])\s", re.MULTILINE
)
_LIST_LINES: Final = 3
_SHOUT = re.compile(r"\b[^\W\d_]{4,}\b")
_MARKS = re.compile(r"[!?]{2,}")
_LATIN = re.compile(r"\b[A-Za-z]{2,}\b")


def _phrases(text: str, phrases: tuple[str, ...]) -> Iterator[str]:
    """The phrases found at the start of a word, in lower case."""
    low = text.casefold()
    for phrase in phrases:
        if re.search(r"(?<!\w)" + re.escape(phrase), low):
            yield phrase


def _each(subject: ListingSubject, check: Callable[[ListedText], list[Issue]]) -> list[Issue]:
    return [issue for each in subject.listing.texts() for issue in check(each)]


def engagement_bait(subject: ListingSubject) -> list[Issue]:
    def one(each: ListedText) -> list[Issue]:
        asks = list(_phrases(each.text, BAIT))
        if not asks:
            return []
        return [
            issue_at(
                each.path,
                "the text asks the viewer to act, which the platforms rank down: "
                + ", ".join(repr(each) for each in asks),
                each.text,
            )
        ]

    return _each(subject, one)


def ai_tone(subject: ListingSubject) -> list[Issue]:
    def one(each: ListedText) -> list[Issue]:
        found: list[str] = []
        prose = prose_of(each.text)
        if _DASH.search(prose):
            found.append("a dash used as punctuation")
        found += [f"the phrase {phrase!r}" for phrase in _phrases(prose, TONE)]
        if any(re.search(pattern, prose.casefold()) for pattern in DENIAL):
            found.append("a denial and correction")
        if _EMOJI.search(prose):
            found.append("a run of three emoji or more")
        if len(_LIST_LINE.findall(prose)) >= _LIST_LINES:
            found.append("a caption set as a list")
        if not found:
            return []
        return [
            issue_at(
                each.path,
                "the text reads as machine-written: " + ", ".join(found),
                each.text,
            )
        ]

    return _each(subject, one)


def clickbait(subject: ListingSubject) -> list[Issue]:
    corpus = subject.corpus

    def one(each: ListedText) -> list[Issue]:
        prose = prose_of(each.text)
        found = [
            word
            for word in _SHOUT.findall(prose)
            if word.isupper() and word.casefold() not in corpus.written
        ]
        found += [
            phrase for phrase in _phrases(prose, HYPE) if not corpus.has_word(phrase.split()[0])
        ]
        if _MARKS.search(prose):
            found.append("a run of marks")
        if not found:
            return []
        return [
            issue_at(
                each.path,
                "the text promises or shouts more than the film shows: " + ", ".join(found[:3]),
                each.text,
            )
        ]

    return _each(subject, one)


def stray_latin(subject: ListingSubject) -> list[Issue]:
    listing = subject.listing
    if listing.language.partition("-")[0] not in CYRILLIC_LANGUAGES:
        return []
    allowed = set(subject.corpus.written)
    allowed |= {each.casefold() for key in listing.keywords for each in words(key.term)}

    def one(each: ListedText) -> list[Issue]:
        stray = [
            word
            for word in _LATIN.findall(HASHTAG.sub("", each.text))
            if word.casefold() not in allowed
        ]
        if not stray:
            return []
        return [
            issue_at(
                each.path,
                f"Latin words in a {listing.language} text that no name of the film explains: "
                + ", ".join(dict.fromkeys(stray)),
                each.text,
            )
        ]

    return _each(subject, one)


def _runs(text: str) -> set[tuple[str, ...]]:
    folded = [each.casefold() for each in words(prose_of(text))]
    return {tuple(folded[i : i + RUN_WORDS]) for i in range(len(folded) - RUN_WORDS + 1)}


def _same(now: str, before: str) -> bool:
    if " ".join(w.casefold() for w in words(now)) == " ".join(w.casefold() for w in words(before)):
        return True
    ours, theirs = _runs(now), _runs(before)
    if not ours or not theirs:
        return False
    return len(ours & theirs) / min(len(ours), len(theirs)) >= SAME_SHARE


def _texts_of(listing: Listing, target: Target) -> list[ListedText]:
    return [each for each in listing.texts() if each.target is target]


def series_sameness(subject: ListingSubject) -> list[Issue]:
    issues: list[Issue] = []
    for each in subject.listing.texts():
        for earlier in subject.earlier:
            twin = next(
                (
                    old
                    for old in _texts_of(earlier, each.target)
                    if old.kind is each.kind and _same(each.text, old.text)
                ),
                None,
            )
            if twin is not None:
                issues.append(
                    issue_at(
                        each.path,
                        f"the text repeats the one of {earlier.listing_id} ({twin.path}); a series "
                        "of generated films needs a new text for each episode",
                        each.text,
                    )
                )
                break
    return issues
