"""What the ledger checks share: where the subjects of a staging stand in its list."""

from __future__ import annotations

from dramakit.package import StagedSubject, Staging

Places = dict[str, tuple[int, StagedSubject]]


def places_of(staging: Staging) -> Places:
    """Each subject by id with its place in the list; one that is listed twice counts once."""
    placed: Places = {}
    for index, subject in enumerate(staging.subjects):
        placed.setdefault(subject.id, (index, subject))
    return placed
