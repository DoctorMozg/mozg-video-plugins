"""Fixtures for the listing checks: a subject from edits of the harbour listing."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import pytest
from listing_docs import MakeListing
from pubkit.check_listing import EVALUATORS
from pubkit.findings import Issue, Severity
from pubkit.listing_cuts import CutShape
from pubkit.listing_model import Listing
from pubkit.listing_subject import Corpus, ListingSubject

MakeListingSubject = Callable[..., ListingSubject]
RunCheck = Callable[..., list[Issue]]

HARBOUR_TEXTS = (
    "A fisherman coils his rope before the town wakes and steps into a small blue boat. "
    "He leaves the harbour through the mist."
)
HARBOUR = Corpus.of_texts([HARBOUR_TEXTS], ["b1", "b2", "f2", "f3", "narration_s01"])


def film(*texts: str) -> Corpus:
    """A corpus of the given texts that holds the ids of the harbour package."""
    return Corpus.of_texts(texts, HARBOUR.ids)


@pytest.fixture
def make_listing_subject(make_listing: MakeListing) -> MakeListingSubject:
    """The subject of the harbour listing, edited by paths, over the harbour corpus."""

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        whole: bool = False,
        corpus: Corpus = HARBOUR,
        cuts: Sequence[CutShape] = (),
        earlier: Sequence[Listing] = (),
    ) -> ListingSubject:
        return ListingSubject(make_listing(edits, whole=whole), corpus, tuple(cuts), tuple(earlier))

    return make


@pytest.fixture
def run_check(make_listing_subject: MakeListingSubject) -> RunCheck:
    """The issues of the named check on the edited listing: `run_check("listing.hashtags", ...)`."""

    def run(name: str, edits: Mapping[str, object] | None = None, **kwargs: object) -> list[Issue]:
        return EVALUATORS[name](make_listing_subject(edits, **kwargs))

    return run


def paths(issues: Sequence[Issue]) -> list[str]:
    return [each.path for each in issues]


def worst(issues: Sequence[Issue]) -> list[Severity | None]:
    """The cap of each issue: None means the issue goes to the ceiling of its rule."""
    return [each.at_most for each in issues]
