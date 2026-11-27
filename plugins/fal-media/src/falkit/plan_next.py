"""Which request of a plan to run next, and the exact input to run it with."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from falkit.errors import FalError
from falkit.estimate import Estimate, Estimator
from falkit.journal_calls import JournalCall
from falkit.ledger_entry import Entry
from falkit.plan_hold import NO_HOLDS, Hold
from falkit.plan_input import planned_input, references_in
from falkit.plan_model import Premise, Step
from falkit.plan_premise import untried
from falkit.plan_status import PlanStatus, StepStatus, candidate_calls, takes_wanted
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

Kind = Literal["done", "ready", "blocked", "held", "out", "awaiting", "upload", "redraw", "stuck"]
Verdict = Literal["offer", "done", "waiting", "stuck"]

# The job made its files, but they are not downloaded and measured yet.
_UNFINISHED_RESULTS = ("completed", "fetched")
# A path of a form can be a few thousand characters, and a reason is one line of a listing.
_FORM_CHARS = 80
NO_REFUSALS: Final[Mapping[str, frozenset[str]]] = MappingProxyType({})
NO_REDRAWS: Final[Mapping[str, str]] = MappingProxyType({})


class NextStepError(FalError):
    """A request cannot be offered now; the message says why."""


@dataclass(frozen=True)
class Standing:
    """Where a request is on its way to a verified file, in one word and one reason."""

    step_id: str
    kind: Kind
    reason: str = ""


@dataclass(frozen=True)
class Offer:
    """The call to make: the request, its exact input, and the hash the ledger matches it by."""

    step: Step
    attempt: int | None
    values: Mapping[str, object]
    sha256: str
    estimate: Estimate
    repeats: bool


@dataclass(frozen=True)
class NextStep:
    """What to do now: run the offered request, or wait, or see that nothing more is to do."""

    verdict: Verdict
    standings: tuple[Standing, ...]
    offer: Offer | None = None


def missing_links(step: Step, outputs: Mapping[str, str]) -> tuple[str, ...]:
    """The requests that the input refers to and whose output has no known link."""
    targets = (ref.target for ref in references_in(step.input) if ref.key not in outputs)
    return tuple(dict.fromkeys(targets))


def _out_reason(item: StepStatus) -> str:
    out = next(entry for entry in item.entries if entry.in_flight)
    job = "a call" if out.request_id is None else f"job {out.request_id}"
    return f"{job} is still out"


def _dead_reason(entry: Entry) -> str:
    reason = entry.state if entry.error_kind is None else f"{entry.state} ({entry.error_kind})"
    flagged = entry.flagged_sentence
    return reason if flagged is None else f"{reason}: {flagged}"


def refused_calls(status: PlanStatus, calls: Iterable[JournalCall]) -> Mapping[str, frozenset[str]]:
    """The refused calls of each request: the ledger's, and the journal's by step id, which also
    ties a reworded call the ledger cannot match to its request."""
    elsewhere = {entry.tool_use_id for entry in status.ad_hoc if entry.state == "refused"}
    found = {item.step.id: _refused_in(item) for item in status.steps}
    for call in calls:
        ids = found.get(call.step_id or "") if call.plan_id == status.plan.plan_id else None
        if ids is not None and (call.result == "filtered" or call.call in elsewhere):
            ids.add(call.call)
    return MappingProxyType({step: frozenset(ids) for step, ids in found.items() if ids})


def _refused_in(item: StepStatus) -> set[str]:
    return {entry.tool_use_id for entry in item.entries if entry.state == "refused"}


def _refusal_hold(item: StepStatus, refused: frozenset[str]) -> str | None:
    """Why no take follows: the input as it stands was refused; it is never sent again unchanged."""
    if not any(take.entry.state == "refused" for take in item.takes):
        return None
    count = len(refused | _refused_in(item))
    return (
        f"refused {count} time{'s' * (count != 1)}, the input as it stands among them; no take is "
        "offered until its content or references change"
    )


def _wrong_input(problems: tuple[str, ...]) -> str:
    return f"its input has {len(problems)} problem(s), the first: {problems[0]}"


def _upload_reason(forms: tuple[str, ...]) -> str:
    return f"waits for an upload of {', '.join(clipped(form, _FORM_CHARS) for form in forms)}"


def _unbuildable(
    item: StepStatus,
    outputs: Mapping[str, str],
    problems: tuple[str, ...] = (),
    held: Hold | None = None,
) -> tuple[Kind, str] | None:
    """Why the input of a request cannot be made yet: wrong, waiting, held, or a link lost."""
    # A wrong input is told first: waiting for others does not mend it.
    if problems:
        return "stuck", _wrong_input(problems)
    if item.waiting_for:
        return "blocked", f"waits for {', '.join(item.waiting_for)}"
    # A picture it takes has a finding that only a decision on it releases.
    if held is not None:
        return "held", held.reason
    missing = missing_links(item.step, outputs)
    if missing:
        return "stuck", f"the output of {', '.join(missing)} has no recorded link"
    # A local file is uploaded last: what it waits on is settled, and only the person can move it.
    if item.unrecorded:
        return "upload", _upload_reason(item.unrecorded)
    return None


def _candidates_left(item: StepStatus, candidates: int, decided: bool) -> Standing | None:
    """A verified key request's next candidate, or a candidate's result to fetch; None when
    every planned take is made and in, or when the user passed the take it stands on: a candidate
    is made to choose between, and their pass has chosen."""
    wanted = takes_wanted(item, candidates)
    made = candidate_calls(item, candidates)
    # A call sent with another input than the plan's now is counted, but not waited for.
    takes = {take.entry.tool_use_id for take in item.takes}
    unfinished = [
        entry for entry in made if entry.tool_use_id in takes and entry.state in _UNFINISHED_RESULTS
    ]
    if unfinished:
        return Standing(
            item.step.id,
            "awaiting",
            f"candidate {unfinished[0].tool_use_id} is not verified yet; run falkit fetch",
        )
    if len(made) < wanted and not decided:
        return Standing(item.step.id, "ready", f"candidate {len(made) + 1} of {wanted}")
    return None


def standing_of(
    item: StepStatus,
    outputs: Mapping[str, str],
    problems: tuple[str, ...] = (),
    held: Hold | None = None,
    refused: frozenset[str] = frozenset(),
    candidates: int = 1,
    decided: bool = False,
    redraw: str | None = None,
) -> Standing:
    step_id = item.step.id
    if item.in_flight:
        return Standing(step_id, "out", _out_reason(item))
    chosen = item.chosen
    if chosen is None:
        problem = _unbuildable(item, outputs, problems, held)
        return Standing(step_id, "ready") if problem is None else Standing(step_id, *problem)
    if chosen.entry.state == "verified":
        if redraw is not None:
            return Standing(step_id, "redraw", redraw)
        return _candidates_left(item, candidates, decided) or Standing(step_id, "done")
    if chosen.entry.state in _UNFINISHED_RESULTS:
        return Standing(step_id, "awaiting", "its result is not verified yet; run falkit fetch")
    reason = _dead_reason(chosen.entry)
    stop = _refusal_hold(item, refused)
    return Standing(step_id, "stuck", reason if stop is None else f"{reason}; {stop}")


@dataclass(frozen=True)
class _Probed:
    """The standings of a plan, and the ready requests that go first as probes of their class."""

    standings: tuple[Standing, ...]
    probes: frozenset[str]


def _probed(
    status: PlanStatus,
    holds: Mapping[str, Hold],
    refused: Mapping[str, frozenset[str]],
    decided: frozenset[str] = frozenset(),
    redraws: Mapping[str, str] = NO_REDRAWS,
) -> _Probed:
    """One probe per premise class that no verified take has tried; the other ready requests of
    the class wait for its verified take, since generators fail such a class in known ways."""
    found = tuple(
        standing_of(
            item,
            status.outputs,
            status.input_problems.get(item.step.id, ()),
            holds.get(item.step.id),
            refused.get(item.step.id, frozenset()),
            status.candidates,
            item.step.id in decided,
            redraws.get(item.step.id),
        )
        for item in status.steps
    )
    classes = {each.premise: each.requests for each in untried(status)}
    if not classes:
        return _Probed(found, frozenset())
    items = {item.step.id: item for item in status.steps}
    # A request with a call already is the probe of its class, even while it is stuck.
    probe: dict[Premise, str] = {}
    for premise, ids in classes.items():
        started = next((step for step in ids if _called(items[step])), None)
        if started is not None:
            probe[premise] = started
    ready = [item for item, now in zip(status.steps, found, strict=True) if now.kind == "ready"]
    probes: set[str] = set()
    for item in sorted(ready, key=_precedence):
        mine = [premise for premise in item.step.premise if premise in classes]
        if mine and not any(premise in probe for premise in mine):
            probe.update(dict.fromkeys(mine, item.step.id))
            probes.add(item.step.id)
    return _Probed(
        tuple(_after_probe(now, items[now.step_id].step, probe) for now in found),
        frozenset(probes),
    )


def _called(item: StepStatus) -> bool:
    return item.in_flight or item.chosen is not None


def _after_probe(now: Standing, step: Step, probe: Mapping[Premise, str]) -> Standing:
    if now.kind != "ready":
        return now
    for premise in step.premise:
        first = probe.get(premise, step.id)
        if first != step.id:
            return Standing(
                step.id, "blocked", f"waits for {first}, the probe of premise class {premise}"
            )
    return now


def standings(
    status: PlanStatus,
    holds: Mapping[str, Hold] = NO_HOLDS,
    refused: Mapping[str, frozenset[str]] = NO_REFUSALS,
    decided: frozenset[str] = frozenset(),
    redraws: Mapping[str, str] = NO_REDRAWS,
) -> tuple[Standing, ...]:
    return _probed(status, holds, refused, decided, redraws).standings


def user_passed(status: PlanStatus, calls: Iterable[JournalCall]) -> frozenset[str]:
    """The requests whose standing take the user passed, by step id; only the journal knows who."""
    by_call = {call.call: call for call in calls}
    found: set[str] = set()
    for item in status.steps:
        chosen = item.chosen
        journal = None if chosen is None else by_call.get(chosen.entry.tool_use_id)
        if journal is not None and journal.standing("user") == "pass":
            found.add(item.step.id)
    return frozenset(found)


def _offer(status: PlanStatus, item: StepStatus, estimator: Estimator) -> Offer:
    step = item.step
    planned = planned_input(step, status.outputs, item.next_marker, item.media)
    estimate = estimator.estimate(step.endpoint, planned.values)
    # A request without a marker repeats its earlier input, which the guard only asks about;
    # an adopted call was sent with other words, so the guard has nothing to ask there.
    repeats = item.next_attempt is None and any(take.adopted is None for take in item.takes)
    return Offer(step, item.next_attempt, planned.values, planned.sha256, estimate, repeats)


def _precedence(item: StepStatus, probes: frozenset[str] = frozenset()) -> tuple[bool, bool, int]:
    """Lower first: a probe before any priority, and no priority after every request with one."""
    return item.step.id not in probes, item.step.priority is None, item.step.priority or 0


def choose(
    status: PlanStatus,
    estimator: Estimator,
    holds: Mapping[str, Hold] = NO_HOLDS,
    refused: Mapping[str, frozenset[str]] = NO_REFUSALS,
    decided: frozenset[str] = frozenset(),
    redraws: Mapping[str, str] = NO_REDRAWS,
) -> NextStep:
    """The first ready request, a probe of a premise class before the rest, else why nothing is
    ready; a held one is not ready, and a request the user passed gets no more candidates."""
    probed = _probed(status, holds, refused, decided, redraws)
    found = probed.standings
    if status.input_problems:
        LOG.warning(
            "plan %s: requests with a wrong input are not offered: %s",
            status.plan.plan_id,
            ", ".join(status.input_problems),
        )
    ready = [item for item, now in zip(status.steps, found, strict=True) if now.kind == "ready"]
    if ready:
        # `min` keeps the first of equals, so the order of the file breaks a tie.
        first = min(ready, key=lambda item: _precedence(item, probed.probes))
        probe = " (a probe of its premise class)" if first.step.id in probed.probes else ""
        LOG.info("plan %s: the next request is %s%s", status.plan.plan_id, first.step.id, probe)
        return NextStep("offer", found, _offer(status, first, estimator))
    kinds = {now.kind for now in found}
    if kinds == {"done"}:
        verdict: Verdict = "done"
    elif kinds & {"out", "awaiting", "upload", "redraw"}:
        verdict = "waiting"
    else:
        verdict = "stuck"
    LOG.info("plan %s: nothing to run now (%s)", status.plan.plan_id, verdict)
    return NextStep(verdict, found)


def retake(
    status: PlanStatus,
    step_id: str,
    estimator: Estimator,
    holds: Mapping[str, Hold] = NO_HOLDS,
    refused: Mapping[str, frozenset[str]] = NO_REFUSALS,
) -> Offer:
    """Another take of a request, on purpose; refused while a job of it is out or it is held."""
    item = status.status_of(step_id)
    if item is None:
        raise ValueError(f"the plan has no request {quoted(step_id)}")
    if item.in_flight:
        raise NextStepError(
            f"{step_id}: {_out_reason(item)}; wait for it, and do not submit the request again"
        )
    problem = _unbuildable(
        item, status.outputs, status.input_problems.get(step_id, ()), holds.get(step_id)
    )
    if problem is not None:
        raise NextStepError(f"{step_id}: {problem[1]}")
    stop = _refusal_hold(item, refused.get(step_id, frozenset()))
    if stop is not None:
        LOG.warning("plan %s: %s is held after its refusals", status.plan.plan_id, step_id)
        raise NextStepError(f"{step_id}: {stop}")
    LOG.info("plan %s: another take of %s was asked for", status.plan.plan_id, step_id)
    return _offer(status, item, estimator)


def retakes_since(status: PlanStatus, calls: Iterable[JournalCall], since: float) -> frozenset[str]:
    """Each call after the planned takes of its request, made from `since` on, by plan and step
    id: after the first, or after a key request's candidates, which are no retakes."""
    requests: dict[tuple[str, str], dict[str, float]] = {}
    for call in calls:
        if call.plan_id is not None and call.step_id is not None:
            requests.setdefault((call.plan_id, call.step_id), {})[call.call] = call.started
    # The ledger knows this plan's calls even where the journal row could not be written.
    for item in status.steps:
        started = requests.setdefault((status.plan.plan_id, item.step.id), {})
        started.update((entry.tool_use_id, entry.started_at) for entry in item.entries)
    planned = {
        (status.plan.plan_id, item.step.id): takes_wanted(item, status.candidates)
        for item in status.steps
    }
    found: set[str] = set()
    for request, started in requests.items():
        later = sorted(started, key=lambda call: (started[call], call))[planned.get(request, 1) :]
        found.update(call for call in later if started[call] >= since)
    return frozenset(found)
