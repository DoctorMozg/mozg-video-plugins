"""The two id faults the package rules share: a reference to no record, and an id used twice."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import NamedTuple, Protocol

from dramakit.findings import FixKind, Issue
from dramakit.text import clipped, shown

# How many of the ids a package has one message lists.
_LISTED = 8
ABSENT = "the package does not have"


class Identified(Protocol):
    @property
    def id(self) -> str: ...


class Reference(NamedTuple):
    """An id that a record names, with the ids it could have named and where they are written."""

    path: str
    lead: str
    named: str
    known: tuple[str, ...]
    where: str
    lacking: str = ABSENT


class IdGroup(NamedTuple):
    """A list of records that take their ids from one set: where it is and what its records are."""

    section: str
    noun: str
    records: Sequence[Identified]


def dangling(references: Iterable[Reference]) -> list[Issue]:
    """One issue for each reference whose id is not among the ids it could have named."""
    return [_unknown(each) for each in references if each.named not in each.known]


def repeated(groups: Sequence[IdGroup], among: str) -> Iterator[Issue]:
    """The records that take an id an earlier one of the groups took; `among` names the set."""
    first: dict[str, str] = {}
    for section, noun, records in groups:
        for index, record in enumerate(records):
            here = f"{section}[{index}]"
            earlier = first.setdefault(record.id, here)
            if earlier != here:
                path = f"{here}.id"
                yield Issue(
                    path,
                    f"The {noun} id {shown(record.id)} is already the id of {earlier}.",
                    f"{path} is {shown(record.id)}, as {earlier}.id is; an id names one record "
                    f"of {among}",
                    FixKind.CREATIVE,
                    f"Give one of the two {_what(groups)} another id, and point what names it at "
                    "the right one.",
                )


def _what(groups: Sequence[IdGroup]) -> str:
    return f"{groups[0].noun}s" if len(groups) == 1 else "records"


def _among(reference: Reference) -> str:
    if not reference.known:
        return f"{reference.where} lists no id"
    more = len(reference.known) - _LISTED
    listed = ", ".join(shown(each) for each in reference.known[:_LISTED])
    return f"the ids in {reference.where} are {listed}" + (f" and {more} more" if more > 0 else "")


def _unknown(reference: Reference) -> Issue:
    named = shown(reference.named)
    return Issue(
        reference.path,
        f"{reference.lead} {named}, which {reference.lacking}.",
        clipped(f"{reference.path} is {named}; {_among(reference)}"),
        FixKind.CREATIVE,
        f"Name an id the package has, or add a record with the id {named}.",
    )
