"""The PreToolUse engine: one verdict for each call to a tool of a fal MCP server."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Protocol

from falkit.billable_request import BadRequestError, BillableRequest, read_request
from falkit.config import (
    BREAKER_STRIKES,
    INLINE_UPLOAD_LIMIT_CHARS,
    STALE_AFTER_DAYS,
    UNHEARD_ASK_MODES,
)
from falkit.estimate import Estimate, Estimator
from falkit.estimate_core import PRECISION, usd
from falkit.hook_batch import BATCH_TOOL, ITEM_TOOL, BatchItem, read_batch
from falkit.hook_io import Decision, ToolCall
from falkit.hook_messages import (
    ask_message,
    asked_again_message,
    confirmation_message,
    overrun_message,
    unanswered_ask_refusal,
    unheard_ask_instruction,
    unresolved_forms_message,
)
from falkit.journal_sent import Held, SentSink
from falkit.ledger import Ledger, LedgerSession
from falkit.ledger_entry import Budget, Duplicate, Entry
from falkit.ledger_file import LedgerStorageError
from falkit.ledger_money import (
    Confirmation,
    charge_of,
    find_overrun,
    needs_confirmation,
    remaining_usd,
)
from falkit.ledger_state import UNHEARD_RULE
from falkit.models import UnknownEndpointError, UnpricedError
from falkit.plan_input import forms_in
from falkit.price_compare import LiveEstimate, LiveEstimator
from falkit.text import clipped
from falkit.tools import ToolRow, ToolTable, short_name

LOG = logging.getLogger(__name__)

# Long enough for the numbers of a cap message, short enough for a ledger row.
MAX_RECORDED_MESSAGE = 400
# What run_model waits for a job before it hands back a request id (fal MCP docs, 2026-10-24).
RUN_MODEL_WAIT_SECONDS = 45


@dataclass(frozen=True)
class Verdict:
    """The answer to one call: allow, deny or ask, or None to leave it to the permission flow."""

    decision: Decision | None
    reason: str
    rule: str


def _spends_nothing(row: ToolRow) -> Verdict:
    # An allow would skip the user's permission prompt, so a call that spends nothing gets none.
    return Verdict(None, f"{row.name} spends nothing", row.tool_class)


def _account(row: ToolRow) -> Verdict:
    reason = f"{row.name} changes the account that fal bills. Allow it only if that is meant."
    return Verdict("ask", reason, "account")


def _library(row: ToolRow) -> Verdict:
    reason = (
        f"{row.name} writes the user's fal library (assets, tags, collections or entities). "
        "Allow it only if the user asked for that."
    )
    return Verdict("ask", reason, "library")


# The classes whose answer is in the table alone: no reservation, no refusal to record.
_BY_TABLE: Mapping[str, Callable[[ToolRow], Verdict]] = MappingProxyType(
    {
        "free": _spends_nothing,
        "platform_read": _spends_nothing,
        "account": _account,
        "library": _library,
    }
)


def _logged(call: ToolCall, verdict: Verdict) -> Verdict:
    # A name that ends in the separator has no short form; the whole name still identifies it.
    name = short_name(call.tool_name) or call.tool_name
    LOG.info("%s: %s by %s", clipped(name), verdict.decision or "no decision", verdict.rule)
    return verdict


def answer_by_table(tools: ToolTable, call: ToolCall) -> Verdict | None:
    """The verdict on a call whose class the table answers alone; None when the guard must judge."""
    row = tools.lookup(call.tool_name)
    answer = None if row is None else _BY_TABLE.get(row.tool_class)
    return None if row is None or answer is None else _logged(call, answer(row))


@dataclass(frozen=True)
class _Hold:
    """What a reservation holds, and how the call got past the questions."""

    usd: float
    asked: bool = False
    # The refused call whose question the person approved in the chat.
    approval: str | None = None


@dataclass
class _Locked:
    """A call judged while the ledger lock is held, with the way to record a refusal."""

    session: LedgerSession
    call: ToolCall
    tool: str
    # Filled as reservations are written, so the journal hears of them after the lock is let go.
    held: list[Held] = field(default_factory=list)
    # The index of the batch item being judged, named in every refusal about it.
    item: int | None = None

    def deny(
        self,
        rule: str,
        message: str,
        request: BillableRequest | None = None,
        cost: float | None = None,
    ) -> Verdict:
        if self.item is not None:
            message = f"Item {self.item}: {message}"
        fields: dict[str, object] = {
            "tool": self.tool,
            "rule": rule,
            "message": clipped(message, MAX_RECORDED_MESSAGE),
            "tool_use_id": self.call.tool_use_id,
        }
        if request is not None:
            fields.update(endpoint=request.endpoint, input_sha256=request.input_sha256)
        if cost is not None:
            fields["usd_worst_case"] = cost
        self.session.append("denied", **fields)
        return Verdict("deny", message, rule)


@dataclass(frozen=True)
class _Quote:
    """A request priced at the worst of the bundled and the live price, with its questions."""

    priced: Estimate
    asks: list[tuple[str, str]]

    @property
    def cost(self) -> float:
        return self.priced.worst_case_usd


class OfferedInputs(Protocol):
    """The inputs a checked plan offered at a shown worst case (`falkit plan next`)."""

    def covers(self, endpoint: str, input_sha256: str, cost_usd: float) -> bool: ...


class PreGuard:
    """Decides every call to a fal MCP tool; a billable one is reserved under the ledger lock."""

    def __init__(
        self,
        tools: ToolTable,
        estimator: Estimator,
        ledger: Ledger,
        live: LiveEstimator | None = None,
        *,
        sent: SentSink | None = None,
        offers: OfferedInputs | None = None,
    ) -> None:
        self._tools = tools
        self._estimator = estimator
        self._ledger = ledger
        self._live = live
        self._sent = sent
        self._offers = offers
        self._by_class: dict[str, Callable[[ToolCall, ToolRow], Verdict]] = {
            "blocked": self._blocked,
            "upload": self._upload,
            "billable": self._billable,
        }

    def judge(self, call: ToolCall) -> Verdict:
        answered = answer_by_table(self._tools, call)
        if answered is not None:
            return answered
        row = self._tools.lookup(call.tool_name)
        if row is not None:
            return _logged(call, self._by_class[row.tool_class](call, row))
        name = short_name(call.tool_name) or call.tool_name
        message = (
            f"The fal tool {name!r} is not audited by the fal-media plugin, so it is "
            "blocked. Use the documented tools, or run `falkit doctor`."
        )
        return _logged(call, self._deny_outside(call, name, "unaudited", message))

    def _blocked(self, call: ToolCall, row: ToolRow) -> Verdict:
        return self._deny_outside(call, row.name, "blocked", row.reason)

    def _upload(self, call: ToolCall, row: ToolRow) -> Verdict:
        arguments = call.tool_input
        data = arguments.get("data")
        url = arguments.get("url")
        if isinstance(data, str) and len(data) > INLINE_UPLOAD_LIMIT_CHARS:
            return self._deny_outside(
                call,
                row.name,
                "upload_too_big",
                f"Inline base64 of {len(data)} characters is too large for a tool call. Call "
                "upload_file with prepare_upload true, file_name and file_size instead, send the "
                "file with `falkit upload PATH --url UPLOAD_URL --file-url FILE_URL`, and pass "
                "the file_url of that answer to the model.",
            )
        has_url = isinstance(url, str) and bool(url.strip())
        has_data = isinstance(data, str) and bool(data)
        if arguments.get("prepare_upload") is True or has_url or has_data:
            return Verdict(None, "upload_file stages a file and spends nothing", "upload")
        return self._deny_outside(
            call,
            row.name,
            "upload_unclear",
            "upload_file needs prepare_upload (for a local file), a public url, or small "
            "base64 data.",
        )

    def _deny_outside(self, call: ToolCall, tool: str, rule: str, message: str) -> Verdict:
        """Refuses a call that needs no decision from the ledger, and records the refusal."""
        try:
            with self._ledger.locked() as session:
                return _Locked(session, call, tool).deny(rule, message)
        except LedgerStorageError as error:
            # The refusal stands; only its record is lost.
            LOG.warning("cannot record the refusal %s: %s", rule, error)
            return Verdict("deny", message, rule)

    def _billable(self, call: ToolCall, row: ToolRow) -> Verdict:
        held: list[Held] = []
        try:
            with self._ledger.locked() as session:
                session.expire_reservations()
                locked = _Locked(session, call, row.name)
                verdict = (
                    self._decide_batch(locked) if row.name == BATCH_TOOL else self._decide(locked)
                )
                held = locked.held
        except LedgerStorageError as error:
            LOG.warning("the ledger cannot be used: %s", error)
            return Verdict(
                "deny",
                f"The ledger cannot be used ({clipped(str(error))}), so no billable call can be "
                "reserved. Try again in a moment; if it persists, run `falkit doctor`.",
                "ledger_unavailable",
            )
        self._journal_sent(held)
        return verdict

    def _journal_sent(self, held: list[Held]) -> None:
        """Hands the reserved requests to the journal; the call goes on whatever happens."""
        if self._sent is None:
            return
        for each in held:
            try:
                self._sent.record(each)
            except Exception:
                # The journal is evidence and not the guard: no fault of it may block a call.
                LOG.warning(
                    "the journal did not take the input of %s; the call goes on",
                    each.call_id,
                    exc_info=True,
                )

    @staticmethod
    def _damaged(locked: _Locked) -> Verdict | None:
        state = locked.session.state
        if not state.damaged:
            return None
        first = state.damaged[0]
        return locked.deny(
            "ledger_damaged",
            f"The ledger has {len(state.damaged)} damaged line(s), the first at line "
            f"{first.line_number}, so spending is stopped until it is checked. Run "
            "`falkit doctor`.",
        )

    def _decide(self, locked: _Locked) -> Verdict:
        state = locked.session.state
        damaged = self._damaged(locked)
        if damaged is not None:
            return damaged
        try:
            request = read_request(locked.call.tool_input)
        except BadRequestError as error:
            return locked.deny("bad_input", f"Cannot price this call: {error}.")
        forms = forms_in(request.payload)
        if forms:
            return locked.deny("unresolved_form", unresolved_forms_message(forms), request)
        held = state.entry(locked.call.tool_use_id)
        if held is not None:
            return self._held(locked, request, held)
        budget = state.budget
        if budget is None:
            return locked.deny(
                "no_budget",
                "No budget is set, so no billable fal call can run. Ask the user to set one: "
                "`falkit budget set --total USD`.",
                request,
            )
        refusal = self._trip_or_sync_problem(locked, request)
        if refusal is not None:
            return refusal
        return self._price_and_reserve(locked, request, budget)

    def _held(self, locked: _Locked, request: BillableRequest, held: Entry) -> Verdict:
        """A call that was judged before: the same request keeps its reservation, no more."""
        if (held.endpoint, held.input_sha256) == (request.endpoint, request.input_sha256):
            if held.unanswered_ask:
                # A second run of the hooks for one call must not turn the question into a yes.
                message = asked_again_message(locked.tool, request, held)
                return Verdict("ask", message, "already_asked")
            reason = f"This call already holds its reservation of {usd(held.usd_reserved)}."
            return Verdict("allow", reason, "already_reserved")
        return locked.deny(
            "tool_use_reused",
            f"The call id {locked.call.tool_use_id} already holds a reservation for another "
            "request.",
            request,
        )

    def _trip_or_sync_problem(self, locked: _Locked, request: BillableRequest) -> Verdict | None:
        """Steps 2 and 3 of the order: the breaker, and a synchronous run of a slow endpoint."""
        if locked.session.state.breaker_tripped:
            return locked.deny(
                "breaker",
                f"The circuit breaker is open: the last {BREAKER_STRIKES} billable calls ended in "
                "authentication, lock or unclassified failures. Check the sign-in and the "
                "account, then run `falkit breaker reset`.",
                request,
            )
        if locked.tool == "run_model" and self._sync_ok(request.endpoint) is False:
            return locked.deny(
                "async_only",
                f"run_model waits only {RUN_MODEL_WAIT_SECONDS} s and {request.endpoint} is not "
                "marked sync_ok, so a timeout would leave a running job with no recorded id. Use "
                "submit_job, then wait_for_jobs.",
                request,
            )
        return None

    def _sync_ok(self, endpoint: str) -> bool | None:
        try:
            return self._estimator.models.model_for(endpoint).endpoints[endpoint].sync_ok
        except UnknownEndpointError:
            return None

    def _quote(self, locked: _Locked, request: BillableRequest) -> _Quote | Verdict:
        """Steps 4 to 6 of the order: the price with its questions, and the earlier takes."""
        priced = self._price(locked, request)
        if isinstance(priced, Verdict):
            return priced
        live = self._live_estimate(priced)
        asks = self._estimate_asks(priced) + self._live_asks(live)
        if live is not None and live.worst_case_usd > priced.worst_case_usd:
            LOG.info(
                "%s: the live price raises the worst case from %s to %s",
                request.endpoint,
                usd(priced.worst_case_usd),
                usd(live.worst_case_usd),
            )
            priced = replace(priced, worst_case_usd=live.worst_case_usd)
        duplicate = locked.session.state.duplicate_of(request.endpoint, request.input_sha256)
        if duplicate is not None:
            found = self._duplicate(locked, request, duplicate, priced.worst_case_usd)
            if isinstance(found, Verdict):
                return found
            asks.append(found)
        return _Quote(priced, asks)

    def _price_and_reserve(
        self, locked: _Locked, request: BillableRequest, budget: Budget
    ) -> Verdict:
        quote = self._quote(locked, request)
        if isinstance(quote, Verdict):
            return quote
        priced, asks, cost = quote.priced, quote.asks, quote.cost
        spend = locked.session.spend()
        overrun = find_overrun(budget, spend, cost)
        if overrun is not None:
            return locked.deny("cap_" + overrun.cap, overrun_message(overrun), request, cost)
        confirmation = needs_confirmation(budget, spend, cost)
        if confirmation is not None and not self._offered_share(confirmation, request, cost):
            asks.append(("confirm", confirmation_message(confirmation, cost)))
        remaining = remaining_usd(budget, spend) - cost
        if asks and locked.call.permission_mode in UNHEARD_ASK_MODES:
            approved = self._approval_or_refusal(locked, request, priced, asks)
            if isinstance(approved, Verdict):
                return approved
            return self._reserve(locked, request, _Hold(cost, approval=approved), remaining)
        if asks:
            return self._ask(locked, request, priced, asks)
        return self._reserve(locked, request, _Hold(cost), remaining)

    @staticmethod
    def _approval_or_refusal(
        locked: _Locked, request: BillableRequest, priced: Estimate, asks: list[tuple[str, str]]
    ) -> Verdict | str:
        """The refused call whose yes covers this input, or a refusal where nobody would see the
        question: an ask in these modes runs the call unseen."""
        session = locked.session
        approval = session.state.approval_for(request.endpoint, request.input_sha256, session.now())
        if approval is not None:
            LOG.info("%s: approved in the chat for %s", request.endpoint, approval.call)
            return approval.call
        mode = locked.call.permission_mode or "unknown"
        reason = " ".join(
            [
                ask_message(locked.tool, request, priced, asks),
                unheard_ask_instruction(locked.call.tool_use_id, mode),
            ]
        )
        LOG.info(
            "%s: %s mode would run the question unseen, so it is refused", request.endpoint, mode
        )
        return locked.deny(UNHEARD_RULE, reason, request, priced.worst_case_usd)

    def _offered_share(
        self, confirmation: Confirmation, request: BillableRequest, cost: float
    ) -> bool:
        """A plan's shown worst case already covered this input, so its share of what remains is
        no new question; the threshold and the caps still are."""
        if confirmation.reason != "share" or self._offers is None:
            return False
        try:
            covered = self._offers.covers(request.endpoint, request.input_sha256, cost)
        except LedgerStorageError as error:
            LOG.warning("the plan offers could not be read, so the share is asked: %s", error)
            return False
        if covered:
            LOG.info(
                "%s: share of the budget not asked, a checked plan offered it", request.endpoint
            )
        return covered

    def _price(self, locked: _Locked, request: BillableRequest) -> Estimate | Verdict:
        try:
            return self._estimator.estimate(request.endpoint, request.payload)
        except UnknownEndpointError:
            return locked.deny(
                "unknown_endpoint",
                f"No price rule exists for {request.endpoint}, so its cost cannot be reserved. "
                "Use a priced endpoint, or ask the user to add this one to data/models.json.",
                request,
            )
        except UnpricedError as error:
            return locked.deny("unpriceable", f"This input cannot be priced: {error}.", request)

    @staticmethod
    def _estimate_asks(estimate: Estimate) -> list[tuple[str, str]]:
        asks = [("price_unstated", text) for text in estimate.asks]
        if estimate.stale:
            oldest = max(estimate.stale, key=lambda item: item.age_days)
            asks.append(
                (
                    "price_stale",
                    f"{len(estimate.stale)} price row(s) behind this estimate are over "
                    f"{STALE_AFTER_DAYS} days old (the oldest, {oldest.fact.id}, is "
                    f"{oldest.age_days} days); check the price with get_pricing first.",
                )
            )
        return asks

    def _live_estimate(self, estimate: Estimate) -> LiveEstimate | None:
        """The request at the price fal last quoted; a fault here means the bundled price alone."""
        if self._live is None:
            return None
        try:
            return self._live.estimate_at_live(estimate)
        except Exception:
            # Saved prices only add to the bundled ones, so a damaged store must not stop a call.
            LOG.warning("live price of %s could not be checked", estimate.endpoint, exc_info=True)
            return None

    @staticmethod
    def _live_asks(live: LiveEstimate | None) -> list[tuple[str, str]]:
        if live is None or live.question is None:
            return []
        return [("price_live", live.question)]

    @staticmethod
    def _duplicate(
        locked: _Locked, request: BillableRequest, duplicate: Duplicate, cost: float
    ) -> Verdict | tuple[str, str]:
        """Step 6: a call in flight is refused, an earlier take only asks."""
        earlier = duplicate.entry
        if duplicate.kind == "in_flight":
            if earlier.unanswered_ask:
                rule, message = unanswered_ask_refusal(earlier)
                return locked.deny(rule, message, request, cost)
            if earlier.state == "orphaned":
                return locked.deny(
                    "duplicate_orphaned",
                    f"An identical call ({earlier.tool_use_id}) is recorded as orphaned: no reply "
                    "was recorded, so it may be running. Check the fal dashboard and run "
                    "`falkit orphans`; do not resubmit.",
                    request,
                    cost,
                )
            where = earlier.request_id or f"{earlier.tool_use_id}, with no request id yet"
            return locked.deny(
                "duplicate_in_flight",
                f"An identical call is already in flight as {where}. Poll it with wait_for_jobs; "
                "do not resubmit. Once its result is recorded, an identical retake asks for "
                "confirmation as duplicate_finished.",
                request,
                cost,
            )
        if duplicate.kind == "finished":
            return (
                "duplicate_finished",
                f"An identical input already produced a result (call {earlier.tool_use_id}, "
                f"{earlier.state}); another take costs up to {usd(cost)}.",
            )
        if duplicate.kind == "billed":
            return (
                "duplicate_billed",
                f"An identical call ({earlier.tool_use_id}) was confirmed as billed at "
                f"{usd(charge_of(earlier))}, but no result of it was recorded. To fetch what was "
                f"paid for, record where it is: `falkit note {earlier.tool_use_id} --output URL`. "
                f"Another take costs up to {usd(cost)}.",
            )
        return (
            "duplicate_error",
            f"An identical call ended in {earlier.error_kind} (call {earlier.tool_use_id}, "
            f"{earlier.state}) and may have been billed; running it again costs up to "
            f"{usd(cost)}.",
        )

    def _ask(
        self,
        locked: _Locked,
        request: BillableRequest,
        priced: Estimate,
        asks: list[tuple[str, str]],
    ) -> Verdict:
        """Holds the worst case before the question, so a yes that no hook hears of is counted."""
        self._record(locked, request, _Hold(priced.worst_case_usd, asked=True))
        LOG.info(
            "%s: %s held until the person answers", request.endpoint, usd(priced.worst_case_usd)
        )
        return Verdict("ask", ask_message(locked.tool, request, priced, asks), asks[0][0])

    @staticmethod
    def _record(
        locked: _Locked, request: BillableRequest, hold: _Hold, key: str | None = None
    ) -> None:
        """Writes the reservation; a job of a batch has a key and the tool of a single call."""
        call = locked.call
        tool = locked.tool if key is None else ITEM_TOOL
        key = call.tool_use_id if key is None else key
        locked.session.append(
            "reserved",
            tool_use_id=key,
            tool=tool,
            endpoint=request.endpoint,
            input_sha256=request.input_sha256,
            usd_reserved=hold.usd,
            cwd=call.cwd,
            marker=request.marker,
            asked=hold.asked or None,
            session=call.session_id,
            approval=hold.approval,
        )
        locked.held.append(Held(key, tool, request, asked=hold.asked))

    def _reserve(
        self, locked: _Locked, request: BillableRequest, hold: _Hold, remaining: float
    ) -> Verdict:
        self._record(locked, request, hold)
        return Verdict(
            "allow",
            f"Reserved up to {usd(hold.usd)} for {request.endpoint}; {usd(remaining)} of the "
            "budget remains.",
            "reserved",
        )

    def _decide_batch(self, locked: _Locked) -> Verdict:
        """A submit_jobs call: every request is priced like a submit_job, and the batch is refused
        whole unless all of them fit; each one is then held as a call of its own."""
        damaged = self._damaged(locked)
        if damaged is not None:
            return damaged
        state = locked.session.state
        try:
            items = read_batch(locked.call.tool_use_id, locked.call.tool_input)
        except BadRequestError as error:
            return locked.deny("bad_input", f"Cannot price this call: {error}.")
        for item in items:
            forms = forms_in(item.request.payload)
            if forms:
                locked.item = item.index
                return locked.deny("unresolved_form", unresolved_forms_message(forms), item.request)
        entries = [state.entry(item.key) for item in items]
        if any(entry is not None for entry in entries):
            return self._held_batch(locked, items, entries)
        budget = state.budget
        if budget is None:
            return locked.deny(
                "no_budget",
                "No budget is set, so no billable fal call can run. Ask the user to set one: "
                "`falkit budget set --total USD`.",
                items[0].request,
            )
        refusal = self._trip_or_sync_problem(locked, items[0].request)
        if refusal is not None:
            return refusal
        twin = self._twins(locked, items)
        if twin is not None:
            return twin
        quotes = self._quote_all(locked, items)
        if isinstance(quotes, Verdict):
            return quotes
        return self._reserve_batch(locked, items, quotes, budget)

    @staticmethod
    def _twins(locked: _Locked, items: tuple[BatchItem, ...]) -> Verdict | None:
        """Two requests of one batch with the same input would be two bills for one take."""
        first: dict[tuple[str, str], BatchItem] = {}
        for item in items:
            identity = (item.request.endpoint, item.request.input_sha256)
            earlier = first.setdefault(identity, item)
            if earlier is not item:
                return locked.deny(
                    "duplicate_in_batch",
                    f"The batch sends the same request to {item.request.endpoint} twice, as items "
                    f"{earlier.index} and {item.index}. Send it once.",
                    item.request,
                )
        return None

    def _quote_all(self, locked: _Locked, items: tuple[BatchItem, ...]) -> list[_Quote] | Verdict:
        quotes: list[_Quote] = []
        for item in items:
            locked.item = item.index
            quote = self._quote(locked, item.request)
            if isinstance(quote, Verdict):
                return quote
            quotes.append(quote)
        locked.item = None
        return quotes

    def _reserve_batch(
        self, locked: _Locked, items: tuple[BatchItem, ...], quotes: list[_Quote], budget: Budget
    ) -> Verdict:
        spend = locked.session.spend()
        total = 0.0
        for item, quote in zip(items, quotes, strict=True):
            total = round(total + quote.cost, PRECISION)
            overrun = find_overrun(budget, spend, total)
            if overrun is not None:
                locked.item = item.index
                return locked.deny(
                    "cap_" + overrun.cap, overrun_message(overrun), item.request, total
                )
        asks = [
            (rule, f"Item {item.index}: {text}")
            for item, quote in zip(items, quotes, strict=True)
            for rule, text in quote.asks
        ]
        confirmation = needs_confirmation(budget, spend, total)
        if confirmation is not None and not all(
            self._offered_share(confirmation, item.request, quote.cost)
            for item, quote in zip(items, quotes, strict=True)
        ):
            asks.append(("confirm", confirmation_message(confirmation, total)))
        expected = sum(quote.priced.expected_usd for quote in quotes)
        head = (
            f"{locked.tool} with {len(items)} request(s): up to {usd(total)} "
            f"(expected {usd(expected)})."
        )
        message = " ".join([head, *(text for _, text in asks)])
        if asks and locked.call.permission_mode in UNHEARD_ASK_MODES:
            LOG.info("%s: the question of a batch would run unseen, so it is refused", locked.tool)
            instruction = (
                f"In {locked.call.permission_mode} mode the question of a hook reaches nobody, "
                "and a batch has no approval from the chat. Send the requests one by one with "
                "submit_job; nothing was reserved."
            )
            return locked.deny("batch_ask_unheard", f"{message} {instruction}")
        for item, quote in zip(items, quotes, strict=True):
            self._record(locked, item.request, _Hold(quote.cost, asked=bool(asks)), item.key)
        LOG.info("%s: %d request(s) held, %s at worst case", locked.tool, len(items), usd(total))
        if asks:
            return Verdict("ask", message, asks[0][0])
        remaining = remaining_usd(budget, spend) - total
        return Verdict(
            "allow",
            f"Reserved up to {usd(total)} for {len(items)} request(s); {usd(remaining)} of the "
            "budget remains.",
            "reserved",
        )

    @staticmethod
    def _held_batch(
        locked: _Locked, items: tuple[BatchItem, ...], entries: list[Entry | None]
    ) -> Verdict:
        """A batch that was judged before keeps its reservations, no more; a changed or partly
        held one is refused."""
        held = [entry for entry in entries if entry is not None]
        for item, entry in zip(items, entries, strict=True):
            identity = (item.request.endpoint, item.request.input_sha256)
            if entry is not None and (entry.endpoint, entry.input_sha256) != identity:
                locked.item = item.index
                return locked.deny(
                    "tool_use_reused",
                    f"The call id {locked.call.tool_use_id} already holds a reservation for "
                    "another request.",
                    item.request,
                )
        if len(held) != len(items):
            return locked.deny(
                "batch_partly_held",
                f"Only {len(held)} of the {len(items)} requests of call "
                f"{locked.call.tool_use_id} hold a reservation. Run `falkit doctor`, and send the "
                "rest as new calls once the held ones are settled.",
            )
        total = usd(sum(entry.usd_reserved for entry in held))
        if any(entry.unanswered_ask for entry in held):
            message = (
                f"{locked.tool} with {len(items)} request(s): up to {total}. This call was put to "
                "the person already and holds that amount until it is answered."
            )
            return Verdict("ask", message, "already_asked")
        return Verdict(
            "allow", f"This call already holds its reservations of {total}.", "already_reserved"
        )
