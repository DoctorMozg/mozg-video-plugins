"""The parts of the folded ledger as plain JSON values and back, for the checkpoint beside it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from typing import Any

from falkit.file_review import Review
from falkit.flagged import Flagged
from falkit.ledger_entry import (
    ENTRY_STATES,
    Adoption,
    Allowance,
    Budget,
    Candidates,
    DamagedLine,
    Entry,
    OutputUrl,
)
from falkit.text import quoted

# A record lists the fields of an entry in this order, and says so, so a changed Entry is seen.
ENTRY_FIELDS = tuple(field.name for field in fields(Entry))
ADOPTION_FIELDS = tuple(field.name for field in fields(Adoption))
_STATE = ENTRY_FIELDS.index("state")
_URLS = ENTRY_FIELDS.index("urls")
_FILES = ENTRY_FIELDS.index("files")
_REVIEWS = ENTRY_FIELDS.index("reviews")
_FLAGGED = ENTRY_FIELDS.index("error_flagged")
_DERIVED = ENTRY_FIELDS.index("derived")


class RecordError(ValueError):
    """A record that is not the shape this falkit writes."""


def items(value: object, what: str) -> list[Any]:
    if not isinstance(value, list):
        raise RecordError(f"{what} must be a list, got {quoted(value)}")
    return value


def sized(value: object, size: int, what: str) -> list[Any]:
    found = items(value, what)
    if len(found) != size:
        raise RecordError(f"{what} must hold {size} values, got {len(found)}")
    return found


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise RecordError(f"a file must be an object, got {quoted(value)}")
    return value


def entry_record(entry: Entry) -> list[object]:
    values = [getattr(entry, name) for name in ENTRY_FIELDS]
    values[_URLS] = [[url.path, url.url] for url in entry.urls]
    values[_FILES] = [dict(file) for file in entry.files]
    values[_DERIVED] = [dict(file) for file in entry.derived]
    values[_REVIEWS] = [[review.sha256, review.verdict, review.reason] for review in entry.reviews]
    flagged = entry.error_flagged
    values[_FLAGGED] = None if flagged is None else [list(flagged.loc), list(flagged.categories)]
    return values


def entry_of(value: object) -> Entry:
    values = list(sized(value, len(ENTRY_FIELDS), "an entry"))
    if values[_STATE] not in ENTRY_STATES:
        raise RecordError(f"{quoted(values[_STATE])} is not the state of a call")
    values[_URLS] = tuple(
        OutputUrl(*sized(url, 2, "a link")) for url in items(values[_URLS], "urls")
    )
    values[_FILES] = tuple(_mapping(file) for file in items(values[_FILES], "files"))
    values[_DERIVED] = tuple(_mapping(file) for file in items(values[_DERIVED], "derived"))
    values[_REVIEWS] = tuple(
        Review(*sized(review, 3, "a review")) for review in items(values[_REVIEWS], "reviews")
    )
    flagged = values[_FLAGGED]
    if flagged is not None:
        loc, labels = sized(flagged, 2, "a flagged input")
        values[_FLAGGED] = Flagged(tuple(items(loc, "loc")), tuple(items(labels, "categories")))
    return Entry(*values)


def adoption_record(adoption: Adoption) -> list[object]:
    return [getattr(adoption, name) for name in ADOPTION_FIELDS]


def adoption_of(value: object) -> Adoption:
    return Adoption(*sized(value, len(ADOPTION_FIELDS), "an adoption"))


def budget_record(budget: Budget) -> list[object]:
    allowance = budget.allowance
    kept = None
    if allowance is not None:
        kept = [allowance.usd, allowance.tries, allowance.until, allowance.reason]
    caps = [budget.total_usd, budget.daily_usd, budget.confirm_above_usd, budget.since]
    return [*caps, budget.set_at, kept]


def budget_of(value: object) -> Budget:
    total, daily, confirm, since, set_at, kept = sized(value, 6, "a budget")
    allowance = None if kept is None else Allowance(*sized(kept, 4, "an allowance"))
    return Budget(total, daily, confirm, since, set_at, allowance)


def candidates_record(candidates: Candidates) -> list[object]:
    row = candidates
    return [row.plan_id, row.plan_sha256, list(row.keys), row.n, row.at]


def candidates_of(value: object) -> Candidates:
    plan_id, sha, keys, n, at = sized(value, 5, "a candidates row")
    return Candidates(plan_id, sha, tuple(items(keys, "keys")), n, at)


def damage_record(line: DamagedLine) -> list[object]:
    return [line.line_number, line.length, line.sha256, line.reason]


def damage_of(value: object) -> DamagedLine:
    return DamagedLine(*sized(value, 4, "a damaged line"))
