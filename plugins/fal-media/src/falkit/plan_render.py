"""How a plan is shown: its problems, the next request, and where every request stands."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

from falkit.budget_report import RetakeCheck
from falkit.estimate_core import usd
from falkit.estimate_render import JsonObject, estimate_document
from falkit.journal_prevention import DuePrevention, prevention_document, prevention_lines
from falkit.ledger_entry import Adoption, Entry
from falkit.ledger_money import Totals, charge_of, known_charge
from falkit.moments import status_time
from falkit.plan_checks import Review
from falkit.plan_next import Kind, NextStep, Offer, Standing
from falkit.plan_premise import untried
from falkit.plan_status import PlanStatus, StepStatus
from falkit.text import exact_json, one_line, shell_word

# The calls of other work are only context here, so a long list is cut and counted.
MAX_AD_HOC_LINES = 10

_HEADLINES = {
    "waiting": "nothing to run now; a job is out, or a result waits for falkit fetch",
    "stuck": "nothing can run until the requests below are decided",
}
# Said when no job is out and no result waits: the person has files to put up.
_UPLOAD_HEADLINE = "nothing to run now; a request waits for the upload of a file"
_REDRAW_HEADLINE = "nothing to run now; a request waits for its redraw"
_STATE_NAMES: Mapping[Kind, str] = {
    "done": "verified",
    "out": "out",
    "awaiting": "waiting for a fetch",
    "upload": "waiting for an upload",
    "redraw": "waiting for its redraw",
    "stuck": "stuck",
    "held": "held by a finding",
    "blocked": "waiting for others",
    "ready": "ready",
}


def _totals_document(totals: Totals) -> JsonObject:
    return {"held_usd": totals.held_usd, "charged_usd": totals.charged_usd}


def _standing_document(standing: Standing) -> JsonObject:
    return {"id": standing.step_id, "kind": standing.kind, "reason": standing.reason}


def check_text(path: str, review: Review) -> str:
    """The count, then each problem, then each note: what was left out of a request and why."""
    notes = f", {len(review.notes)} note(s)" if review.notes else ""
    if review.problems:
        lines = [f"{one_line(path)}: {len(review.problems)} problem(s){notes}"]
    else:
        lines = [f"{one_line(path)}: ok, {review.requests} request(s){notes}"]
    lines += [f"  {one_line(problem)}" for problem in review.problems]
    lines += [f"  note: {one_line(note)}" for note in review.notes]
    return "\n".join(lines) + "\n"


def check_document(path: str, review: Review) -> JsonObject:
    return {
        "plan": path,
        "plan_id": review.plan_id,
        "requests": review.requests,
        "ok": not review.problems,
        "problems": list(review.problems),
        "notes": list(review.notes),
    }


def problems_document(path: str, problems: Sequence[str]) -> JsonObject:
    """What `next --json` prints for a plan that `plan check` would refuse."""
    return {"plan": path, "verdict": "problems", "request": None, "problems": list(problems)}


def _offer_text(offer: Offer, retake: RetakeCheck | None) -> str:
    step, estimate = offer.step, offer.estimate
    take = "" if offer.attempt is None else f", take {offer.attempt}"
    lines = [
        f"next: {step.id} ({step.kind}{take})",
        f"endpoint: {one_line(step.endpoint)}",
        f"input_sha256: {offer.sha256}",
        f"price: expected {usd(estimate.expected_usd)}, worst case {usd(estimate.worst_case_usd)}",
    ]
    if step.est_usd is not None:
        lines.append(f"plan est_usd: {usd(step.est_usd)}")
    lines += [f"ask: {one_line(ask)}" for ask in estimate.asks]
    if offer.repeats:
        lines.append(
            "repeat: this input was sent before and the endpoint takes no marker, "
            "so the guard asks before it repeats a call that finished"
        )
    if retake is not None:
        lines.append(retake.text())
    return "\n".join([*lines, "input:", exact_json(offer.values, sort_keys=True)]) + "\n"


def _headline(result: NextStep) -> str:
    kinds = {now.kind for now in result.standings}
    if result.verdict == "waiting" and not kinds & {"out", "awaiting"}:
        return _REDRAW_HEADLINE if "redraw" in kinds and "upload" not in kinds else _UPLOAD_HEADLINE
    return _HEADLINES[result.verdict]


def _held_text(path: str, result: NextStep) -> str:
    lines = [_headline(result)]
    lines += [
        f"  {now.step_id}: {one_line(now.reason)}" for now in result.standings if now.kind != "done"
    ]
    lines += [
        f"to put the files of {one_line(now.step_id)} up: "
        f"falkit media prepare {shell_word(path)} --step {shell_word(now.step_id)}"
        for now in result.standings
        if now.kind == "upload"
    ]
    if any(now.kind == "held" for now in result.standings):
        lines.append(
            "to release a held request: decide the finding with falkit review (a blocker only by "
            "the user's word), or fix or redraw the picture"
        )
    if result.verdict == "stuck":
        again = f"falkit plan next {shell_word(path)} --step ID"
        lines.append(f"to make another take of a request: {again}")
    return "\n".join(lines) + "\n"


def next_text(path: str, result: NextStep, retake: RetakeCheck | None = None) -> str:
    """`retake` is the allowance check of another take of a request that has calls already."""
    if result.offer is not None:
        return _offer_text(result.offer, retake)
    if result.verdict == "done":
        return f"every request is verified ({len(result.standings)} request(s))\n"
    return _held_text(path, result)


def _request_document(offer: Offer) -> JsonObject:
    return {
        "id": offer.step.id,
        "kind": offer.step.kind,
        "endpoint": offer.step.endpoint,
        "take": offer.attempt,
        "repeats": offer.repeats,
        "est_usd": offer.step.est_usd,
        "input": dict(offer.values),
        "input_sha256": offer.sha256,
        "estimate": estimate_document(offer.estimate),
    }


def next_document(path: str, result: NextStep, retake: RetakeCheck | None = None) -> JsonObject:
    return {
        "plan": path,
        "verdict": result.verdict,
        "request": None if result.offer is None else _request_document(result.offer),
        "retake": None if retake is None else retake.document(),
        "standings": [_standing_document(now) for now in result.standings],
    }


def adoption_text(adoption: Adoption) -> str:
    """Where a call came from, and which fix or redraw made it where the request was reworked."""
    return f"adopted from {one_line(adoption.origin)}"


def _adoption_document(adoption: Adoption) -> JsonObject:
    return {
        "from_plan_id": adoption.from_plan_id,
        "from_file": adoption.from_file,
        "from_file_sha256": adoption.from_file_sha256,
        "fix_step": adoption.fix_step,
        "redraw_step": adoption.redraw_step,
        "reason": adoption.reason,
        "adopted_at": status_time(adoption.at),
    }


def _call_document(
    entry: Entry, match: str, take: int | None, adoption: Adoption | None = None
) -> JsonObject:
    document: JsonObject = {
        "tool_use_id": entry.tool_use_id,
        "endpoint": entry.endpoint,
        "input_sha256": entry.input_sha256,
        "state": entry.state,
        "match": match,
        "take": take,
        "marker": entry.marker,
        "request_id": entry.request_id,
        "started_at": status_time(entry.started_at),
        "usd_reserved": entry.usd_reserved,
        "usd_charged": known_charge(entry),
        "error_kind": entry.error_kind,
    }
    if adoption is not None:
        document["adopted"] = _adoption_document(adoption)
    return document


def _step_document(item: StepStatus, now: Standing) -> JsonObject:
    chosen = item.chosen
    calls = [_call_document(take.entry, "take", take.attempt, take.adopted) for take in item.takes]
    calls += [_call_document(entry, "altered", None) for entry in item.altered]
    return {
        "id": item.step.id,
        "kind": item.step.kind,
        "endpoint": item.step.endpoint,
        "state": item.state,
        "standing": _standing_document(now),
        "take": None if chosen is None else chosen.attempt,
        "next_take": item.next_attempt,
        "waiting_for": list(item.waiting_for),
        "unrecorded": list(item.unrecorded),
        "est_usd": item.step.est_usd,
        "money": _totals_document(item.money),
        "calls": calls,
    }


def status_document(
    path: str,
    status: PlanStatus,
    found: Sequence[Standing],
    due: Sequence[DuePrevention] = (),
) -> JsonObject:
    return {
        "plan": path,
        "plan_id": status.plan.plan_id,
        "project": status.plan.project,
        "requests": [
            _step_document(item, now) for item, now in zip(status.steps, found, strict=True)
        ],
        "ad_hoc": [_call_document(entry, "ad_hoc", None) for entry in status.ad_hoc],
        "money": {
            "plan": _totals_document(status.money),
            "ad_hoc": _totals_document(status.ad_hoc_money),
        },
        "in_flight": status.in_flight,
        "ledger": {"damaged_lines": status.damaged_lines, "cut_off_row": status.cut_off_row},
        "uploads": {"intact": status.uploads_intact},
        "prevention": prevention_document(due),
    }


def _money_text(totals: Totals) -> str:
    parts = []
    if totals.charged_usd:
        parts.append(f"charged {usd(totals.charged_usd)}")
    if totals.held_usd:
        parts.append(f"held {usd(totals.held_usd)}")
    return ", ".join(parts)


def _detail_text(item: StepStatus, now: Standing) -> str:
    chosen = item.chosen
    parts = []
    if chosen is not None and chosen.attempt is not None:
        parts.append(f"take {chosen.attempt}")
    if chosen is not None and chosen.adopted is not None:
        parts.append(adoption_text(chosen.adopted))
    if len(item.takes) > 1:
        parts.append(f"{len(item.takes)} calls")
    if item.altered:
        parts.append(f"{len(item.altered)} call(s) sent with another input")
    parts.append(_money_text(item.money))
    parts.append("ready" if now.kind == "ready" else one_line(now.reason))
    return "; ".join(part for part in parts if part)


def _job_text(entry: Entry) -> str:
    if entry.request_id is None:
        return "no job id recorded yet"
    return f"job {one_line(entry.request_id)}; cancel_job stops it"


def _out_lines(item: StepStatus) -> list[str]:
    return [
        f"      out: {one_line(entry.endpoint)}, {_job_text(entry)}"
        for entry in item.entries
        if entry.in_flight
    ]


def _summary_text(found: Sequence[Standing]) -> str:
    counts = Counter(now.kind for now in found)
    return ", ".join(
        f"{counts[kind]} {name}" for kind, name in _STATE_NAMES.items() if counts[kind]
    )


def _ad_hoc_lines(status: PlanStatus) -> list[str]:
    if not status.ad_hoc:
        return []
    lines = [f"other calls, not in this plan: {len(status.ad_hoc)}, newest first"]
    for entry in status.ad_hoc[:MAX_AD_HOC_LINES]:
        lines.append(
            f"  {status_time(entry.started_at)}  {entry.state}  {usd(charge_of(entry))}  "
            f"{one_line(entry.endpoint)}  {one_line(entry.tool_use_id)}"
        )
    if len(status.ad_hoc) > MAX_AD_HOC_LINES:
        lines.append(f"  and {len(status.ad_hoc) - MAX_AD_HOC_LINES} more; --json lists all")
    return lines


def status_text(
    status: PlanStatus, found: Sequence[Standing], due: Sequence[DuePrevention] = ()
) -> str:
    """The requests, the other calls, the money, and the prevention sentences due for the plan's
    models, which only advise."""
    plan = status.plan
    lines = [
        f"plan {one_line(plan.plan_id)} ({one_line(plan.project)}): {len(plan.steps)} request(s)",
        _summary_text(found),
        "",
    ]
    width = max(len(item.step.id) for item in status.steps)
    for item, now in zip(status.steps, found, strict=True):
        row = f"  {item.step.id:<{width}}  {item.step.kind:<6}  {item.state:<9}  "
        lines.append((row + _detail_text(item, now)).rstrip())
        lines += _out_lines(item)
    lines += ["", *_ad_hoc_lines(status)]
    lines.append(
        f"money: this plan {_money_text(status.money) or 'nothing'}; "
        f"other calls {_money_text(status.ad_hoc_money) or 'nothing'}"
    )
    advice = prevention_lines(due)
    if advice:
        lines += ["", *advice]
    return "\n".join(lines) + "\n"


def problems_notice(path: str, problems: int) -> str:
    """A warning for stderr when a status is shown for a plan that `plan check` would refuse."""
    if not problems:
        return ""
    return (
        f"falkit: warning: the plan has {problems} problem(s); "
        f"falkit plan check {shell_word(path)} lists them\n"
    )


def ledger_notice(status: PlanStatus) -> str:
    """A warning for stderr when the ledger has lines that could not be read; else empty."""
    notes = []
    if status.damaged_lines:
        notes.append(f"{status.damaged_lines} damaged line(s)")
    if status.cut_off_row:
        notes.append("a cut-off last row")
    if not notes:
        return ""
    return (
        f"falkit: warning: the ledger has {' and '.join(notes)}; falkit may not know every call\n"
    )


def uploads_notice(status: PlanStatus) -> str:
    """A warning for stderr when the upload records have a line that could not be read."""
    if status.uploads_intact:
        return ""
    return (
        "falkit: warning: the upload records have a line that could not be read; "
        "a file on it looks not uploaded, and uploading it again gives its request a new input\n"
    )


def premise_notice(status: PlanStatus) -> str:
    """A warning for stderr per premise class that no verified take has tried yet; else empty."""
    return "".join(
        f"falkit: warning: premise class {each.premise} has no verified take yet "
        f"({', '.join(each.requests)}); generators fail it in known ways, so probe one of them "
        "before the rest\n"
        for each in untried(status)
    )
