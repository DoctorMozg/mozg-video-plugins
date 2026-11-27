"""Recording the findings that a pass of the review kept into the tail of the package, and what
a canon round judged."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeGuard

from dramakit.decisions import (
    Canon,
    DecisionBook,
    DecisionKey,
    decision_of_entry,
    dropped_note,
    held_for,
    not_the_users_note,
    reopened_note,
    with_decision,
)
from dramakit.findings import Severity
from dramakit.package_artifact import Artifact
from dramakit.package_edit import with_members
from dramakit.review_findings import canonical_entry, canonical_item, out_of_date
from dramakit.review_report import report_text
from dramakit.review_tail import Entry, decisions_on_record, entry_of
from dramakit.series_subject import CanonFacts
from dramakit.text import clipped, counted

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recorded:
    """The findings of the tail after a pass was recorded, and what is to be said about it."""

    findings: tuple[object, ...]
    notes: tuple[str, ...]
    kept: int
    written: int

    def text(self) -> str:
        summary = (
            f"record: {counted(self.kept, 'earlier finding')} kept, "
            f"{counted(self.written, 'judged finding')} written"
        )
        return report_text([*(f"note: {each}" for each in self.notes), summary])


def accepted_entries(items: Sequence[object], rules: Collection[str]) -> list[Entry]:
    """The findings of the accepted files as entries. Raises `ValueError` at the first item that
    is no finding of the rules recorded or lacks its message, and at a place judged twice.
    """
    entries: list[Entry] = []
    places: set[tuple[object, object]] = set()
    for item in items:
        entry = entry_of(item)
        message = None if entry is None else entry.get("message")
        if (
            entry is None
            or entry.get("rule") not in rules
            or not (isinstance(message, str) and message.strip())
        ):
            raise ValueError(
                f"not a finding of {','.join(sorted(rules))}: {clipped(repr(item), 200)}"
            )
        place = (entry["rule"], entry.get("path"))
        if place in places:
            raise ValueError(
                f"the accepted files hold two findings of {entry['rule']} at {entry.get('path')}"
            )
        places.add(place)
        entries.append(entry)
    return entries


def canon_stamp(canon: CanonFacts, script: bytes, at: str) -> dict[str, str]:
    """What `tail.canon` keeps of a canon round: the bible and the script it judged, and when."""
    return {
        "bible_sha": canon.sha256,
        "script_sha256": hashlib.sha256(script).hexdigest(),
        "at": at,
    }


def with_canon(document: Mapping[str, object], stamp: Mapping[str, str]) -> dict[str, object]:
    """The document with `tail.canon` set; recording the findings has made the tail."""
    tail = document.get("tail")
    if not isinstance(tail, Mapping):
        raise ValueError("the package has no tail to keep the canon round in")
    return with_members(document, {"tail": with_members(tail, {"canon": dict(stamp)})})


def record_findings(
    earlier: Sequence[object],
    new: Sequence[Entry],
    rules: Collection[str],
    artifact: Artifact,
    judged_sha256: str | None = None,
    reviewer_rules: Collection[str] = (),
) -> Recorded:
    """The tail findings with the judged entries of `rules` replaced by `new`. A waiver or
    dismissal stays with the finding it was given for, and goes where the quoted text changed or
    is gone. The entries of other rules are not touched but for their paths: an entry that is
    current is written with the ids of the items it names, which items added later do not move.
    With `judged_sha256`, each finding written records the digest of the package it was judged on.
    A judged entry of `reviewer_rules` outside the pass whose quoted text is gone from the package
    leaves the tail with a note, so that its stale quote does not keep PKG-011 failing.
    """
    canon = artifact.canonical
    book = decisions_on_record(earlier, canon)
    written: list[Entry] = []
    notes: list[str] = []
    for each in new:
        kept, refused = _with_standing_decision(canonical_entry(each, artifact), book, canon)
        written.append(kept if judged_sha256 is None else {**kept, "judged_sha256": judged_sha256})
        notes.extend([] if refused is None else [refused])
    new_keys = {key for entry in written if (key := DecisionKey.of_entry(entry, canon)) is not None}
    new_places = {_place_of(entry, canon) for entry in written}
    retained: list[object] = []
    for item in earlier:
        entry = entry_of(item)
        if entry is None or entry.get("rule") not in rules:
            if _stale_judged(entry, reviewer_rules, artifact):
                decision = decision_of_entry(entry, canon)
                what = "finding" if decision is None else decision.label
                notes.append(dropped_note(str(entry["rule"]), str(entry["path"]), what))
                continue
            retained.append(canonical_item(item, artifact))
            continue
        decision = decision_of_entry(entry, canon)
        if decision is None:
            notes.extend(_lost_waiver(entry))
            notes.extend(_lost_resolution(entry, new_places, canon))
        elif decision.key in new_keys:
            continue
        elif (decision.key.rule, decision.key.path) in new_places:
            notes.append(reopened_note(decision.key.rule, decision.key.path, decision))
        elif out_of_date(entry, artifact):
            # Named as written: a stale position read as an id would point at the wrong item.
            notes.append(dropped_note(decision.key.rule, str(entry["path"]), decision.label))
        else:
            retained.append(canonical_entry(entry, artifact))
    LOG.info("recorded %d findings; %d earlier ones stay", len(written), len(retained))
    return Recorded((*retained, *written), tuple(notes), len(retained), len(written))


def _stale_judged(
    entry: Entry | None, reviewer_rules: Collection[str], artifact: Artifact
) -> TypeGuard[Entry]:
    """Whether the entry is a judged finding whose quoted text is gone from the package."""
    return (
        entry is not None and entry.get("rule") in reviewer_rules and out_of_date(entry, artifact)
    )


def _place_of(entry: Mapping[str, object], canon: Canon) -> tuple[object, object]:
    """The rule of an entry and its canonical path, which is where it is judged."""
    path = entry.get("path")
    return entry.get("rule"), canon(path) if isinstance(path, str) else path


def _with_standing_decision(
    entry: Entry, book: DecisionBook, canon: Canon
) -> tuple[Entry, str | None]:
    """The entry with the decision on record for its key, unless it carries one of its own. An
    error keeps no waiver that is not the user's, its own included, and the note says so.
    """
    key = DecisionKey.of_entry(entry, canon)
    if key is None:
        return entry, None
    own = decision_of_entry(entry, canon)
    decision = own if own is not None else book.standing(key)
    if decision is None:
        return entry, None
    held = held_for(decision, _severity_of(entry))
    if decision.waiver is None or held is decision:
        return (entry if own is not None else with_decision(entry, decision)), None
    bare = {field: value for field, value in entry.items() if field != "waiver"}
    note = not_the_users_note(key.rule, key.path, decision.waiver)
    return (bare if held is None else with_decision(bare, held)), note


def _severity_of(entry: Mapping[str, object]) -> Severity:
    """The severity an entry states; one it does not state readably counts as an error, so that no
    waiver which is not the user's rides on it.
    """
    raw = entry.get("severity")
    known = {each.value for each in Severity}
    return Severity(raw) if isinstance(raw, str) and raw in known else Severity.ERROR


def _lost_waiver(entry: Mapping[str, object]) -> list[str]:
    """The line for a waiver that cannot be found again, as it names no place or quotes nothing."""
    waiver = entry.get("waiver")
    if waiver is None:
        return []
    reason = waiver.get("reason") if isinstance(waiver, Mapping) else waiver
    return [f"replaced waived {entry.get('rule')} {entry.get('path')}: {reason}"]


def _lost_resolution(
    entry: Mapping[str, object], new_places: set[tuple[object, object]], canon: Canon
) -> list[str]:
    """The line for a resolved finding that a round replaces: it was found again, which opens it,
    or no judge found it, so the resolution has nothing left to stand for.
    """
    if "resolution" not in entry:
        return []
    rule, path = entry.get("rule"), entry.get("path")
    if (rule, canon(path) if isinstance(path, str) else path) in new_places:
        return [
            f"the resolution for {rule} at {path} is dropped: the round found the finding "
            "again, so it is open"
        ]
    return [f"the resolved finding of {rule} at {path} is dropped: no judge found it again"]
