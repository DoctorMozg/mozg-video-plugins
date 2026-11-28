"""The generation-ledger document: the ledger folded to one entry per submission, tied to a plan."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

from falkit.estimate_core import PRECISION
from falkit.estimate_relip import voice_input
from falkit.estimate_render import JsonObject
from falkit.fetch_policy import display_url
from falkit.fetch_probe import Probe
from falkit.file_review import Review
from falkit.hook_errors import redacted
from falkit.ledger_entry import Entry
from falkit.ledger_export_cover import tie_cover
from falkit.ledger_money import SeriesTie, known_charge
from falkit.ledger_state import LedgerState
from falkit.moments import ledger_time
from falkit.plan_model import Links, Plan, Step
from falkit.plan_status import PlanStatus
from falkit.request_hash import canonical_input
from falkit.validate import is_number, is_sha256, is_whole

LOG = logging.getLogger(__name__)
# The states of a call whose files arrived, and the dispositions that leave a blocker holding.
DELIVERED_STATES = ("fetched", "verified")
HOLDING_DISPOSITIONS = ("open", "will_fix")

# Finds the verdict on a file by the hash of its bytes; `Entry.review_of` is one.
ReviewOf = Callable[[str], Review | None]
# The QC records of a file by its path and the hash of its bytes.
QcOf = Callable[[str, str], list[JsonObject]]
# What lies beside a take, by its path, the hash of its bytes and its QC records.
FactsOf = Callable[[str, str, list[JsonObject]], JsonObject]


class QcSource(Protocol):
    """Gives the `qc` of each file and names the judge records it could not use."""

    @property
    def left_out(self) -> tuple[str, ...]: ...

    def records(self, path: str, sha256: str, cwd: str | None = None) -> list[JsonObject]: ...


class FactsSource(Protocol):
    """Gives the impact onsets, end states and usable stretches of each file that has them."""

    def facts(
        self,
        path: str,
        sha256: str,
        cwd: str | None,
        qc: Sequence[JsonObject],
        voice_pinned: bool,
    ) -> JsonObject: ...


CONTRACT_VERSION = "0.14.0"
# A job nobody has answered for yet is not charged; its worst case stays in `usd_reserved`.
_NOT_BILLED_YET = frozenset({"reserved", "pending"})
ORPHAN_ERROR_KIND = "no_reply_recorded"
# The $0.00 of a hold freed at session end is a guess, and a reader of the export must see that.
SESSION_END_ERROR_KIND = "released_at_session_end"


@dataclass(frozen=True)
class Placement:
    """Where a plan puts a call: the plan, the request the call is a try at, and which try."""

    plan_id: str
    step: Step
    attempt: int | None
    # The series whose episode the plan makes; None for a plan that stands alone.
    series_id: str | None = None


@dataclass(frozen=True)
class Export:
    """The document, and what the person may want to know about how it was made."""

    document: JsonObject
    matched: int
    # The calls named with --call that tie to no request.
    ad_hoc: int
    files_left_out: int
    # The plans the calls were tied to, in the order they were given; the first names the document.
    plan_ids: tuple[str, ...]
    # The judge records that no file's `qc` could take, each named with why.
    qc_left_out: tuple[str, ...] = ()
    # The calls of the ledger that tie to no request of the plans and were not named.
    calls_left_out: int = 0

    @property
    def entries(self) -> int:
        return self.matched + self.ad_hoc


def placements(statuses: Sequence[PlanStatus]) -> dict[str, Placement]:
    """The calls that `plan status` takes for a request of any plan, by call; the plan named first
    keeps a call that two plans take, and no other call has a place.
    """
    placed: dict[str, Placement] = {}
    for status in statuses:
        plan = status.plan
        for item in status.steps:
            for take in item.takes:
                placed.setdefault(
                    take.entry.tool_use_id,
                    Placement(plan.plan_id, item.step, take.attempt, series_of(plan)),
                )
    return placed


def shared_placements(statuses: Sequence[PlanStatus]) -> dict[str, list[Placement]]:
    """Every request a call stands for, by call, in the order the plans and requests give them: a
    call cut into files for several requests has one place for each."""
    placed: dict[str, list[Placement]] = {}
    for status in statuses:
        plan = status.plan
        for item in status.steps:
            for take in item.takes:
                found = placed.setdefault(take.entry.tool_use_id, [])
                # The plan named first keeps a call that two plans take, as `placements` has it.
                if found and found[0].plan_id != plan.plan_id:
                    continue
                if all(each.step.id != item.step.id for each in found):
                    found.append(Placement(plan.plan_id, item.step, take.attempt, series_of(plan)))
    return placed


def _file_step(file: Mapping[str, object]) -> object:
    """The request a derived file names, if any."""
    source = file.get("derived_from")
    return source.get("step_id") if isinstance(source, Mapping) else None


def files_for(files: Sequence[JsonObject], step_id: str | None) -> list[JsonObject]:
    """The files an entry of the request holds: a derived file that names another request belongs
    to that request's entry."""
    return [each for each in files if _file_step(each) in (None, step_id)]


