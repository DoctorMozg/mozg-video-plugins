"""The `outcome` rows a fetch files: a file that passed, one that did not, a call that failed."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from falkit.fetch import Rejected
from falkit.journal_rows import Head
from falkit.journal_scrub import scrub
from falkit.journal_store import Journal, JournalFactory
from falkit.ledger_entry import Entry
from falkit.ledger_events import REFUSAL_KINDS

LOG = logging.getLogger(__name__)

# What a ledger file record keeps of a file: the rest is the place of the fetch, not the file.
FILE_KEYS = ("path", "name", "bytes", "sha256", "url", "probe")


@dataclass(frozen=True)
class Origin:
    """Where the call came from, when a plan told the fetch: the request, its try and its shot."""

    plan_id: str
    step_id: str
    film: str | None
    take: int
    context: Mapping[str, object] | None = None


class OutcomeSink(Protocol):
    """Where a fetch reports how a call ended; the sink never raises into the fetch."""

    def ended(self, entry: Entry) -> None:
        """The call failed or was refused, and made no file."""

    def rejected(self, entry: Entry, outcome: Rejected) -> None:
        """A file of the call was set aside because it did not pass a check."""

    def verified(self, entry: Entry) -> None:
        """Every file of the call was fetched and checked."""


class NoOutcomes:
    """The sink of a fetch that is not journalled."""

    def ended(self, entry: Entry) -> None:
        return None

    def rejected(self, entry: Entry, outcome: Rejected) -> None:
        return None

    def verified(self, entry: Entry) -> None:
        return None


def _error_of(entry: Entry) -> dict[str, object]:
    error: dict[str, object] = {"kind": entry.error_kind or "unclassified"}
    if entry.error_phase:
        error["phase"] = entry.error_phase
    if entry.error_message:
        error["message"] = entry.error_message
    if entry.error_flagged is not None:
        error.update(entry.error_flagged.as_record())
        if entry.flagged_sentence is not None:
            error["flagged"] = entry.flagged_sentence
    return error


def _file_of(record: Mapping[str, object]) -> dict[str, object]:
    return {key: record[key] for key in FILE_KEYS if key in record}


class FetchJournal:
    """Writes the outcome of a call to the journal; a fault of the journal costs only the row."""

    def __init__(self, journal: JournalFactory, origin: Origin | None = None) -> None:
        # Opened when a row is written, so a journal that cannot be opened costs the row only.
        self._open = journal
        self._origin = origin

    def ended(self, entry: Entry) -> None:
        # The word that names a content filter is the one a count of refusals reads.
        result = "filtered" if entry.error_kind in REFUSAL_KINDS else "failed"
        self._write(entry, result, {"error": _error_of(entry)})

    def rejected(self, entry: Entry, outcome: Rejected) -> None:
        file: dict[str, object] = {
            "name": outcome.path.name,
            "path": str(outcome.path),
            "bytes": outcome.size,
            "sha256": outcome.sha256,
            "url": outcome.url,
        }
        if outcome.probe is not None:
            file["probe"] = outcome.probe.as_record()
        fields: dict[str, object] = {"files": [file], "problems": list(outcome.problems)}
        self._write(entry, "unplayable", fields, same_file=outcome.sha256)

    def verified(self, entry: Entry) -> None:
        fields: dict[str, object] = {"files": [_file_of(file) for file in entry.files]}
        if entry.expanded_prompt is not None:
            fields["expanded_prompt"] = entry.expanded_prompt
        self._write(entry, "verified", fields)

    def _write(
        self, entry: Entry, result: str, fields: dict[str, object], *, same_file: str | None = None
    ) -> None:
        try:
            journal = self._open()
            if self._already(journal, entry.tool_use_id, result, same_file):
                return
            fields["result"] = result
            if self._origin is not None:
                fields["take"] = self._origin.take
                if self._origin.context is not None:
                    fields["context"] = dict(self._origin.context)
            kept = {name: scrub(value) for name, value in fields.items()}
            journal.add("outcome", self._head(entry), kept)
            LOG.info("%s: the %s outcome is in the journal", entry.tool_use_id, result)
        except Exception:
            LOG.warning(
                "the journal did not take the %s outcome of %s",
                result,
                entry.tool_use_id,
                exc_info=True,
            )

    def _head(self, entry: Entry) -> Head:
        origin = self._origin
        return Head(
            entry.tool_use_id,
            entry.endpoint,
            request_id=entry.request_id,
            film=None if origin is None else origin.film,
            plan_id=None if origin is None else origin.plan_id,
            step_id=None if origin is None else origin.step_id,
        )

    @staticmethod
    def _already(journal: Journal, call: str, result: str, same_file: str | None) -> bool:
        """A second fetch of a call that ended the same way adds nothing to what the first said."""
        for row in journal.read().rows:
            if row.kind != "outcome" or row.head.call != call or row.text("result") != result:
                continue
            if same_file is None or same_file in _hashes(row.fields.get("files")):
                return True
        return False


def _hashes(files: object) -> list[object]:
    if not isinstance(files, list):
        return []
    return [file.get("sha256") for file in files if isinstance(file, dict)]
