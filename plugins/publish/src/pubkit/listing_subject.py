"""What a listing check reads: the listing, the film it describes and the delivered cuts."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from pubkit.findings import Issue
from pubkit.listing_cuts import CutShape
from pubkit.listing_model import Listing
from pubkit.text import words

# Words are compared by their first letters, so that a plural or a case ending still matches.
_STEM_LENGTH = 5
_PLURAL = re.compile(r"'?s$")
_NUMBER = re.compile(r"[0-9]+")


def stem(word: str) -> str:
    """The folded start of a word, by which a listing's word is looked up in the film."""
    folded = word.casefold()
    if len(folded) <= _STEM_LENGTH + 1:
        folded = _PLURAL.sub("", folded)
    return folded[:_STEM_LENGTH]


@dataclass(frozen=True)
class Corpus:
    """The words, numbers and ids of the film that a text may rest on."""

    stems: frozenset[str] = frozenset()
    numbers: frozenset[str] = frozenset()
    ids: frozenset[str] = frozenset()
    # The words as written, which the Latin allow-list of a Russian text is read from.
    written: frozenset[str] = frozenset()
    # Whether a package stood behind it; a corpus of nothing grounds nothing.
    known: bool = False
    # The link of the brief's call to action, which every description and caption carries.
    call_link: str = ""
    # The episode number of brief.series, which a declared series must agree with.
    episode: int | None = None

    @classmethod
    def of_texts(
        cls,
        texts: Iterable[str],
        ids: Iterable[str] = (),
        call_link: str = "",
        episode: int | None = None,
    ) -> Corpus:
        """The corpus of plain texts, as written in a package or a script."""
        folded = [each for text in texts for each in words(text)]
        return cls(
            stems=frozenset(stem(each) for each in folded),
            numbers=frozenset(each for each in folded if _NUMBER.fullmatch(each)),
            ids=frozenset(ids),
            written=frozenset(each.casefold() for each in folded),
            known=True,
            call_link=call_link,
            episode=episode,
        )

    def joined(self, texts: Iterable[str]) -> Corpus:
        """A copy that also holds the words and numbers of `texts`, such as a declared series."""
        extra = Corpus.of_texts(texts)
        return replace(
            self,
            stems=self.stems | extra.stems,
            numbers=self.numbers | extra.numbers,
            written=self.written | extra.written,
        )

    def has_word(self, word: str) -> bool:
        return stem(word) in self.stems

    def has_number(self, number: str) -> bool:
        return number in self.numbers


@dataclass(frozen=True)
class ListingSubject:
    """One listing under check, with whatever of the film is at hand; a check that needs data it
    was not given says so with `Unavailable`."""

    listing: Listing
    corpus: Corpus = field(default_factory=Corpus)
    cuts: tuple[CutShape, ...] = ()
    # The listings of the earlier episodes of the series, oldest first.
    earlier: tuple[Listing, ...] = ()


ListingEvaluator = Callable[[ListingSubject], list[Issue]]