def altered_calls(statuses: Sequence[PlanStatus]) -> frozenset[str]:
    """The calls that carry a request's marker but were made with another input: they are the
    plan's, though no request takes them, and the export keeps them ad hoc.
    """
    return frozenset(
        entry.tool_use_id for status in statuses for item in status.steps for entry in item.altered
    )


def series_of(plan: Plan) -> str | None:
    """The series whose episode the plan makes; None for a plan that stands alone."""
    return None if plan.series is None else plan.series.series_id


def series_tie(series_id: str, statuses: Sequence[PlanStatus]) -> SeriesTie:
    """Ties each call to the series of the plan that takes it, as the export ties it to the plan."""
    ours = (status.plan.plan_id for status in statuses if series_of(status.plan) == series_id)
    placed = placements(statuses)
    return SeriesTie(
        series_id,
        tuple(dict.fromkeys(ours)),
        {call: placement.series_id for call, placement in placed.items()},
    )


def charged_usd(entry: Entry) -> float:
    """What the ledger counts as spent: a firm figure, else the worst case of a job that ran."""
    firm = known_charge(entry)
    if firm is not None:
        return firm
    return 0.0 if entry.state in _NOT_BILLED_YET else entry.usd_reserved


def _money(amount: float) -> float:
    return round(amount, PRECISION)


def _shown_url(url: str | None) -> str | None:
    """The queue and file addresses without a query, so no signature leaves the ledger."""
    return None if url is None else display_url(url)


def _links(links: Links) -> JsonObject | None:
    found = {name: value for name, value in asdict(links).items() if value}
    return found or None


def _error(entry: Entry) -> JsonObject | None:
    """Why the call has no result: its failure, the silence of an orphan, or a guessed release."""
    flagged = None
    if entry.state in ("failed", "refused") and entry.error_kind is not None:
        kind, message, flagged = entry.error_kind, entry.error_message, entry.error_flagged
    elif entry.state == "orphaned":
        kind, message = ORPHAN_ERROR_KIND, entry.reason
    elif entry.released_unchecked:
        kind, message = SESSION_END_ERROR_KIND, entry.reason
    else:
        return None
    body: JsonObject = {"kind": kind}
    if message:
        body["message_redacted"] = redacted(message)
    if flagged is not None:
        body.update(flagged.as_record())
    return body


def _is_size(value: object) -> bool:
    return is_whole(value) and value >= 0


def _probe(record: object, path: str) -> JsonObject | None:
    try:
        return Probe.from_record(record).as_record()
    except ValueError as error:
        LOG.warning("the probe of %s is dropped from the export: %s", path, error)
        return None


def _file(
    record: Mapping[str, object], review_of: ReviewOf, qc_of: QcOf, facts_of: FactsOf
) -> JsonObject | None:
    """A fetched file as the contract holds it; None where its path, size or hash is not usable."""
    path, size, digest = record.get("path"), record.get("bytes"), record.get("sha256")
    if not isinstance(path, str) or not path or not _is_size(size):
        return None
    if not is_sha256(digest):
        return None
    name, url = record.get("name"), record.get("url")
    found: JsonObject = {"path": path, "bytes": size, "sha256": digest}
    if isinstance(name, str) and name:
        found["name"] = name
    if isinstance(url, str) and url:
        found["url"] = display_url(url)
    if "probe" in record:
        probe = _probe(record["probe"], path)
        if probe is not None:
            found["probe"] = probe
    review = review_of(digest)
    if review is not None:
        found["review"] = review.as_record()
    qc = qc_of(path, digest)
    if qc:
        found["qc"] = qc
    found.update(facts_of(path, digest, qc))
    return found


