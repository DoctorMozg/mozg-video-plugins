"""The report an apply run leaves in the target folder (REPORT_FIELDS)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from dvrkit.cli_io import write_new_text
from dvrkit.prepare_model import (
    ITEM_KINDS,
    PREPARE_VERSION,
    REPORT_NAME,
    SILENCES,
    TOOL,
    Action,
    Duck,
    ItemKind,
    ManifestRef,
    Silence,
    Skipped,
    require_member,
    shown,
)
from dvrkit.probe_rules import QcFinding
from dvrkit.report import quoted
from dvrkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

Status = Literal["prepared", "unchanged", "refused", "failed"]
STATUSES: tuple[str, ...] = get_args(Status)
USABLE: tuple[str, ...] = ("prepared", "unchanged")
MODE = "apply"
_SHA256 = re.compile(r"[0-9a-f]{64}")

# The schema, as data so that a test can hold it to what is really written.
REPORT_FIELDS: Mapping[str, str] = {
    "tool": "always 'dvr-prepare'",
    "prepare_version": "the version of this schema, 1",
    "mode": "always 'apply'; a saved plan says 'plan'",
    "created_at": "when the run ended, UTC, to the second",
    "ok": "true when every item is prepared or unchanged",
    "out": "the absolute target folder",
    "silence": "'add' or 'leave': what was asked for clips without sound",
    "audio_rate": "the sample rate sound was made for",
    "manifest": "null, or {path, sha256} of the manifest the run was made from",
    "counts": "the items by status, and 'skipped'",
    "items": "one entry per (kind, key), in plan order; see ITEM_FIELDS",
    "skipped": "[{key, reason}]: entries nothing is made for, such as a title shot without a cue",
}
ITEM_FIELDS: Mapping[str, str] = {
    "key": "a shot id, a stem id, or the stem of a file name",
    "kind": "'shot', 'stem', 'file', or 'bed' for a stem baked again with its dips",
    "status": "'prepared', 'unchanged', 'refused' or 'failed'",
    "reason": "the message of the first failing finding; null for prepared and unchanged",
    "source": "the absolute path of the original, which is never touched",
    "source_sha256": "the SHA-256 of the original; null only when it was never read",
    "prepared": "the file to use: the new copy, or the original when unchanged; null otherwise",
    "prepared_sha256": "the SHA-256 of 'prepared'; equal to source_sha256 when unchanged",
    "shares": "the key of the item whose prepared file this one uses, else null",
    "actions": "[{code, reasons, detail}]: what was done to the file and why",
    "facts_before": "what ffprobe read of the original (picture frames included), or null",
    "facts_after": "what ffprobe read of the prepared file, or null",
    "findings": "[{level, code, message}]: warnings, and the failures that explain the status",
    "duck": "of a prepared bed, {windows, start_frame, fps, depth_db, attack_s, release_s}: "
    "its dips in frames of the stem's file counted from start_frame, where the planned layout "
    "starts the stem: timeline frames unless the stem is a bed laid in runs of its scenes; "
    "else null",
}


def _require_sha(value: object, name: str) -> None:
    if value is not None and not (isinstance(value, str) and _SHA256.fullmatch(value)):
        raise ValueError(f"{name} must be 64 lowercase hex digits, got {quoted(value)}")


def _require_absolute(value: object, name: str) -> None:
    if not isinstance(value, Path) or not value.is_absolute():
        raise ValueError(f"{name} must be an absolute path, got {quoted(value)}")


@dataclass(frozen=True)
class ReportItem:
    """What came of one item; `facts_*` stay the probe's dicts, so a report reads back equal."""

    key: str
    kind: ItemKind
    status: Status
    source: Path
    source_sha256: str | None
    prepared: Path | None = None
    prepared_sha256: str | None = None
    actions: tuple[Action, ...] = ()
    facts_before: Mapping[str, object] | None = None
    facts_after: Mapping[str, object] | None = None
    findings: tuple[QcFinding, ...] = ()
    shares: str | None = None
    duck: Duck | None = None

    def __post_init__(self) -> None:
        require_text(self.key, "key")
        require_member(self.kind, ITEM_KINDS, "kind")
        if self.duck is not None and self.kind != "bed":
            raise ValueError(f"item {self.key!r} is a {self.kind}, and only a bed has dips")
        if self.duck is not None and not isinstance(self.duck, Duck):
            raise ValueError(
                f"the dips of item {self.key!r} must be a Duck, got {quoted(self.duck)}"
            )
        require_member(self.status, STATUSES, "status")
        _require_absolute(self.source, "source")
        _require_sha(self.source_sha256, "source_sha256")
        _require_sha(self.prepared_sha256, "prepared_sha256")
        if self.status in USABLE:
            self._require_usable()
        elif self.prepared is not None or self.prepared_sha256 is not None:
            raise ValueError(f"item {self.key!r} is {self.status} and has no prepared file")
        elif self.reason is None:
            raise ValueError(f"item {self.key!r} is {self.status} and needs a failing finding")
        if self.shares is not None and self.status not in ("prepared", "failed"):
            raise ValueError(f"item {self.key!r} shares a file but is {self.status}")

    def _require_usable(self) -> None:
        _require_absolute(self.prepared, "prepared")
        if self.source_sha256 is None or self.prepared_sha256 is None:
            raise ValueError(f"item {self.key!r} is {self.status} and needs both SHA-256 values")
        if self.status == "unchanged" and (
            self.prepared != self.source or self.prepared_sha256 != self.source_sha256
        ):
            raise ValueError(f"item {self.key!r} is unchanged, so its prepared file is the source")

    @property
    def reason(self) -> str | None:
        return next((found.message for found in self.findings if found.level == "fail"), None)

    def as_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "kind": self.kind,
            "status": self.status,
            "reason": self.reason,
            "source": str(self.source),
            "source_sha256": self.source_sha256,
            "prepared": None if self.prepared is None else str(self.prepared),
            "prepared_sha256": self.prepared_sha256,
            "shares": self.shares,
            "actions": [action.as_dict() for action in self.actions],
            "facts_before": self.facts_before,
            "facts_after": self.facts_after,
            "findings": [found.as_dict() for found in self.findings],
            "duck": None if self.duck is None else self.duck.as_dict(),
        }


