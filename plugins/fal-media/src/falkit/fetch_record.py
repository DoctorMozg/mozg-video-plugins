"""Puts what a fetch found into the ledger: the files, the check, and the estimated charge."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from falkit.errors import FalError
from falkit.fetch import Failed, Fetched, Outcome, Rejected
from falkit.fetch_journal import NoOutcomes, OutcomeSink
from falkit.fetch_policy import display_url
from falkit.fetch_probe import Probe
from falkit.ledger import Ledger
from falkit.ledger_entry import Entry
from falkit.settle import Settlement
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# A call the vendor turned away or that broke has no file to fetch; fetching it files the outcome.
ENDED_WITHOUT_FILE = ("failed", "refused")


class NotFetchableError(FalError):
    """A call that has no result links to fetch; the message says why."""


class StillRunningError(NotFetchableError):
    """The call has not finished, so there is nothing to fetch yet."""


class Pricer(Protocol):
    """Prices a finished call from the files it made; `Settler` does it."""

    def settle(self, endpoint: str, probes: Sequence[Probe], reserved_usd: float) -> Settlement: ...


@dataclass(frozen=True)
class Wanted:
    """A result link that has no file yet, and its place among the links of the call."""

    number: int
    url: str


@dataclass(frozen=True)
class Plan:
    """What a fetch of one call has to do now: all its links, and those still without a file."""

    entry: Entry
    links: tuple[str, ...]
    wanted: tuple[Wanted, ...]


class FetchRecorder:
    """Reads a call from the ledger, and writes down each file and the check of the whole call."""

    def __init__(self, ledger: Ledger, pricer: Pricer, journal: OutcomeSink | None = None) -> None:
        self._ledger = ledger
        self._pricer = pricer
        self._journal = NoOutcomes() if journal is None else journal

    def plan(self, call: str) -> Plan:
        """The links of a finished call that have no file yet; `call` is its id or request id."""
        if not isinstance(call, str) or not call.strip():
            raise ValueError(f"call must be a non-empty text, got {quoted(call)}")
        entry = self._find(call)
        if entry.state in ENDED_WITHOUT_FILE:
            self._journal.ended(entry)
        _require_result(entry)
        links = _distinct_links(entry)
        if not links:
            raise NotFetchableError(
                f"the call {entry.tool_use_id} finished, but its reply holds no file links"
            )
        recorded = _recorded_urls(entry)
        wanted = tuple(
            Wanted(number, url)
            for number, url in enumerate(links, start=1)
            if display_url(url) not in recorded
        )
        LOG.info(
            "%s: %d of %d link(s) have no file yet", entry.tool_use_id, len(wanted), len(links)
        )
        return Plan(entry, links, wanted)

    def record(self, plan: Plan, outcome: Outcome) -> None:
        """Writes one outcome down: a file that passed becomes a row, any other becomes a note."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
        if isinstance(outcome, Fetched):
            self._record_file(plan.entry.tool_use_id, outcome)
        elif isinstance(outcome, Rejected):
            self._note(plan.entry.tool_use_id, "fetch_rejected", _rejection_text(outcome))
            self._journal.rejected(plan.entry, outcome)
        elif isinstance(outcome, Failed):
            self._note(plan.entry.tool_use_id, "fetch_failed", _failure_text(outcome))
        else:
            raise ValueError(f"outcome must be Fetched, Rejected or Failed, got {quoted(outcome)}")

    def finish(self, plan: Plan) -> Settlement | None:
        """Marks the call verified once every link has its file; None while some has not."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
        call = plan.entry.tool_use_id
        with self._ledger.locked() as session:
            entry = _known(session.state.entry(call), call)
            if entry.state == "verified":
                return None
            recorded = _recorded_urls(entry)
            if any(display_url(url) not in recorded for url in plan.links):
                return None
            settlement = self._settle(entry)
            session.append("verified", tool_use_id=call, usd_charged=settlement.usd)
            session.append(
                "note", topic="estimated_actual", text=settlement.explanation, entry=call
            )
        LOG.info("%s verified; %s", call, settlement.explanation)
        self._journal.verified(entry)
        return settlement

    def _find(self, call: str) -> Entry:
        state = self._ledger.snapshot()
        entry = state.find(call)
        if entry is None:
            raise NotFetchableError(f"the ledger has no call with the id {quoted(call)}")
        return entry

    def _record_file(self, call: str, outcome: Fetched) -> None:
        record = {
            "path": str(outcome.path),
            "name": outcome.path.name,
            "bytes": outcome.size,
            "sha256": outcome.sha256,
            "url": outcome.url,
            "probe": outcome.probe.as_record(),
        }
        with self._ledger.locked() as session:
            entry = _known(session.state.entry(call), call)
            if outcome.url in _recorded_urls(entry):
                LOG.warning(
                    "%s already has a file for %s; the second is not written down",
                    call,
                    outcome.url,
                )
                return
            session.append("fetched", tool_use_id=call, files=[*entry.files, record])
        LOG.info("%s: %s written down as %s", call, outcome.url, outcome.path.name)

    def _note(self, call: str, topic: str, text: str) -> None:
        with self._ledger.locked() as session:
            session.append("note", topic=topic, text=text, entry=call)
        LOG.info("%s: %s noted", call, topic)

    def _settle(self, entry: Entry) -> Settlement:
        try:
            probes = [Probe.from_record(file.get("probe")) for file in entry.files]
        except ValueError as error:
            return Settlement(
                None, f"the worst case stays: a recorded probe is unreadable ({error})"
            )
        return self._pricer.settle(entry.endpoint, probes, entry.usd_reserved)


def _known(entry: Entry | None, call: str) -> Entry:
    if entry is None:
        raise NotFetchableError(f"the call {quoted(call)} is no longer in the ledger")
    return entry


def _require_result(entry: Entry) -> None:
    if entry.in_flight:
        raise StillRunningError(
            f"the call {entry.tool_use_id} is {entry.state}: it has no result yet"
        )
    if not entry.has_result:
        raise NotFetchableError(
            f"the call {entry.tool_use_id} ended as {entry.state} and made no file"
        )
    if entry.state == "verified":
        places = ", ".join(str(file.get("path", file.get("name"))) for file in entry.files)
        raise NotFetchableError(f"the call {entry.tool_use_id} is already verified: {places}")


def _distinct_links(entry: Entry) -> tuple[str, ...]:
    """The links in order, each file once, even if the reply names it in two places."""
    seen: dict[str, str] = {}
    for link in entry.urls:
        seen.setdefault(display_url(link.url), link.url)
    return tuple(seen.values())


def _recorded_urls(entry: Entry) -> set[object]:
    return {file.get("url") for file in entry.files}


def _rejection_text(outcome: Rejected) -> str:
    return (
        f"{outcome.url} was set aside as {outcome.path} ({outcome.size} bytes, "
        f"sha256 {outcome.sha256}): {'; '.join(outcome.problems)}"
    )


def _failure_text(outcome: Failed) -> str:
    kept = "" if outcome.kept is None else f"; the file stays as {outcome.kept}"
    return f"{outcome.url}: {outcome.problem}{kept}"