def _files(
    entry: Entry, qc: QcSource | None, facts: FactsSource | None, voice_pinned: bool
) -> list[JsonObject]:
    def qc_of(path: str, digest: str) -> list[JsonObject]:
        return [] if qc is None else qc.records(path, digest, entry.cwd)

    def facts_of(path: str, digest: str, found: list[JsonObject]) -> JsonObject:
        return {} if facts is None else facts.facts(path, digest, entry.cwd, found, voice_pinned)

    made = (_file(record, entry.review_of, qc_of, facts_of) for record in entry.files)
    # A crop or trim made here goes after the files fal made, so the source stays first.
    return [file for file in made if file is not None] + [dict(each) for each in entry.derived]


def entry_document(
    entry: Entry, placement: Placement | None, files: Sequence[JsonObject]
) -> JsonObject:
    """One submission in the contract's words; a call with no place in the plan stays ad hoc."""
    step = None if placement is None else placement.step
    ended = None if entry.ended_at is None else ledger_time(entry.ended_at)
    wanted: tuple[tuple[str, object], ...] = (
        ("tool_use_id", entry.tool_use_id),
        ("step_id", None if step is None else step.id),
        ("plan_id", None if placement is None else placement.plan_id),
        ("series_id", None if placement is None else placement.series_id),
        ("endpoint", entry.endpoint),
        ("input_sha256", entry.input_sha256),
        ("marker", entry.marker),
        ("attempt", None if placement is None else placement.attempt),
        ("request_id", entry.request_id),
        ("status_url", _shown_url(entry.status_url)),
        ("response_url", _shown_url(entry.response_url)),
        ("cancel_url", _shown_url(entry.cancel_url)),
        ("state", entry.state),
        ("usd_reserved", _money(entry.usd_reserved)),
        ("usd_charged", _money(charged_usd(entry))),
        ("started_at", ledger_time(entry.started_at)),
        ("ended_at", ended),
        ("files", list(files) or None),
        ("error", _error(entry)),
        ("links", None if step is None else _links(step.links)),
        ("cwd", entry.cwd),
    )
    return {name: value for name, value in wanted if value is not None}


def _shot_of(entry: Mapping[str, object]) -> str | None:
    links = entry.get("links")
    shot = links.get("shot_id") if isinstance(links, Mapping) else None
    return shot if isinstance(shot, str) else None


def _verdict(file: Mapping[str, object]) -> object:
    review = file.get("review")
    return review.get("verdict") if isinstance(review, Mapping) else None


def _held(file: Mapping[str, object]) -> bool:
    """A take its review sends back, or one a blocker holds that nobody accepted, is not cut in."""
    qc = file.get("qc")
    records = [each for each in qc if isinstance(each, Mapping)] if isinstance(qc, list) else []
    return _verdict(file) == "redo" or any(
        each.get("severity") == "blocker" and each.get("disposition") in HOLDING_DISPOSITIONS
        for each in records
    )


def _plays(file: Mapping[str, object]) -> bool:
    """A take as the probe recorded it: moving pictures with a length; a still has neither."""
    probe = file.get("probe")
    return (
        isinstance(probe, Mapping)
        and is_number(probe.get("duration_s"))
        and isinstance(probe.get("video_codec"), str)
    )


def mark_kept(
    entries: Sequence[JsonObject], picked: frozenset[tuple[str, str, str, str]] = frozenset()
) -> int:
    """Marks the take each shot's cut is to use: the one a pick the user applied names, by plan,
    request, call and file hash; else, as dvr's bind weighs takes, the newest whose review passed,
    else the newest that plays and nothing holds back. Returns how many shots have one."""
    found: dict[str, list[tuple[tuple[object, ...], dict[str, object]]]] = {}
    for entry in entries:
        shot, files = _shot_of(entry), entry.get("files")
        if (
            shot is None
            or entry.get("state") not in DELIVERED_STATES
            or not isinstance(files, list)
        ):
            continue
        call = tuple(entry.get(name) for name in ("plan_id", "step_id", "tool_use_id"))
        takes = found.setdefault(shot, [])
        takes += [(call, f) for f in files if isinstance(f, dict) and _plays(f) and not _held(f)]
    for shot, takes in found.items():
        picks = [file for call, file in takes if (*call, file.get("sha256")) in picked]
        passed = [file for _, file in takes if _verdict(file) == "pass"]
        if takes:
            kept = (picks or passed or [file for _, file in takes])[-1]
            kept["kept"] = True
            LOG.debug("shot %s keeps %s", shot, kept.get("name"))
    return sum(1 for takes in found.values() if takes)