@dataclass(frozen=True)
class PrepareReport:
    """The outcome of an apply run: one item per (kind, key), as conform reads them."""

    created_at: str
    out: Path
    silence: Silence
    audio_rate: int
    items: tuple[ReportItem, ...]
    skipped: tuple[Skipped, ...] = ()
    manifest: ManifestRef | None = None

    def __post_init__(self) -> None:
        require_text(self.created_at, "created_at")
        _require_absolute(self.out, "out")
        require_member(self.silence, SILENCES, "silence")
        require_whole(self.audio_rate, "audio_rate", least=1)
        identities = [(each.kind, each.key) for each in self.items]
        if len(set(identities)) != len(identities):
            raise ValueError("a report names each (kind, key) once")

    @property
    def ok(self) -> bool:
        return all(each.status in USABLE for each in self.items)

    def counts(self) -> dict[str, int]:
        found = dict.fromkeys(STATUSES, 0)
        for each in self.items:
            found[each.status] += 1
        return {**found, "skipped": len(self.skipped)}

    def as_dict(self) -> dict[str, object]:
        return {
            "tool": TOOL,
            "prepare_version": PREPARE_VERSION,
            "mode": MODE,
            "created_at": self.created_at,
            "ok": self.ok,
            "out": str(self.out),
            "silence": self.silence,
            "audio_rate": self.audio_rate,
            "manifest": None if self.manifest is None else self.manifest.as_dict(),
            "counts": self.counts(),
            "items": [each.as_dict() for each in self.items],
            "skipped": [each.as_dict() for each in self.skipped],
        }


def write_report(report: PrepareReport, out: Path) -> Path:
    """Writes `prepare_report.json` into `out`; an existing report is never replaced."""
    if not isinstance(report, PrepareReport):
        raise ValueError(f"report must be a PrepareReport, got {type(report).__name__}")
    path = out / REPORT_NAME
    # ASCII escapes keep any file name, even one that is no valid text, writable and readable.
    write_new_text(path, json.dumps(report.as_dict(), indent=2) + "\n")
    LOG.info("report written: %s", shown(path))
    return path
