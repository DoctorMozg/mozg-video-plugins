"""A listing states only what the film holds: its numbers, its names and the ids it cites."""

from __future__ import annotations

import re
from typing import Final

from pubkit.errors import Unavailable
from pubkit.findings import Issue
from pubkit.listing_issue import issue_at
from pubkit.listing_model import Kind, ListedText, Series
from pubkit.listing_prose import prose_of
from pubkit.listing_subject import Corpus, ListingSubject

# A text of which more than this share of the longer words is capitalised is set in title case,
# where a capital says nothing about a name. On 45 English titles of one series and one ad
# (2026-11-19) sentence-case titles read 0.00 to 0.38 and title-case ones 0.46 to 0.60, so 0.5
# splits them only for the longer ones. The 3-word minimum is UNTESTED.
TITLE_CASE_SHARE: Final = 0.5
TITLE_CASE_WORDS: Final = 3
MIN_NAME_LETTERS: Final = 2

_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?")
_NUMBER = re.compile(r"(?<![\w:])\d+(?![\w:])")
_STARTS = ".!?\u2026:\n"
_OPENERS = " \t\"'(\u00ab\u201c"


def grounding(subject: ListingSubject) -> list[Issue]:
    corpus = subject.corpus
    if not corpus.known:
        raise Unavailable("no package was given, so nothing can be held to what the film states")
    series = subject.listing.series
    issues = _series_issues(series, corpus) if series else []
    if series:
        declared = [series.title, str(series.episode)]
        declared += [] if series.episodes is None else [str(series.episodes)]
        corpus = corpus.joined(declared)
    issues += [issue for each in subject.listing.texts() for issue in _claims(each, corpus)]
    for index, source in enumerate(subject.listing.sources):
        for place, ref in enumerate(source.refs):
            if ref not in corpus.ids:
                issues.append(
                    issue_at(
                        f"sources[{index}].refs[{place}]",
                        f"the source cites {ref!r}, which is no id of the package",
                        source.claim,
                    )
                )
    return issues


def _series_issues(series: Series, corpus: Corpus) -> list[Issue]:
    issues: list[Issue] = []
    if corpus.episode is not None and corpus.episode != series.episode:
        issues.append(
            issue_at(
                "series.episode",
                f"the listing says episode {series.episode}; the package is episode "
                f"{corpus.episode}",
                series.title,
            )
        )
    if series.episodes is not None and series.episodes < series.episode:
        issues.append(
            issue_at(
                "series.episodes",
                f"the series has {series.episodes} episodes, fewer than episode {series.episode}",
                series.title,
            )
        )
    return issues


def call_to_action(subject: ListingSubject) -> list[Issue]:
    corpus = subject.corpus
    if not corpus.known:
        raise Unavailable("no package was given")
    if not corpus.call_link:
        raise Unavailable("the brief gives no call to action with a link")
    link = corpus.call_link.casefold()
    return [
        issue_at(
            each.path,
            f"the text lacks the link of the call to action: {corpus.call_link}",
            each.text,
        )
        for each in subject.listing.texts()
        if each.kind in (Kind.DESCRIPTION, Kind.CAPTION) and link not in each.text.casefold()
    ]


def _claims(each: ListedText, corpus: Corpus) -> list[Issue]:
    prose = prose_of(each.text)
    ungrounded = [n for n in _NUMBER.findall(prose) if not corpus.has_number(n)]
    names = [name for name in _names(prose) if not corpus.has_word(name)]
    issues: list[Issue] = []
    if ungrounded:
        issues.append(
            issue_at(
                each.path,
                "the text states a number the package does not hold: "
                + ", ".join(dict.fromkeys(ungrounded)),
                each.text,
            )
        )
    if names:
        issues.append(
            issue_at(
                each.path,
                "the text names what the package does not hold: " + ", ".join(dict.fromkeys(names)),
                each.text,
            )
        )
    return issues


def _names(prose: str) -> list[str]:
    """The capitalised words inside a sentence, which stand for names; none in title case."""
    found = list(_WORD.finditer(prose))
    longer = [each for each in found if len(each.group()) > MIN_NAME_LETTERS]
    capitals = [each for each in longer if each.group()[0].isupper()]
    if len(longer) >= TITLE_CASE_WORDS and len(capitals) / len(longer) > TITLE_CASE_SHARE:
        return []
    return [
        each.group()
        for each in capitals
        if len(each.group()) >= MIN_NAME_LETTERS
        and not each.group().isupper()
        and not _opens_a_sentence(prose, each.start())
    ]


def _opens_a_sentence(prose: str, start: int) -> bool:
    before = prose[:start].rstrip(_OPENERS)
    return not before or before[-1] in _STARTS
