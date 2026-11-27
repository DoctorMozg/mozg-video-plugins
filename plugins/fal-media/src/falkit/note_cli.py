"""The `falkit note` command: records by hand what a hook could not read of a call."""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from typing import TextIO

from falkit.fetch_policy import UrlRefusedError, check_download_url, display_url
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import call_id, request_id, words
from falkit.ledger_cli_write import Refusal, require_call, write_row
from falkit.ledger_entry import Entry
from falkit.ledger_money import known_charge
from falkit.ledger_state import HAND_NOTE_TOPIC, LedgerState

LOG = logging.getLogger(__name__)

DONE_STATES = frozenset({"fetched", "verified"})


@dataclass(frozen=True)
class HandNote:
    """What the person found out: the request id, the output addresses, or a remark."""

    call: str
    request_id: str | None = None
    outputs: tuple[str, ...] = ()
    text: str | None = None
    failed: bool = False


@dataclass(frozen=True)
class News:
    """What the note adds that the ledger does not hold yet."""

    request_id: str | None
    urls: tuple[dict[str, str], ...]
    trimmed: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.request_id is None and not self.urls


def _new_request_id(state: LedgerState, entry: Entry, wanted: str | None) -> str | None:
    """The request id to record, or None where the call has it already."""
    if wanted is None or wanted == entry.request_id:
        return None
    if entry.request_id is not None:
        raise Refusal(
            f"{entry.tool_use_id} already has the request id {entry.request_id}, and a note "
            "cannot change it"
        )
    owner = state.entry_for_request(wanted)
    if owner is not None:
        raise Refusal(f"the request id {wanted} belongs to the call {owner.tool_use_id}")
    return wanted


def _new_urls(
    entry: Entry, outputs: tuple[str, ...]
) -> tuple[tuple[dict[str, str], ...], tuple[str, ...]]:
    """The addresses as they may be stored, and the ones that lost a query or a port to that."""
    if outputs and entry.urls:
        raise Refusal(
            f"{entry.tool_use_id} already has output addresses, kept from its first completion "
            "because the stored result expires; a note cannot replace them"
        )
    stored: dict[str, str] = {}
    trimmed: list[str] = []
    for given in outputs:
        address = given.strip()
        try:
            check_download_url(address)
        except UrlRefusedError as error:
            raise Refusal(str(error)) from error
        shown = display_url(address)
        if shown != address:
            trimmed.append(shown)
        stored.setdefault(shown, f"dashboard[{len(stored)}]")
    return tuple({"path": path, "url": url} for url, path in stored.items()), tuple(trimmed)


def _next_step(entry: Entry) -> str:
    if entry.has_result and entry.urls:
        return f"next: falkit fetch {entry.tool_use_id} --out DIR"
    if entry.request_id is not None:
        return (
            f"next: check_job and get_job_result for {entry.request_id}, then "
            f"falkit fetch {entry.tool_use_id} --out DIR"
        )
    return "next: record the request id or the output address when they are known"


def _state_line(before: Entry, after: Entry) -> str:
    if after.state == before.state:
        return f"{after.tool_use_id} stays {after.state}"
    return f"{after.tool_use_id} is now {after.state} (it was {before.state})"


def _told(before: Entry, after: Entry, news: News) -> tuple[str, ...]:
    recorded = []
    if news.request_id is not None:
        recorded.append(f"request id {news.request_id}")
    if news.urls:
        recorded.append(f"{len(news.urls)} output address(es)")
    lines = [
        f"noted for {after.tool_use_id} ({after.endpoint}): "
        f"{' and '.join(recorded) if recorded else 'a remark'}",
        _state_line(before, after),
    ]
    lines += [f"stored without its query or port: {shown}" for shown in news.trimmed]
    lines.append(_next_step(after))
    # A release at session end is taken back by the note, so only a kept zero is worth saying.
    if before.state == "released" and known_charge(after) == 0.0:
        lines.append(
            "it still counts for $0.00 because it was released; if it ran, set what it cost: "
            f"falkit settle {after.tool_use_id} --usd X"
        )
    return tuple(lines)


def _record_failure(session: LedgerSession, before: Entry, note: HandNote) -> tuple[str, ...]:
    """Files a job that fal reported as failed, so `plan next` stops waiting for it."""
    if note.request_id is not None or note.outputs:
        raise Refusal("--failed cannot be combined with --request-id or --output")
    if not before.in_flight:
        raise Refusal(
            f"{before.tool_use_id} is {before.state}: only a call still out can be marked failed"
        )
    message = note.text or "marked failed by hand from fal's own answer"
    session.append(
        "failed",
        tool_use_id=before.tool_use_id,
        phase="result",
        error={"kind": "server", "message_redacted": message},
    )
    LOG.warning("marked failed by hand: %s", before.tool_use_id)
    after = require_call(session.state, before.tool_use_id)
    return (
        f"{after.tool_use_id} ({after.endpoint}) is now failed (it was {before.state})",
        "it still counts at its worst case until it is settled; if the dashboard shows no "
        f"charge: falkit settle {after.tool_use_id} --usd 0",
    )


def record_note(session: LedgerSession, note: HandNote) -> tuple[str, ...]:
    state = session.state
    before = require_call(state, note.call)
    if note.failed:
        return _record_failure(session, before, note)
    if before.state in DONE_STATES:
        raise Refusal(f"{before.tool_use_id} is {before.state}: its files are recorded already")
    urls, trimmed = _new_urls(before, note.outputs)
    news = News(_new_request_id(state, before, note.request_id), urls, trimmed)
    if news.empty and note.text is None:
        raise Refusal(f"nothing to record for {before.tool_use_id}: the ledger has it already")
    session.append(
        "note",
        topic=HAND_NOTE_TOPIC,
        entry=before.tool_use_id,
        request_id=news.request_id,
        urls=list(news.urls) or None,
        text=note.text,
    )
    LOG.info(
        "noted by hand for %s: request id %s, %d address(es)",
        before.tool_use_id,
        news.request_id,
        len(news.urls),
    )
    return _told(before, require_call(session.state, before.tool_use_id), news)


class NoteCommand:
    name = "note"
    summary = "record a request id or an output address that a hook could not read"

    def __init__(self, ledger: LedgerFactory = Ledger.at_default_home) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Write down what the Post hook could not read, so that status and fetch can go on: "
            "the request id of a call whose reply was not understood, or, for a result that "
            "expired, the output address copied from the fal dashboard."
        )
        parser.add_argument("call", type=call_id, help="tool_use_id of the call")
        parser.add_argument("--request-id", type=request_id, help="the request id fal gave")
        parser.add_argument(
            "--output",
            action="append",
            default=[],
            metavar="URL",
            help="an output address from the dashboard; repeat for several files",
        )
        parser.add_argument("--text", type=words, help="a remark kept with the note")
        parser.add_argument(
            "--failed",
            action="store_true",
            help="file a call still out as failed, when fal's own answer says the job failed",
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        note = HandNote(args.call, args.request_id, tuple(args.output), args.text, args.failed)
        if not note.failed and note.request_id is None and not note.outputs and note.text is None:
            raise ValueError("note something: --request-id, --output, --text or --failed")
        return write_row(self._ledger(), lambda session: record_note(session, note), out, err)
