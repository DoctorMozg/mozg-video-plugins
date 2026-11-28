"""The state of the ledger, built by replaying its rows in order. Same rows, same state, always."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, fields, replace
from types import MappingProxyType
from typing import Any

from falkit.answer_paths import is_preview_path
from falkit.config import (
    APPROVAL_TTL_SECONDS,
    BREAKER_STRIKES,
    DEFAULT_CONFIRM_ABOVE_USD,
    RESERVATION_TTL_SECONDS,
    SHA_SHOWN,
)
from falkit.expanded_prompt import expanded_prompt_in
from falkit.file_review import Review
from falkit.flagged import Flagged
from falkit.ledger_derived import DERIVED_TOPIC, derived_of_row
from falkit.ledger_entry import (
    CANDIDATE_COUNTS,
    Adoption,
    Allowance,
    Budget,
    Candidates,
    DamagedLine,
    Duplicate,
    DuplicateKind,
    Entry,
    OutputUrl,
    UnheardAsk,
)
from falkit.ledger_events import (
    ALLOWANCE_FIELDS,
    STRIKE_KINDS,
    Event,
    InvalidEventError,
    NewerRowError,
    build_event,
    decode_event,
)
from falkit.ledger_pick import (
    PICK_TOPIC,
    TakePick,
    pick_fields,
    pick_of_row,
    picks_from_record,
)
from falkit.ledger_record import (
    ENTRY_FIELDS,
    RecordError,
    adoption_of,
    adoption_record,
    budget_of,
    budget_record,
    candidates_of,
    candidates_record,
    damage_of,
    damage_record,
    entry_of,
    entry_record,
    items,
    sized,
)
from falkit.text import clipped, quoted
from falkit.validate import is_sha256, is_whole

LOG = logging.getLogger(__name__)

LINK_FIELDS = ("request_id", "status_url", "response_url", "cancel_url")
# The topic of a note row that a person wrote with `falkit note`; replay takes it as fact.
HAND_NOTE_TOPIC = "recorded_by_hand"
# Candidates ride on a note row: a new kind would read as damage to an older falkit.
CANDIDATES_TOPIC = "candidates"
LINK_TOPIC = "link"
# A refusal in place of a question nobody would see, and the note of the person's yes to it.
UNHEARD_RULE = "ask_unheard"
APPROVED_TOPIC = "approved_once"
_BEFORE_RESULT = frozenset({"reserved", "orphaned", "pending"})
# A call that failed can still be failed again, with the reason that is known later.
_CAN_FAIL = _BEFORE_RESULT | {"refused", "failed"}
_BEYOND_RESULT = frozenset({"fetched", "verified"})
_MAX_ANOMALIES = 50
# When several earlier calls repeat a new one, the first kind in this list is the one told.
_DUPLICATE_ORDER: tuple[DuplicateKind, ...] = ("in_flight", "finished", "billed", "error")

# Heterogeneous keyword arguments for `_evolved`; the field names are the type check.
Changes = dict[str, Any]
_ENTRY_FIELDS = frozenset(field.name for field in fields(Entry))


def _evolved(entry: Entry, **changes: object) -> Entry:
    """`dataclasses.replace` without re-running `__init__`, which replay would do for most rows.
    Sound only while Entry has no `__post_init__`, no slots and no checks; tests pin that."""
    if not _ENTRY_FIELDS.issuperset(changes):
        unknown = ", ".join(repr(name) for name in sorted(changes.keys() - _ENTRY_FIELDS))
        raise TypeError(f"Entry has no field {unknown}")
    updated: Entry = object.__new__(Entry)
    updated.__dict__.update(entry.__dict__, **changes)
    return updated


def _duplicate_kind(entry: Entry) -> DuplicateKind | None:
    """What an earlier call means for a new one with the same input; None when nothing."""
    if entry.state == "orphaned" and entry.settled_usd is not None:
        # A person looked the orphan up: nobody waits for it, and a free one is no reason to ask.
        return "billed" if entry.settled_usd > 0 else None
    if entry.in_flight:
        return "in_flight"
    if entry.has_result:
        return "finished"
    if entry.state in ("refused", "failed") and not entry.failed_free:
        return "error"
    return None


def _fullness(entry: Entry) -> tuple[bool, bool, float]:
    """How far the rows of a call went: answered, then settled, then the latest end."""
    return (not entry.in_flight, entry.settled_usd is not None, entry.ended_at or 0.0)


def _output_urls(entry: Entry, event: Event) -> tuple[OutputUrl, ...]:
    """The links of a completion that point to files the job made. Rows written before previews
    were skipped hold them too, and replay drops them, so such a call can still be verified.
    """
    links = [OutputUrl(str(o["path"]), str(o["url"])) for o in event.objects("urls")]
    kept = tuple(link for link in links if not is_preview_path(link.path))
    if len(kept) < len(links):
        LOG.info("%s: %d preview link(s) are not output", entry.tool_use_id, len(links) - len(kept))
    return kept


def split_rows(data: bytes) -> tuple[bytes, bytes]:
    """The whole rows of ledger bytes, up to the last newline, and what follows it."""
    end = data.rfind(b"\n") + 1
    return data[:end], data[end:]


class LedgerState:
    """Every call of the ledger and what the rows say of it, plus the damage found while reading."""

    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}
        self._by_request: dict[str, str] = {}
        self._by_input: dict[tuple[str, str], list[str]] = {}
        self._adoptions: dict[tuple[str, str], list[Adoption]] = {}
        self.budget: Budget | None = None
        # The latest candidates row of each plan id; whether it fits the plan file is the reader's.
        self._candidates: dict[str, Candidates] = {}
        # The latest pick of each request, by plan id and request id.
        self._picks: dict[tuple[str, str], TakePick] = {}
        self._plan_links: dict[str, set[str]] = {}
        self._unheard: dict[str, UnheardAsk] = {}
        self.breaker_streak = 0
        self.damaged: list[DamagedLine] = []
        self.torn_tail: DamagedLine | None = None
        self.torn_closed: list[DamagedLine] = []
        self.anomalies: list[str] = []
        self.event_count = 0
        self.last_event_at: float | None = None
        self._handlers: dict[str, Callable[[Event], None]] = {
            "budget": self._on_budget,
            "denied": self._on_denied,
            "reserved": self._on_reserved,
            "pending": self._on_pending,
            "status": self._on_status,
            "completed": self._on_completed,
            "fetched": self._on_fetched,
            "verified": self._on_verified,
            "refused": self._on_failure,
            "failed": self._on_failure,
            "cancelled": self._on_cancelled,
            "orphaned": self._on_orphaned,
            "released": self._on_released,
            "settled": self._on_settled,
            "reviewed": self._on_reviewed,
            "adopted": self._on_adopted,
            "breaker": self._ignore,
            "note": self._on_note,
        }

    @classmethod
    def replay(cls, data: bytes) -> LedgerState:
        """Reads the whole file; a bad line is noted and skipped, so no row around it is lost."""
        state = cls()
        rows, tail = split_rows(data)
        state.read_cut_off(tail, state.read_rows(rows, 0) + 1)
        return state

    def read_rows(self, rows: bytes, lines_before: int) -> int:
        """Takes in whole rows, numbered after `lines_before`; gives the number of the last line."""
        lines = rows.split(b"\n")
        if lines.pop():
            raise ValueError("rows must end with a newline")
        for number, raw in enumerate(lines, start=lines_before + 1):
            self._read_line(number, raw, terminated=True)
        return lines_before + len(lines)

    def read_cut_off(self, tail: bytes, number: int) -> None:
        """Takes in what follows the last newline, a row cut off while it was written, if any."""
        if tail:
            self._read_line(number, tail, terminated=False)
        if self.damaged or self.torn_tail:
            LOG.warning(
                "the ledger has %d damaged line(s) and %s cut-off row",
                len(self.damaged),
                "a" if self.torn_tail else "no",
            )

    def as_record(self) -> dict[str, object]:
        """The state as plain JSON values; only whole rows are in it, so no cut-off row is."""
        if self.torn_tail is not None:
            raise ValueError("a state with a cut-off row is not kept, as the row may still grow")
        return {
            "entry_fields": list(ENTRY_FIELDS),
            "entries": [entry_record(entry) for entry in self._entries.values()],
            "by_request": dict(self._by_request),
            "by_input": [[*key, list(calls)] for key, calls in self._by_input.items()],
            "adoptions": [
                adoption_record(each) for held in self._adoptions.values() for each in held
            ],
            "budget": None if self.budget is None else budget_record(self.budget),
            "candidates": [candidates_record(row) for row in self._candidates.values()],
            "picks": [pick_fields(pick) for pick in self._picks.values()],
            "links": {plan: sorted(calls) for plan, calls in self._plan_links.items()},
            "unheard": [asdict(ask) for ask in self._unheard.values()],
            "breaker_streak": self.breaker_streak,
            "damaged": [damage_record(line) for line in self.damaged],
            "torn_closed": [damage_record(line) for line in self.torn_closed],
            "anomalies": list(self.anomalies),
            "event_count": self.event_count,
            "last_event_at": self.last_event_at,
        }

    @classmethod
    def from_record(cls, record: object) -> LedgerState:
        """The state `as_record` gave; a record of another shape raises RecordError."""
        if not isinstance(record, dict):
            raise RecordError(f"the state must be an object, got {quoted(record)}")
        if record.get("entry_fields") != list(ENTRY_FIELDS):
            raise RecordError("the entries were written with other fields than this falkit has")
        try:
            return cls._from_parts(record)
        except (KeyError, TypeError, ValueError) as error:
            raise RecordError(f"the state cannot be read back: {error}") from error

    @classmethod
    def _from_parts(cls, record: Mapping[str, Any]) -> LedgerState:
        state = cls()
        for value in items(record["entries"], "entries"):
            entry = entry_of(value)
            state._entries[entry.tool_use_id] = entry
        state._by_request = {str(key): str(call) for key, call in record["by_request"].items()}
        for endpoint, sha, calls in (sized(each, 3, "a key") for each in record["by_input"]):
            state._by_input[(endpoint, sha)] = [str(call) for call in items(calls, "calls")]
        for value in items(record["adoptions"], "adoptions"):
            adoption = adoption_of(value)
            state._adoptions.setdefault((adoption.plan_id, adoption.step_id), []).append(adoption)
        budget = record["budget"]
        state.budget = None if budget is None else budget_of(budget)
        for value in items(record["candidates"], "candidates"):
            row = candidates_of(value)
            state._candidates[row.plan_id] = row
        state._picks = picks_from_record(record["picks"])
        for plan, calls in record["links"].items():
            state._plan_links[str(plan)] = {str(call) for call in items(calls, "links")}
        for value in items(record["unheard"], "unheard"):
            ask = UnheardAsk(**value)
            state._unheard[ask.call] = ask
        state.breaker_streak = int(record["breaker_streak"])
        state.damaged = [damage_of(line) for line in items(record["damaged"], "damaged")]
        state.torn_closed = [damage_of(line) for line in items(record["torn_closed"], "torn")]
        state.anomalies = [str(text) for text in items(record["anomalies"], "anomalies")]
        state.event_count = int(record["event_count"])
        last = record["last_event_at"]
        state.last_event_at = None if last is None else float(last)
        return state

    @classmethod
    def merged(cls, states: Sequence[LedgerState]) -> LedgerState:
        """The calls of several ledgers as one snapshot to read, ordered by when each began; the
        first is the home's own, so its budget and cut-off row stand. Nothing is written back."""
        if not states or not all(isinstance(state, LedgerState) for state in states):
            raise ValueError(f"states must be one LedgerState or more, got {quoted(states)}")
        merged = cls()
        held: dict[str, Entry] = {}
        for state in states:
            for entry in state.entries.values():
                known = held.get(entry.tool_use_id)
                if known is None:
                    held[entry.tool_use_id] = entry
                elif known != entry:
                    # Rows carried into a second home for the guard are a part of the call's rows.
                    LOG.warning(
                        "the call %s is in two of the ledgers; the fuller copy is read",
                        entry.tool_use_id,
                    )
                    held[entry.tool_use_id] = max(known, entry, key=_fullness)
        # A stable sort keeps the order of the replay where two calls began at the same moment.
        for entry in sorted(held.values(), key=lambda each: each.started_at):
            merged._entries[entry.tool_use_id] = entry
            if entry.request_id is not None:
                merged._by_request.setdefault(entry.request_id, entry.tool_use_id)
        for state in states:
            for key, calls in state._by_input.items():
                known_calls = merged._by_input.setdefault(key, [])
                known_calls.extend(call for call in calls if call not in known_calls)
            for key, adoptions in state._adoptions.items():
                known_adoptions = merged._adoptions.setdefault(key, [])
                known_adoptions.extend(each for each in adoptions if each not in known_adoptions)
            merged.damaged.extend(state.damaged)
            merged.anomalies.extend(state.anomalies)
            merged.event_count += state.event_count
        own = states[0]
        merged.budget, merged.breaker_streak = own.budget, own.breaker_streak
        merged._candidates = dict(own._candidates)
        merged._picks = dict(own._picks)
        for state in states:
            for plan, linked in state._plan_links.items():
                merged._plan_links.setdefault(plan, set()).update(linked)
        merged.torn_tail, merged.torn_closed = own.torn_tail, list(own.torn_closed)
        merged.last_event_at = max(
            (state.last_event_at for state in states if state.last_event_at is not None),
            default=None,
        )
        LOG.info("%d call(s) of %d ledger(s) read as one", len(held), len(states))
        return merged

    def _read_line(self, number: int, raw: bytes, *, terminated: bool) -> None:
        if not raw.strip():
            return
        try:
            event = decode_event(raw)
        except InvalidEventError as error:
            newer = error.written_by if isinstance(error, NewerRowError) else None
            line = DamagedLine(
                number, len(raw), hashlib.sha256(raw).hexdigest(), clipped(str(error)), newer
            )
            if terminated:
                self.damaged.append(line)
            else:
                self.torn_tail = line
            return
        self.apply(event)

    def close_torn_tail(self) -> DamagedLine | None:
        """The cut-off row is about to get its newline, so it becomes a bad line of the file."""
        line, self.torn_tail = self.torn_tail, None
        if line is not None:
            self.damaged.append(line)
        return line

    def apply(self, event: Event) -> None:
        """Takes one row into the state; replay and live appends both go through here."""
        self._count_for_breaker(event)
        self._handlers[event.kind](event)
        self.event_count += 1
        self.last_event_at = event.t

    @property
    def entries(self) -> Mapping[str, Entry]:
        """All calls, in the order they were reserved."""
        return MappingProxyType(self._entries)

    def entry(self, tool_use_id: str) -> Entry | None:
        return self._entries.get(tool_use_id)

    def entry_for_request(self, request_id: str) -> Entry | None:
        key = self._by_request.get(request_id)
        return None if key is None else self._entries[key]

    def find(self, call: str) -> Entry | None:
        """A call by its tool_use_id, else by its request id: the way `fetch` reads an id."""
        return self.entry(call) or self.entry_for_request(call)

    def candidates_of(self, plan_id: str) -> Candidates | None:
        """The latest count of candidate takes the user set for a plan id, for whichever file."""
        return self._candidates.get(plan_id)

    def picks_of(self, plan_id: str) -> dict[str, TakePick]:
        """The latest pick of each request of a plan id, by request id."""
        return {step: pick for (plan, step), pick in self._picks.items() if plan == plan_id}

    def links_of(self, plan_id: str) -> frozenset[str]:
        """The calls with an unscoped marker that a user linked to the plan id."""
        return frozenset(self._plan_links.get(plan_id, ()))

    def adoptions_of(self, plan_id: str, step_id: str) -> tuple[Adoption, ...]:
        """The passed calls taken for a request of the plan, in the order they were adopted."""
        return tuple(self._adoptions.get((plan_id, step_id), ()))

    def orphans(self, now: float) -> tuple[Entry, ...]:
        """Calls that no hook answered in time: marked orphaned, or reserved past the limit."""
        return tuple(
            entry
            for entry in self._entries.values()
            if entry.state == "orphaned"
            or (entry.state == "reserved" and now - entry.started_at >= RESERVATION_TTL_SECONDS)
        )

    def unheard_ask(self, call: str) -> UnheardAsk | None:
        """The question refused for the call id because nobody would have seen it, if any."""
        return self._unheard.get(call)

    def approval_for(self, endpoint: str, input_sha256: str, now: float) -> UnheardAsk | None:
        """A yes the person gave in the chat for this input, still fresh and not used."""
        for ask in self._unheard.values():
            if (
                (ask.endpoint, ask.input_sha256) == (endpoint, input_sha256)
                and ask.approved_at is not None
                and now - ask.approved_at <= APPROVAL_TTL_SECONDS
            ):
                return ask
        return None

    @property
    def breaker_tripped(self) -> bool:
        return self.breaker_streak >= BREAKER_STRIKES

    def duplicate_of(self, endpoint: str, input_sha256: str) -> Duplicate | None:
        """The earlier call that a new call with this endpoint and input would repeat, if any."""
        latest: dict[DuplicateKind, Entry] = {}
        for key in self._by_input.get((endpoint, input_sha256), ()):
            entry = self._entries[key]
            kind = _duplicate_kind(entry)
            if kind is not None:
                latest[kind] = entry
        for kind in _DUPLICATE_ORDER:
            if kind in latest:
                return Duplicate(kind, latest[kind])
        return None

    def oldest_unmatched(self, endpoint: str) -> Entry | None:
        """The oldest call of the endpoint whose reply never named a request id."""
        for entry in self._entries.values():
            if (
                entry.endpoint == endpoint
                and entry.state in ("reserved", "orphaned")
                and entry.request_id is None
            ):
                return entry
        return None

    def _count_for_breaker(self, event: Event) -> None:
        if event.kind == "failed":
            error = event.maybe_object("error") or {}
            self.breaker_streak = (
                self.breaker_streak + 1 if error.get("kind") in STRIKE_KINDS else 0
            )
        elif event.kind in ("pending", "completed", "refused", "breaker"):
            self.breaker_streak = 0

    def _anomaly(self, text: str) -> None:
        LOG.warning("ledger anomaly: %s", text)
        if len(self.anomalies) < _MAX_ANOMALIES:
            self.anomalies.append(text)

    def _known(self, event: Event) -> Entry | None:
        key = event.text("tool_use_id")
        entry = self._entries.get(key)
        if entry is None:
            self._anomaly(f"a {event.kind} row names the unknown call {key}")
        return entry

    def _known_fact(self, event: Event) -> Entry | None:
        """The call that a fact from fal is about, with the guess of a session end taken back."""
        entry = self._known(event)
        if entry is None or not entry.released_unchecked:
            return entry
        # Nobody looked the call up, so the zero of the release was a guess: it is an orphan again.
        return self._store(
            entry,
            {
                "state": "orphaned",
                "settled_usd": None,
                "ended_at": None,
                "reason": None,
                "released_unchecked": False,
            },
        )

    def _store(self, entry: Entry, changes: Changes) -> Entry:
        updated = _evolved(entry, **changes)
        self._entries[entry.tool_use_id] = updated
        if updated.request_id is not None:
            holder = self._by_request.setdefault(updated.request_id, updated.tool_use_id)
            if holder != updated.tool_use_id:
                self._anomaly(
                    f"request {updated.request_id} belongs to {holder} and {updated.tool_use_id}"
                )
        return updated

    def _links(self, entry: Entry, event: Event) -> Changes:
        """The ids and urls a row brings, for the ones the call has none of yet."""
        changes: Changes = {}
        for name in LINK_FIELDS:
            value = event.maybe_text(name)
            current = getattr(entry, name)
            if value is None:
                continue
            if current is None:
                changes[name] = value
            elif current != value:
                self._anomaly(f"{name} of {entry.tool_use_id} is {current}, a row says {value}")
        return changes

    def _ignore(self, event: Event) -> None:
        return None

    def _on_budget(self, event: Event) -> None:
        confirm = event.maybe_number("confirm_above_usd")
        self.budget = Budget(
            total_usd=event.number("total_usd"),
            daily_usd=event.maybe_number("daily_usd"),
            confirm_above_usd=DEFAULT_CONFIRM_ABOVE_USD if confirm is None else confirm,
            since=event.maybe_text("since"),
            set_at=event.t,
            allowance=self._allowance(event),
        )

    def _allowance(self, event: Event) -> Allowance | None:
        given = [name for name in ALLOWANCE_FIELDS if name in event.fields]
        if not given:
            return None
        if len(given) < len(ALLOWANCE_FIELDS):
            # Part of an allowance says less than the user gave, so none of it is taken.
            self._anomaly(f"a budget row has {', '.join(given)} without the rest of an allowance")
            return None
        return Allowance(
            usd=event.number("allow_usd"),
            tries=int(event.number("allow_tries")),
            until=event.text("allow_until"),
            reason=event.text("allow_reason"),
        )

    def _on_reserved(self, event: Event) -> None:
        key = event.text("tool_use_id")
        if key in self._entries:
            self._anomaly(f"call {key} was reserved twice; the first reservation stands")
            return
        entry = Entry(
            tool_use_id=key,
            tool=event.text("tool"),
            endpoint=event.text("endpoint"),
            input_sha256=event.text("input_sha256"),
            usd_reserved=event.number("usd_reserved"),
            started_at=event.t,
            marker=event.maybe_text("marker"),
            cwd=event.maybe_text("cwd"),
            session=event.maybe_text("session"),
            late=event.flag("late"),
            asked=event.flag("asked"),
        )
        self._entries[key] = entry
        self._by_input.setdefault((entry.endpoint, entry.input_sha256), []).append(key)
        approval = event.maybe_text("approval")
        if approval is not None and self._unheard.pop(approval, None) is None:
            self._anomaly(f"call {key} used the approval of {approval}, which is not open")

    def _on_pending(self, event: Event) -> None:
        entry = self._known_fact(event)
        if entry is None:
            return
        changes = self._links(entry, event)
        if entry.state in ("reserved", "orphaned"):
            changes["state"] = "pending"
        self._store(entry, changes)

    def _on_status(self, event: Event) -> None:
        entry = self._known_fact(event)
        if entry is not None:
            self._store(entry, {**self._links(entry, event), "last_status": event.text("status")})

    def _on_completed(self, event: Event) -> None:
        entry = self._known_fact(event)
        if entry is None:
            return
        changes = self._links(entry, event)
        if entry.state not in _BEYOND_RESULT:
            changes["state"] = "completed"
        if entry.ended_at is None:
            changes["ended_at"] = event.t
        # Kept from the first completion, because the stored result expires after about an hour.
        if not entry.urls:
            changes["urls"] = _output_urls(entry, event)
        if entry.expanded_prompt is None:
            changes["expanded_prompt"] = expanded_prompt_in(event.maybe_text("body"))
        self._store(entry, changes)

    def _on_fetched(self, event: Event) -> None:
        entry = self._known_fact(event)
        if entry is None:
            return
        changes: Changes = {"files": event.objects("files")}
        if entry.state != "verified":
            changes["state"] = "fetched"
        if entry.ended_at is None:
            changes["ended_at"] = event.t
        self._store(entry, changes)

    def _on_verified(self, event: Event) -> None:
        entry = self._known_fact(event)
        if entry is None:
            return
        changes: Changes = {"state": "verified"}
        if event.maybe_number("usd_charged") is not None:
            changes["verified_usd"] = event.number("usd_charged")
        if "files" in event.fields:
            changes["files"] = event.objects("files")
        if entry.ended_at is None:
            changes["ended_at"] = event.t
        self._store(entry, changes)

    def _on_failure(self, event: Event) -> None:
        entry = self._known(event)
        if entry is None:
            return
        if entry.state not in _CAN_FAIL:
            # A result already exists, so an error on fetching it later says nothing about the job.
            return
        error = event.maybe_object("error") or {}
        self._store(
            entry,
            {
                "state": event.kind,
                "error_kind": error.get("kind"),
                "error_phase": event.text("phase"),
                "error_message": error.get("message_redacted"),
                "error_flagged": Flagged.from_record(error),
                "ended_at": entry.ended_at if entry.ended_at is not None else event.t,
            },
        )

    def _on_cancelled(self, event: Event) -> None:
        entry = self._known(event)
        if entry is None or entry.state not in _BEFORE_RESULT:
            return
        self._store(
            entry,
            {**self._links(entry, event), "state": "cancelled", "ended_at": event.t},
        )

    def _on_orphaned(self, event: Event) -> None:
        entry = self._known(event)
        if entry is not None and entry.state == "reserved":
            self._store(entry, {"state": "orphaned", "reason": event.text("reason")})

    def _on_released(self, event: Event) -> None:
        entry = self._known(event)
        if entry is None:
            return
        changes: Changes = {
            "state": "released",
            "settled_usd": 0.0,
            "reason": event.text("reason"),
            "released_unchecked": event.flag("at_session_end"),
        }
        if entry.ended_at is None:
            changes["ended_at"] = event.t
        self._store(entry, changes)

    def _on_settled(self, event: Event) -> None:
        entry = self._known(event)
        if entry is not None:
            self._store(
                entry,
                {
                    "settled_usd": event.number("usd"),
                    "settle_reason": event.maybe_text("reason"),
                    # A figure from a person is the look that a release at session end lacked.
                    "released_unchecked": False,
                },
            )

    def _on_reviewed(self, event: Event) -> None:
        entry = self._known(event)
        if entry is None:
            return
        digest = event.text("file_sha256")
        if all(file.get("sha256") != digest for file in entry.files):
            self._anomaly(
                f"a reviewed row names a file that {entry.tool_use_id} does not hold "
                f"(sha256 {digest[:SHA_SHOWN]})"
            )
            return
        try:
            review = Review(digest, event.text("verdict"), event.maybe_text("reason"))
        except ValueError as error:
            self._anomaly(f"a reviewed row for {entry.tool_use_id} cannot be used: {error}")
            return
        # The latest verdict on a file replaces the earlier one, as the latest figure does.
        kept = tuple(earlier for earlier in entry.reviews if earlier.sha256 != digest)
        self._store(entry, {"reviews": (*kept, review)})

    def _on_adopted(self, event: Event) -> None:
        entry = self._known(event)
        if entry is None:
            return
        try:
            adoption = Adoption(
                tool_use_id=entry.tool_use_id,
                plan_id=event.text("plan_id"),
                step_id=event.text("step_id"),
                input_sha256=event.text("input_sha256"),
                from_plan_id=event.maybe_text("from_plan_id"),
                from_file_sha256=event.maybe_text("from_file_sha256"),
                from_file=event.maybe_text("from_file"),
                reason=event.text("reason"),
                at=event.t,
                fix_step=event.maybe_text("fix_step"),
                redraw_step=event.maybe_text("redraw_step"),
            )
        except ValueError as error:
            self._anomaly(f"an adopted row for {entry.tool_use_id} cannot be used: {error}")
            return
        held = self._adoptions.setdefault((adoption.plan_id, adoption.step_id), [])
        if any(
            each.tool_use_id == adoption.tool_use_id and each.input_sha256 == adoption.input_sha256
            for each in held
        ):
            # The first row stands, as the first reservation of a call does.
            self._anomaly(f"{entry.tool_use_id} was adopted twice for {adoption.step_id}")
            return
        held.append(adoption)

    def _on_note(self, event: Event) -> None:
        topic = event.text("topic")
        if topic == "torn_tail":
            self._close_torn_fragment(event)
        elif topic == HAND_NOTE_TOPIC:
            self._apply_hand_note(event)
        elif topic == CANDIDATES_TOPIC:
            self._on_candidates(event)
        elif topic == PICK_TOPIC:
            self._on_pick(event)
        elif topic == LINK_TOPIC:
            self._on_link(event)
        elif topic == DERIVED_TOPIC:
            self._on_derived(event)
        elif topic == APPROVED_TOPIC:
            self._on_approved(event)

    def _on_denied(self, event: Event) -> None:
        # Old refusals are of no use once their yes could no longer count, so the map stays small.
        horizon = event.t - 2 * APPROVAL_TTL_SECONDS
        self._unheard = {
            call: ask for call, ask in self._unheard.items() if ask.denied_at >= horizon
        }
        call, endpoint, sha = (
            event.maybe_text(name) for name in ("tool_use_id", "endpoint", "input_sha256")
        )
        if event.text("rule") != UNHEARD_RULE or call is None or endpoint is None or sha is None:
            return
        self._unheard[call] = UnheardAsk(call, endpoint, sha, event.t)

    def _on_approved(self, event: Event) -> None:
        # A note keeps its extra fields unchecked, so the type is the reader's to make sure of.
        call = event.fields.get("call")
        ask = self._unheard.get(call) if isinstance(call, str) else None
        if ask is None:
            self._anomaly(f"an approval names no open refused question: {quoted(call)}")
            return
        self._unheard[ask.call] = replace(ask, approved_at=event.t)

    def _on_pick(self, event: Event) -> None:
        try:
            pick = pick_of_row(event.fields)
        except ValueError as error:
            self._anomaly(
                f"a pick row cannot be used ({error}): {clipped(str(dict(event.fields)))}"
            )
            return
        # The latest row of a request replaces the earlier one: an offer, then its application.
        self._picks[(pick.plan_id, pick.step_id)] = pick

    def _on_derived(self, event: Event) -> None:
        try:
            made = derived_of_row(event.fields)
        except ValueError as error:
            self._anomaly(
                f"a derived row cannot be used ({error}): {clipped(str(dict(event.fields)))}"
            )
            return
        entry = self._entries.get(made.tool_use_id)
        if entry is None:
            self._anomaly(f"a derived row names the unknown call {made.tool_use_id}")
            return
        if all(file.get("sha256") != made.from_sha256 for file in entry.files):
            self._anomaly(
                f"a derived row names a source that {entry.tool_use_id} does not hold "
                f"(sha256 {made.from_sha256[:SHA_SHOWN]})"
            )
            return
        # A file recorded again replaces its earlier row, as a review of the same bytes does.
        kept = tuple(each for each in entry.derived if each.get("sha256") != made.sha256)
        self._store(entry, {"derived": (*kept, made.as_file())})

    def _on_link(self, event: Event) -> None:
        plan_id, calls = event.fields.get("plan_id"), event.fields.get("calls")
        if (
            not isinstance(plan_id, str)
            or not plan_id.strip()
            or not isinstance(calls, list)
            or not all(isinstance(call, str) and call.strip() for call in calls)
        ):
            self._anomaly(f"a link row cannot be used: {clipped(str(dict(event.fields)))}")
            return
        self._plan_links.setdefault(plan_id, set()).update(calls)

    def _on_candidates(self, event: Event) -> None:
        fields = event.fields
        plan_id, sha, keys, n = (
            fields.get(name) for name in ("plan_id", "plan_sha256", "keys", "n")
        )
        if (
            not isinstance(plan_id, str)
            or not plan_id.strip()
            or not is_sha256(sha)
            or not isinstance(keys, list)
            or not keys
            or not all(isinstance(key, str) and key.strip() for key in keys)
            or not is_whole(n)
            or n not in CANDIDATE_COUNTS
        ):
            self._anomaly(f"a candidates row cannot be used: {clipped(str(dict(fields)))}")
            return
        # The latest row of a plan id replaces the earlier one, as the latest budget does.
        self._candidates[plan_id] = Candidates(plan_id, sha, tuple(keys), int(n), event.t)

    def _close_torn_fragment(self, event: Event) -> None:
        digest = event.maybe_text("sha256")
        for index in range(len(self.damaged) - 1, -1, -1):
            if self.damaged[index].sha256 == digest:
                self.torn_closed.append(self.damaged.pop(index))
                return

    def _apply_hand_note(self, event: Event) -> None:
        """A person's request id or urls act as a pending or completed row, the breaker aside."""
        key = event.fields.get("entry")
        if not isinstance(key, str) or key not in self._entries:
            self._anomaly(f"a note by hand names the unknown call {quoted(key)}")
            return
        for kind, field in (("pending", "request_id"), ("completed", "urls")):
            if field not in event.fields:
                continue
            try:
                carried = build_event(
                    kind, event.t, {"tool_use_id": key, field: event.fields[field]}
                )
            except InvalidEventError as error:
                self._anomaly(f"a note by hand for {key} has an unreadable {field}: {error}")
                continue
            self._handlers[kind](carried)
