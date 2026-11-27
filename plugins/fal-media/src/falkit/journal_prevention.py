"""The prevention sentences of the failure registry that are due: a tag that the journal's calls of
one model carry at least the record's count of times. Advice to print; nothing is written."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from falkit.estimate_render import JsonObject
from falkit.failure_registry import FailureRecord, FailureRegistry
from falkit.journal_calls import JournalCall
from falkit.models import Models
from falkit.text import one_line

LOG = logging.getLogger(__name__)

HEADING = "prevention due (advice only; the counts and the sentences are UNTESTED)"


@dataclass(frozen=True)
class DuePrevention:
    """A tag that came back `hits` times on one model, where the registry says `after` is enough."""

    tag: str
    profile: str
    hits: int
    after: int
    sentence: str


def profiles(models: Models) -> dict[str, str]:
    """The model each priced endpoint belongs to; a call of another endpoint is its own profile."""
    return {endpoint: model.id for model in models.models.values() for endpoint in model.endpoints}


def due_preventions(
    calls: Sequence[JournalCall],
    registry: FailureRegistry,
    owners: Mapping[str, str],
    by: str | None = None,
    among: Collection[str] | None = None,
    writing: Collection[str] = (),
) -> tuple[DuePrevention, ...]:
    """In the order of the tags, then of the profiles; `among` keeps only those profiles.

    A profile in `writing` is one a request about writing is made on, and gets the sentence that
    allows the writing where the record has one.
    """
    hits: Counter[tuple[str, str]] = Counter()
    for call in calls:
        profile = owners.get(call.endpoint, call.endpoint)
        hits.update((tag, profile) for tag in call.tags(by))
    found = [
        DuePrevention(
            tag, profile, count, record.prevent_after, _sentence(record, profile in writing)
        )
        for tag, record in registry.records.items()
        for (named, profile), count in sorted(hits.items())
        if named == tag and count >= record.prevent_after and (among is None or profile in among)
    ]
    LOG.debug("%d prevention sentence(s) due over %d call(s)", len(found), len(calls))
    return tuple(found)


def _sentence(record: FailureRecord, writing: bool) -> str:
    if writing and record.writing_prevention is not None:
        return record.writing_prevention
    return record.prevention


def prevention_lines(due: Sequence[DuePrevention]) -> list[str]:
    """The heading and a line per sentence due; nothing when none is."""
    if not due:
        return []
    return [
        HEADING,
        *(
            f"  {one_line(each.profile)}: {each.tag} came back {each.hits} time(s), due from "
            f"{each.after}: {each.sentence}"
            for each in due
        ),
    ]


def prevention_document(due: Sequence[DuePrevention]) -> list[JsonObject]:
    return [
        {
            "tag": each.tag,
            "profile": each.profile,
            "hits": each.hits,
            "due_from": each.after,
            "sentence": each.sentence,
        }
        for each in due
    ]
