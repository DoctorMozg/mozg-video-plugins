"""The PostToolUse engine: what a fal tool answered, or how it failed, is written to the ledger."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.billable_request import BadRequestError, BillableRequest, read_request
from falkit.estimate import Estimator
from falkit.hook_batch import BATCH_TOOL, ITEM_TOOL, BatchItem, read_batch
from falkit.hook_batch_reply import BatchReply, ReplyItem, read_batch_reply
from falkit.hook_errors import Failure, describe, redacted
from falkit.hook_io import HookPayload, ToolCall
from falkit.hook_results import (
    FAILED_STATUSES,
    Reply,
    clean_id,
    clean_url,
    read_error_text,
    read_reply,
    request_id_in_url,
)
from falkit.hook_waited import WAIT_TOOL, WaitedJob, read_waited
from falkit.ledger import Ledger, LedgerSession
from falkit.ledger_entry import Entry
from falkit.ledger_events import (
    BILLABLE_TOOLS,
    InvalidEventError,
    Phase,
    build_event,
    encode_event,
)
from falkit.ledger_state import LINK_FIELDS
from falkit.models import UnpricedError
from falkit.seen_capture import AnswerKeeper
from falkit.seen_store import SEEN_TOOLS
from falkit.text import clipped
from falkit.tools import ToolTable

LOG = logging.getLogger(__name__)

POLL_TOOLS = frozenset({"check_job", "get_job_result"})
CANCEL_TOOL = "cancel_job"
# The answer of a finished job, kept whole while it fits: its urls expire within about an hour.
MAX_BODY_CHARS = 8_000
MAX_RAW_CHARS = 4_000
MAX_NOTE_CHARS = 400
# A poll spends nothing and the reservation holds the worst case, so a poll error that does not
# name the job's fate (busy fal, bad network, text no rule knows) is a note and never a strike.
NOTED_POLL_ERRORS = frozenset({"server", "timeout", "validation", "unclassified"})
# The names under which a poll carries the urls of its job.
URL_INPUTS = ("status_url", "response_url", "cancel_url")


class PostRecorder:
    """Writes what fal answered into the ledger; the reservation of the Pre hook is its anchor."""

    def __init__(
        self,
        tools: ToolTable,
        estimator: Estimator,
        ledger: Ledger,
        seen: AnswerKeeper | None = None,
    ) -> None:
        self._tools = tools
        self._estimator = estimator
        self._ledger = ledger
        self._seen = seen

    def record_result(self, payload: HookPayload) -> None:
        """The tool answered: keep a price or a schema it gave, file the rest under its call."""
        self._keep_answer(payload)
        row = self._tools.lookup(payload.call.tool_name)
        if row is not None and row.name == WAIT_TOOL:
            self._record_waited(payload)
        elif row is not None and row.name == BATCH_TOOL:
            self._record_batch(payload, read_batch_reply(payload.response), None)
        else:
            self._record(payload, read_reply(payload.response))

    def record_failure(self, payload: HookPayload) -> None:
        """The tool reported an error: classify it and file it under its call, or its job."""
        row = self._tools.lookup(payload.call.tool_name)
        if row is not None and row.name == BATCH_TOOL:
            self._record_batch(payload, None, _failure_of(payload))
        else:
            self._record(payload, _failure_of(payload))

    def _keep_answer(self, payload: HookPayload) -> None:
        """Saves a price or a schema for the later checks; whatever goes wrong here stays here."""
        row = self._tools.lookup(payload.call.tool_name)
        if self._seen is None or row is None or row.name not in SEEN_TOOLS:
            return
        try:
            self._seen.keep(row.name, payload.call.tool_input, payload.response)
        except Exception:
            # A live price is a bonus; the ledger work of this hook must not depend on it.
            LOG.warning("the %s answer could not be kept", row.name, exc_info=True)

    def _record_waited(self, payload: HookPayload) -> None:
        """A wait answers for several jobs at once; each one that ended is filed like a poll."""
        jobs = read_waited(payload.response)
        if jobs is None:
            LOG.warning("the %s reply holds no job list; nothing is filed", WAIT_TOOL)
            return
        ended = [job for job in jobs if job.fileable]
        if not ended:
            LOG.debug("none of the %d waited job(s) has ended", len(jobs))
            return
        with self._ledger.locked() as session:
            scene = _Scene(session, payload.call, WAIT_TOOL, self._estimator)
            for job in ended:
                scene.record_waited(job)

    def _record_batch(
        self, payload: HookPayload, reply: BatchReply | None, failure: Reply | Failure | None
    ) -> None:
        """A batch answers for several jobs at once; each is filed under the hold of its index."""
        call = payload.call
        try:
            items = read_batch(call.tool_use_id, call.tool_input)
        except BadRequestError as error:
            LOG.warning("%s ran with input that cannot be read: %s", BATCH_TOOL, error)
            return
        with self._ledger.locked() as session:
            scene = _Scene(session, call, BATCH_TOOL, self._estimator)
            if failure is not None:
                scene.note_batch_failure(failure)
            else:
                scene.record_batch(items, reply, payload.response)

    def _record(self, payload: HookPayload, outcome: Reply | Failure) -> None:
        row = self._tools.lookup(payload.call.tool_name)
        if row is None or not _is_recorded(row.name):
            LOG.debug("nothing to record for %s", clipped(payload.call.tool_name))
            return
        with self._ledger.locked() as session:
            _Scene(session, payload.call, row.name, self._estimator).record(outcome)


def _is_recorded(tool: str) -> bool:
    return tool in BILLABLE_TOOLS or tool in POLL_TOOLS or tool in (CANCEL_TOOL, BATCH_TOOL)


def _failure_of(payload: HookPayload) -> Reply | Failure:
    text = (payload.error or "").strip() or "no error text"
    if payload.is_interrupt:
        # An interrupted call may have reached fal, so its cost stays open like a timeout's.
        return Failure("timeout", redacted(f"interrupted: {text}"))
    reply = read_error_text(text)
    # A text that holds the error body of fal is read like an answer, which leaves the echo out.
    return reply if reply.error is not None else describe(text)


def _is_finished(tool: str, reply: Reply) -> bool:
    """Whether the answer is the end of the job: a completed status, or the output itself."""
    if reply.status is not None:
        return reply.completed
    if tool == "get_job_result":
        return reply.readable
    return bool(reply.links) and reply.status_url is None


def _is_answer(reply: Reply) -> bool:
    """A readable answer that is not an error: proof that the request it names exists."""
    return reply.readable and reply.error is None


def _named_links(reply: Reply) -> dict[str, str]:
    """The request id and the queue urls that the answer names."""
    names = {name: getattr(reply, name) for name in LINK_FIELDS}
    return {name: value for name, value in names.items() if value}


def _new_links(entry: Entry, reply: Reply) -> dict[str, str]:
    """What the answer names that the call did not know yet."""
    return {name: v for name, v in _named_links(reply).items() if getattr(entry, name) is None}


@dataclass(frozen=True)
class _Scene:
    """One hook run inside the ledger lock: the call, the tool, and the rows it may add."""

    session: LedgerSession
    call: ToolCall
    tool: str
    estimator: Estimator

    def record(self, outcome: Reply | Failure) -> None:
        if self.tool in BILLABLE_TOOLS:
            entry = self._billable_entry()
            if entry is not None:
                self._file(entry, outcome, "call", via=None)
        elif self.tool == CANCEL_TOOL:
            self._cancel(outcome)
        else:
            entry = self._poll_entry(adopt=isinstance(outcome, Reply) and _is_answer(outcome))
            if entry is not None:
                self._file(entry, outcome, "result", via=self.call.tool_use_id)

    def record_waited(self, job: WaitedJob) -> None:
        """Files a job that ended, if the ledger holds its request id under the same endpoint."""
        entry = self.session.state.entry_for_request(job.request_id)
        if entry is None:
            LOG.info(
                "%s returned request %s, which the ledger does not know", self.tool, job.request_id
            )
            return
        if job.endpoint != entry.endpoint:
            LOG.warning(
                "%s returned request %s for %s, but the ledger holds it under %s; not filed",
                self.tool,
                job.request_id,
                job.endpoint,
                entry.endpoint,
            )
            return
        self._file(entry, job.reply, "result", via=self.call.tool_use_id)

    def note_batch_failure(self, failure: Reply | Failure) -> None:
        """The whole call failed: nothing is released, because a batch that errored may still have
        started some of its jobs; the holds stay counted until a person looks."""
        text = failure.message if isinstance(failure, Failure) else str(failure.error)
        LOG.warning("%s failed as a whole; its holds stay: %s", self.tool, clipped(text))
        self._note("batch_error", f"{self.tool} failed as a whole, so every hold stays: {text}")

    def record_batch(
        self, items: tuple[BatchItem, ...], reply: BatchReply | None, response: object
    ) -> None:
        """Files each item of the reply under its own hold. A hold is released only for an item
        that says it was rejected; every item that cannot be matched stays counted as spent.
        UNTESTED against a live reply: the item fields are read from fal's tool description."""
        if reply is None:
            self._note("unparsed", read_reply(response).text or "(empty)")
        shared = reply.shared_request_ids() if reply is not None else frozenset()
        for item in items:
            entry = self._batch_entry(item)
            if entry is None or entry.has_result or entry.request_id is not None:
                continue
            found = None if reply is None else reply.item(item.index)
            problem = self._batch_problem(item, found, shared)
            if problem is not None:
                self._keep_hold(item, entry, problem)
            elif found is not None and found.rejected:
                self._release_rejected(item, entry, found)
            elif found is not None:
                self._accept(entry, found.reply, None)

    def _batch_entry(self, item: BatchItem) -> Entry | None:
        held = self.session.state.entry(item.key)
        return held if held is not None else self._late_entry(item.key, ITEM_TOOL, item.request)

    @staticmethod
    def _batch_problem(
        item: BatchItem, found: ReplyItem | None, shared: frozenset[str]
    ) -> str | None:
        """Why the reply says nothing safe about this item, or None when it can be filed."""
        if found is None:
            return "the reply has no single item with this index"
        if found.endpoint is not None and found.endpoint != item.request.endpoint:
            return f"the reply names {found.endpoint} for a request to {item.request.endpoint}"
        if found.rejected:
            return None
        if found.reply.error is not None or found.reply.request_id is None:
            return "the reply item is neither an accepted job nor a definite rejection"
        if found.reply.request_id in shared:
            return f"request {found.reply.request_id} is named by more than one item"
        return None

    def _keep_hold(self, item: BatchItem, entry: Entry, problem: str) -> None:
        LOG.warning("item %d of %s stays held: %s", item.index, self.tool, problem)
        worst = f"${entry.usd_reserved:.2f}"
        text = f"item {item.index}: {problem}; its worst case of {worst} stays counted as spent"
        self._note("batch_unmatched", text, entry=entry.tool_use_id)

    def _release_rejected(self, item: BatchItem, entry: Entry, found: ReplyItem) -> None:
        why = found.reply.error or "rejected"
        self.session.append(
            "released",
            tool_use_id=entry.tool_use_id,
            reason=redacted(f"item {item.index} was rejected by fal: {why}", MAX_NOTE_CHARS),
        )
        LOG.info("item %d of %s was rejected, so its hold is released", item.index, self.tool)

    def _file(self, entry: Entry, outcome: Reply | Failure, phase: Phase, via: str | None) -> None:
        if isinstance(outcome, Failure):
            self._fail(entry, outcome, phase, via)
        elif outcome.error is not None:
            # A status of the job beside the error is fal saying how the job ended, not the poll.
            ended = outcome.completed or outcome.status in FAILED_STATUSES
            self._fail(entry, describe(outcome.error, outcome.flagged), phase, via, ended=ended)
        else:
            self._accept(entry, outcome, via)

    def _billable_entry(self) -> Entry | None:
        """The reservation of this call; a call no Pre hook judged gets a late one."""
        held = self.session.state.entry(self.call.tool_use_id)
        if held is not None:
            return held
        return self._late_entry(self.call.tool_use_id, self.tool, None)

    def _late_entry(self, key: str, tool: str, request: BillableRequest | None) -> Entry | None:
        """A reservation made after the call ran, at the worst case of its request."""
        try:
            request = request or read_request(self.call.tool_input)
        except BadRequestError as error:
            LOG.warning("%s ran without a reservation and cannot be read: %s", self.tool, error)
            self._note("late_unreadable", f"{self.tool} ran without a reservation: {error}")
            return None
        cost = self._worst_case(request.endpoint, request.payload)
        self.session.append(
            "reserved",
            tool_use_id=key,
            tool=tool,
            endpoint=request.endpoint,
            input_sha256=request.input_sha256,
            usd_reserved=cost,
            cwd=self.call.cwd,
            marker=request.marker,
            session=self.call.session_id,
            late=True,
        )
        LOG.warning(
            "%s on %s had no reservation; reserved %s late", self.tool, request.endpoint, cost
        )
        return self.session.state.entry(key)

    def _worst_case(self, endpoint: str, payload: Mapping[str, object]) -> float:
        try:
            return self.estimator.estimate(endpoint, payload).worst_case_usd
        except UnpricedError as error:
            # The person approved a call whose price was unknown, so the late row cannot hold more.
            LOG.warning("no price for the late reservation on %s: %s", endpoint, error)
            self._note(
                "late_unpriced", f"{endpoint} could not be priced and is counted as 0: {error}"
            )
            return 0.0

    def _poll_entry(self, adopt: bool) -> Entry | None:
        """The call a poll is about: found by request id, else the oldest one that lost its id."""
        request_id = _request_id_of(self.call.tool_input)
        if request_id is None:
            LOG.info("%s names no request id", self.tool)
            return None
        found = self.session.state.entry_for_request(request_id)
        if found is not None or not adopt:
            return found
        return self._adopt(request_id)

    def _adopt(self, request_id: str) -> Entry | None:
        """Gives the request id to the oldest reservation of the endpoint that never got one."""
        endpoint = self.call.tool_input.get("endpoint_id")
        candidate = (
            self.session.state.oldest_unmatched(endpoint) if isinstance(endpoint, str) else None
        )
        if candidate is None:
            LOG.info(
                "%s names request %s, which matches no open reservation", self.tool, request_id
            )
            return None
        urls = {name: clean_url(self.call.tool_input.get(name)) for name in URL_INPUTS}
        self.session.append(
            "pending",
            tool_use_id=candidate.tool_use_id,
            request_id=request_id,
            via=self.call.tool_use_id,
            adopted=True,
            **urls,
        )
        LOG.warning("request %s adopted by the call %s", request_id, clipped(candidate.tool_use_id))
        return self.session.state.entry(candidate.tool_use_id)

    def _accept(self, entry: Entry, reply: Reply, via: str | None) -> None:
        links = _new_links(entry, reply)
        if links:
            self.session.append("pending", tool_use_id=entry.tool_use_id, via=via, **links)
        if _is_finished(self.tool, reply):
            self._complete(entry, reply, via)
        elif reply.status is not None:
            self._status(entry, reply, via)
        elif not _named_links(reply):
            self._unparsed(entry, reply)

    def _status(self, entry: Entry, reply: Reply, via: str | None) -> None:
        if reply.status == entry.last_status:
            return
        self.session.append("status", tool_use_id=entry.tool_use_id, status=reply.status, via=via)

    def _complete(self, entry: Entry, reply: Reply, via: str | None) -> None:
        if entry.has_result and (entry.urls or not reply.links):
            return
        fields: dict[str, object] = {
            "tool_use_id": entry.tool_use_id,
            "urls": [{"path": link.path, "url": link.url} for link in reply.links] or None,
            "body": clipped(reply.text, MAX_BODY_CHARS),
            "via": via,
        }
        self.session.append("completed", **self._fitted(fields))
        LOG.info("%s completed with %d output url(s)", clipped(entry.tool_use_id), len(reply.links))

    def _fitted(self, fields: dict[str, object]) -> dict[str, object]:
        """Halves the body, then the urls, until the row fits a line; the urls matter most."""
        while True:
            try:
                encode_event(build_event("completed", self.session.now(), fields))
            except InvalidEventError:
                body, urls = fields.get("body"), fields.get("urls")
                if isinstance(body, str):
                    fields["body"] = body[: len(body) // 2] or None
                elif isinstance(urls, list):
                    fields["urls"] = urls[: len(urls) // 2] or None
                else:
                    raise
            else:
                return fields

    def _unparsed(self, entry: Entry, reply: Reply) -> None:
        """An answer with nothing to file: kept for the person, and the reservation stays."""
        if self.tool == "check_job":
            LOG.warning("check_job on %s answered with nothing to file", clipped(entry.tool_use_id))
            return
        self._note("unparsed", reply.text or "(empty)", entry=entry.tool_use_id)

    def _fail(
        self, entry: Entry, failure: Failure, phase: Phase, via: str | None, *, ended: bool = False
    ) -> None:
        kind = "refused" if failure.refused else "failed"
        if entry.has_result or (entry.state, entry.error_kind, entry.error_phase) == (
            kind,
            failure.kind,
            phase,
        ):
            return
        if phase == "result" and failure.kind in NOTED_POLL_ERRORS and not ended:
            text = f"{self.tool}: {failure.kind}: {failure.message}"
            self._note("poll_error", text, entry=entry.tool_use_id)
            return
        error: dict[str, object] = {"kind": failure.kind, "message_redacted": failure.message}
        if failure.flagged is not None:
            error.update(failure.flagged.as_record())
        self.session.append(kind, tool_use_id=entry.tool_use_id, phase=phase, error=error, via=via)
        LOG.warning("%s on %s ended in %s", self.tool, clipped(entry.tool_use_id), failure.kind)

    def _cancel(self, outcome: Reply | Failure) -> None:
        entry = self._poll_entry(adopt=False)
        if entry is None:
            return
        if isinstance(outcome, Failure) or outcome.error is not None:
            error = outcome.message if isinstance(outcome, Failure) else str(outcome.error)
            self._note("cancel_error", error, entry=entry.tool_use_id)
        elif entry.in_flight and "complet" not in (outcome.status or ""):
            self.session.append(
                "cancelled",
                tool_use_id=entry.tool_use_id,
                request_id=entry.request_id,
                via=self.call.tool_use_id,
            )

    def _note(self, topic: str, text: str, entry: str | None = None) -> None:
        """Every note passes the masking, whatever it holds; only the raw capture is long."""
        self.session.append(
            "note",
            topic=topic,
            text=redacted(text, MAX_RAW_CHARS if topic == "unparsed" else MAX_NOTE_CHARS),
            tool=self.tool,
            tool_use_id=self.call.tool_use_id,
            entry=entry,
        )


def _request_id_of(tool_input: Mapping[str, object]) -> str | None:
    """The id a poll names: its own field first, else the one inside a url it carries."""
    named = clean_id(tool_input.get("request_id"))
    if named is not None:
        return named
    for name in URL_INPUTS:
        found = request_id_in_url(tool_input.get(name))
        if found is not None:
            return found
    return None
