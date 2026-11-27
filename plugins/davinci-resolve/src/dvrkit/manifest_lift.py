"""Brings an older manifest to the shape of the pinned version and finds what 1.0.0 removed."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass

from dvrkit.validate import require_text

__all__ = [
    "FIRST_ONE_OH",
    "LIFTED_MINORS",
    "RemovedField",
    "lift_manifest",
    "lifts_to",
    "probe_record",
    "read_minors",
    "removed_fields",
    "version_parts",
    "without_removed",
]

LOG = logging.getLogger("dvrkit.manifest_lift")

_VERSION = re.compile(r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)\.(?P<patch>[0-9]+)")
# 1.0.0 is the first version with ledger_ids and QC records, and without the removed fields.
FIRST_ONE_OH = (1, 0)
# Later minors of 0.x only added fields, so an older document lifts as a 0.4 one does.
LIFTED_MINORS = ((0, 1), (0, 2), (0, 3), (0, 4))
# No manifest was ever written at 0.0.
_FIRST_SERIES = (0, 1)
REMOVED_FROM_SHOTS = ("handles_in", "handles_out", "marks")
REMOVED_FROM_CUES = ("words", "language", "dir", "style_id", "position")
_REMOVED = (("shots", "shot", REMOVED_FROM_SHOTS), ("cues", "cue", REMOVED_FROM_CUES))
# A warning of a file check asks for a look at the take; a failure keeps the take from being used.
_SEVERITY = {"warn": "issue", "fail": "blocker"}
_FINDING_KEYS = frozenset({"level", "code", "message"})


def version_parts(version: object) -> tuple[int, int] | None:
    """The major and minor of a contract_version of three numbers; None for anything else."""
    match = _VERSION.fullmatch(version) if isinstance(version, str) else None
    return None if match is None else (int(match["major"]), int(match["minor"]))


def lifts_to(version: str) -> bool:
    """True when older documents are brought to `version` and its removals are refused."""
    parts = version_parts(version)
    return parts is not None and parts >= FIRST_ONE_OH


def read_minors(target: str) -> tuple[tuple[int, int], ...]:
    """The series a reader pinned at `target` reads: 0.1 to 0.4, its own and every earlier minor
    of its major, since a minor only adds fields; only 0.1 to 0.4 when `target` is no version."""
    parts = version_parts(target)
    if parts is None:
        return LIFTED_MINORS
    major, minor = parts
    first = _FIRST_SERIES[1] if major == _FIRST_SERIES[0] else 0
    own = {(major, earlier) for earlier in range(first, minor)} | {parts}
    return tuple(sorted({*LIFTED_MINORS, *own}))


def _earlier_minor(found: tuple[int, int] | None, target: tuple[int, int] | None) -> bool:
    return found is not None and target is not None and found[0] == target[0] and found < target


def probe_record(level: str, code: str, message: str) -> dict[str, object]:
    """The QC record of a finding of a file check, which 0.4.0 stored as level, code and message."""
    severity = _SEVERITY.get(level)
    if severity is None:
        raise ValueError(f"level must be 'warn' or 'fail', got {level!r}")
    return {
        "code": require_text(code, "code"),
        "category": "technical",
        "severity": severity,
        "disposition": "open",
        "evidence": require_text(message, "message"),
        "source": "check",
        "decided_by": "none",
    }


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _record_of(entry: object) -> object:
    """A well-formed finding as a QC record; anything else stays, for the schema to name."""
    if not isinstance(entry, Mapping) or set(entry) != _FINDING_KEYS:
        return entry
    level, code, message = entry["level"], entry["code"], entry["message"]
    if not (isinstance(level, str) and level in _SEVERITY and _is_text(code) and _is_text(message)):
        return entry
    return probe_record(level, str(code), str(message))


def _lifted_sources(sources: object) -> dict[str, object] | None:
    """The sources with ledger_id as the one-item ledger_ids; None when nothing changes."""
    if not isinstance(sources, Mapping) or "ledger_ids" in sources:
        return None
    if not _is_text(sources.get("ledger_id")):
        return None
    return {
        ("ledger_ids" if key == "ledger_id" else key): ([value] if key == "ledger_id" else value)
        for key, value in sources.items()
    }


def _lifted_shot(shot: object) -> object:
    if not isinstance(shot, Mapping) or not isinstance(shot.get("qc"), list):
        return shot
    records = [_record_of(entry) for entry in shot["qc"]]
    return {**shot, "qc": records} if records != shot["qc"] else shot


def _lifted_from_zero(document: Mapping[str, object]) -> dict[str, object]:
    """A copy of a 0.x manifest with ledger_ids and QC records; odd shapes stay for the schema."""
    lifted = dict(document)
    sources = _lifted_sources(document.get("sources"))
    if sources is not None:
        lifted["sources"] = sources
    shots = document.get("shots")
    if isinstance(shots, list):
        lifted["shots"] = [_lifted_shot(shot) for shot in shots]
    return lifted


def lift_manifest(document: object, target: str) -> object:
    """A copy of an older manifest in the shape of `target`, anything else as it is: 0.1 to 0.4
    change shape, and an earlier minor of the target's major changes its version only."""
    if not isinstance(target, str):
        raise ValueError(f"target must be a version text, got {target!r}")
    if not lifts_to(target) or not isinstance(document, Mapping):
        return document
    found = document.get("contract_version")
    series = version_parts(found)
    if series in LIFTED_MINORS:
        lifted = _lifted_from_zero(document)
    elif _earlier_minor(series, version_parts(target)):
        lifted = dict(document)
    else:
        return document
    lifted["contract_version"] = target
    LOG.info("a manifest of %s is read as one of %s", found, target)
    return lifted


@dataclass(frozen=True)
class RemovedField:
    """A field that 1.0.0 removed, found in a shot or a cue: where it is, what it is called."""

    pointer: str
    name: str
    holder: str


def removed_fields(document: object) -> tuple[RemovedField, ...]:
    """Every field of a shot or a cue that 1.0.0 removed, in the order of the document."""
    if not isinstance(document, Mapping):
        return ()
    found: list[RemovedField] = []
    for section, holder, names in _REMOVED:
        items = document.get(section)
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items):
            if isinstance(item, Mapping):
                found += [
                    RemovedField(f"/{section}/{index}/{name}", name, holder)
                    for name in names
                    if name in item
                ]
    return tuple(found)


def without_removed(document: object) -> object:
    """A copy without the removed fields, so that the schema has only other faults left to name."""
    if not isinstance(document, Mapping):
        return document
    cleaned = dict(document)
    for section, _, names in _REMOVED:
        items = document.get(section)
        if isinstance(items, list):
            cleaned[section] = [
                {key: value for key, value in item.items() if key not in names}
                if isinstance(item, Mapping)
                else item
                for item in items
            ]
    return cleaned