def keep_covers(entries: Sequence[JsonObject]) -> int:
    """Marks the cover of each cover request that its cut is to use: the newest file whose review
    passed, else the newest nothing holds back. Returns how many covers have one."""
    found: dict[tuple[object, object], list[dict[str, object]]] = {}
    for entry in entries:
        files = entry.get("files")
        if entry.get("state") not in DELIVERED_STATES or not isinstance(files, list):
            continue
        # A call with no request has no step to share, so each is a cover of its own.
        step_id = entry.get("step_id")
        key = (entry.get("plan_id"), step_id if step_id is not None else entry.get("tool_use_id"))
        found.setdefault(key, []).extend(
            file for file in files if isinstance(file, dict) and "cover" in file and not _held(file)
        )
    kept = 0
    for files in found.values():
        passed = [file for file in files if _verdict(file) == "pass"]
        if files:
            (passed or files)[-1]["kept"] = True
            kept += 1
    return kept


def ledger_id(plan_id: str, entries: Sequence[JsonObject]) -> str:
    """Names the ledger by what it holds: the same calls give the same id, a new row a new one."""
    digest = hashlib.sha256(canonical_input({"entries": list(entries)}).encode("ascii"))
    return f"{plan_id}-ledger-{digest.hexdigest()[:12]}"


def export_document(
    statuses: Sequence[PlanStatus],
    state: LedgerState,
    created_at: float,
    qc: QcSource | None = None,
    facts: FactsSource | None = None,
    named: frozenset[str] = frozenset(),
) -> Export:
    """The calls of the plans' requests (those made with another input than planned too) and
    those `named`, in the order they began; other calls of the ledger are counted and left out.
    Each file carries the `qc` that `qc` gives and what `facts` finds beside it, and the take
    each shot's cut is to use is marked kept.
    """
    if not statuses:
        raise ValueError("statuses must hold at least one plan")
    plan_ids = tuple(status.plan.plan_id for status in statuses)
    placed = placements(statuses)
    shared = shared_placements(statuses)
    wanted = placed.keys() | altered_calls(statuses) | named
    entries: list[JsonObject] = []
    left_out = 0
    skipped = 0
    for entry in state.entries.values():
        if entry.tool_use_id not in wanted:
            skipped += 1
            continue
        places: list[Placement | None] = list(shared.get(entry.tool_use_id, [None]))
        pinned = any(each is not None and voice_input(each.step) is not None for each in places)
        files = _files(entry, qc, facts, pinned)
        steps = {each.step.id for each in places if each is not None}
        # A derived file that names a request the call does not stand for is in no entry.
        stray = [each for each in files if _file_step(each) not in (None, *steps)] if steps else []
        for each in stray:
            LOG.warning(
                "%s: %s is for request %s, which the call does not stand for; left out",
                entry.tool_use_id,
                each.get("path"),
                _file_step(each),
            )
        left_out += len(entry.files) + len(entry.derived) - len(files) + len(stray)
        for placement in places:
            mine = files if placement is None else files_for(files, placement.step.id)
            # Each entry owns its files, so a mark on one never shows on the entry beside it.
            mine = [dict(each) for each in mine] if len(places) > 1 else mine
            for file in mine:
                tie_cover(file, None if placement is None else placement.step)
            entries.append(entry_document(entry, placement, mine))
    applied = frozenset(
        (pick.plan_id, pick.step_id, pick.take, pick.sha256)
        for status in statuses
        for pick in status.picks.values()
        if pick.applied and pick.take is not None and pick.sha256 is not None
    )
    kept = mark_kept(entries, applied) + keep_covers(entries)
    document: JsonObject = {
        "contract_version": CONTRACT_VERSION,
        "ledger_id": ledger_id(plan_ids[0], entries),
        "plan_id": plan_ids[0],
        "created_at": ledger_time(created_at),
        "entries": entries,
    }
    LOG.info(
        "exported %d call(s) for plan(s) %s, %d tied to a request, %d call(s) left out, "
        "%d file record(s) left out, %d shot(s) with a kept take",
        len(entries),
        ", ".join(plan_ids),
        len(placed),
        skipped,
        left_out,
        kept,
    )
    tied = sum(len(each) for each in shared.values())
    return Export(
        document,
        tied,
        len(entries) - tied,
        left_out,
        plan_ids,
        () if qc is None else qc.left_out,
        skipped,
    )
