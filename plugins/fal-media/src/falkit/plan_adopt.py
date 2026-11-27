"""Which passed calls of an earlier plan file stand for the requests of a new one, and why not."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from falkit.journal_calls import JournalCall
from falkit.ledger_derived import another_request, has_file_for
from falkit.ledger_entry import Adoption, Entry
from falkit.plan_adopt_chain import NoStand, OldChains
from falkit.plan_input import MARKER_FIELD, planned_input
from falkit.plan_status import PlanStatus, Seen, Take
from falkit.request_hash import canonical_input
from falkit.text import quoted
from falkit.validate import is_sha256, require_text

LOG = logging.getLogger(__name__)

Outcome = Literal["adopted", "refused", "skipped"]
OUTCOMES: tuple[Outcome, ...] = ("adopted", "refused", "skipped")

# The one field whose change an adoption allows: wording is not what the result was made from.
PROMPT: Final = "prompt"
_VALUE_CHARS = 24
_MISSING: Final = object()


@dataclass(frozen=True)
class OldPlan:
    """The earlier plan file read against the ledger, with the identity its adoptions record."""

    status: PlanStatus
    file_name: str
    file_sha256: str

    def __post_init__(self) -> None:
        require_text(self.file_name, "file_name")
        if not is_sha256(self.file_sha256):
            raise ValueError(
                f"file_sha256 must be 64 lowercase hex digits, got {self.file_sha256!r}"
            )


@dataclass(frozen=True)
class AdoptionRun:
    """What one run of `plan adopt` is for: the new plan, the reason, the time, the requests."""

    plan_id: str
    reason: str
    at: float
    # None adopts wherever the conditions hold; otherwise only these request ids are looked at.
    only: frozenset[str] | None = None


@dataclass(frozen=True)
class Decision:
    """What became of one request of the new plan, and the adoption where there is one."""

    step_id: str
    outcome: Outcome
    why: str = ""
    adoption: Adoption | None = None
    # The words of the prompt in the old plan and in the new one; None where either has none.
    words: tuple[int, int] | None = None
    # True where nobody has judged the old file, so the person should still look at it.
    unjudged: bool = False

    def __post_init__(self) -> None:
        if (self.outcome == "adopted") != (self.adoption is not None):
            raise ValueError("a decision holds an adoption exactly when the request is adopted")


def _skipped(step_id: str, why: str) -> Decision:
    LOG.debug("request %s is skipped: %s", step_id, why)
    return Decision(step_id, "skipped", why)


def _refused(step_id: str, why: str) -> Decision:
    LOG.info("request %s is refused: %s", step_id, why)
    return Decision(step_id, "refused", why)


def _short(value: object) -> str | None:
    """The value as text when it is plain and short enough to print; a link or a list is not."""
    if isinstance(value, bool | int | float) or (
        isinstance(value, str) and len(value) <= _VALUE_CHARS and "://" not in value
    ):
        return json.dumps(value)
    return None


def _canonical(value: object) -> str:
    return canonical_input({"value": value})


def differences(old: Mapping[str, object], new: Mapping[str, object]) -> tuple[str, ...]:
    """The fields in which two resolved inputs differ, besides wording and the take marker."""
    found: list[str] = []
    for name in sorted((old.keys() | new.keys()) - {MARKER_FIELD}):
        before, after = old.get(name, _MISSING), new.get(name, _MISSING)
        if name == PROMPT and isinstance(before, str) and isinstance(after, str):
            continue
        if before is _MISSING or after is _MISSING:
            found.append(f"{name} (only in the {'new' if before is _MISSING else 'old'} plan)")
        elif _canonical(before) != _canonical(after):
            shown_before, shown_after = _short(before), _short(after)
            both = shown_before is not None and shown_after is not None
            found.append(f"{name} ({shown_before} -> {shown_after})" if both else name)
    return tuple(found)


def prompt_words(old: Mapping[str, object], new: Mapping[str, object]) -> tuple[int, int] | None:
    before, after = old.get(PROMPT), new.get(PROMPT)
    if isinstance(before, str) and isinstance(after, str):
        return len(before.split()), len(after.split())
    return None


def _already(step_id: str, takes: Sequence[Take]) -> Decision | None:
    """Why the request needs no adoption: it has a passed result, or a job of it is out."""
    if any(take.adopted is None and take.entry.state == "verified" for take in takes):
        return _skipped(step_id, "it already has a verified take")
    held = next((take.adopted for take in takes if take.adopted), None)
    if held is not None:
        return _skipped(step_id, f"it is already adopted from {held.origin}")
    if any(take.entry.in_flight for take in takes):
        return _skipped(step_id, "a call of it is still out")
    return None


def _no_stand(step_id: str, found: NoStand) -> Decision:
    return _refused(step_id, found.why) if found.refused else _skipped(step_id, found.why)


# What a redraw was drawn from, said when the input it started from is not the one sent now.
_OTHER_PICTURES = (
    "the redraw {name} was drawn from other pictures than this plan sends, so the picture it "
    "started from has to be adopted from the same chain of fixes first"
)


class Adoptions:
    """Walks the requests of the new plan and decides each one; it is the adopter of the walk."""

    def __init__(
        self, old: OldPlan, run: AdoptionRun, calls: Mapping[str, JournalCall] | None = None
    ) -> None:
        if not isinstance(old, OldPlan):
            raise ValueError(f"old must be an OldPlan, got {quoted(old)}")
        if not isinstance(run, AdoptionRun):
            raise ValueError(f"run must be an AdoptionRun, got {quoted(run)}")
        require_text(run.plan_id, "plan_id")
        require_text(run.reason, "reason")
        self._old = old
        self._run = run
        # The journal's calls by id, where the judge's verdicts are; none means nobody was heard.
        self._chains = OldChains(old.status, {} if calls is None else calls)
        self.decisions: list[Decision] = []

    def propose(self, seen: Seen) -> Adoption | None:
        """Decides one request; the walk takes the adoption it returns as a take of the request."""
        if self._run.only is not None and seen.step.id not in self._run.only:
            return None
        decision = self._judge(seen)
        self.decisions.append(decision)
        return decision.adoption

    def _judge(self, seen: Seen) -> Decision:
        step = seen.step
        settled = _already(step.id, seen.takes)
        if settled is not None:
            return settled
        found = self._chains.counterpart(step, chained=not seen.reworked)
        if isinstance(found, NoStand):
            return _no_stand(step.id, found)
        passed = self._chains.passed(step.id, found)
        if isinstance(passed, NoStand):
            return _no_stand(step.id, passed)
        entry = passed.take.entry
        if seen.sent.unresolved:
            targets = ", ".join(seen.sent.unresolved)
            return _refused(step.id, f"its input refers to {targets}, which has no result yet")
        if seen.sent.unrecorded:
            return _refused(step.id, "a local file of its input has no recorded upload yet")
        # A fix has an input of its own; a redraw is the request again, so it is the one compared.
        basis = passed.link if passed.redraw_step is not None else None
        old_values = planned_input(
            found.step if basis is None else basis.step,
            self._old.status.outputs,
            None,
            found.media if basis is None else basis.media,
        ).values
        changed = differences(old_values, seen.sent.values)
        if changed:
            why = f"its input differs in {', '.join(changed)}"
            if basis is not None:
                why += f"; {_OTHER_PICTURES.format(name=basis.step.id)}"
            return _refused(step.id, why)
        if entry.tool_use_id in seen.claimed and not has_file_for(entry, step.id):
            return _refused(step.id, f"the old take {entry.tool_use_id} stands for another request")
        adoption = Adoption(
            tool_use_id=entry.tool_use_id,
            plan_id=self._run.plan_id,
            step_id=step.id,
            input_sha256=seen.sent.sha256,
            from_plan_id=self._old.status.plan.plan_id,
            from_file_sha256=self._old.file_sha256,
            from_file=self._old.file_name,
            reason=self._run.reason,
            at=self._run.at,
            fix_step=passed.fix_step,
            redraw_step=passed.redraw_step,
        )
        words = prompt_words(old_values, seen.sent.values)
        LOG.info(
            "request %s is adopted from the call %s%s",
            step.id,
            entry.tool_use_id,
            "" if adoption.via is None else f" of the {adoption.via}",
        )
        return Decision(
            step.id, "adopted", adoption=adoption, words=words, unjudged=not passed.stand.judged
        )


class LoneAdoption:
    """Lets one call made outside any plan stand for one request, on the user's word alone; the
    inputs are not compared, since the reason is what the adoption rests on."""

    def __init__(self, run: AdoptionRun, call: Entry) -> None:
        if not isinstance(run, AdoptionRun):
            raise ValueError(f"run must be an AdoptionRun, got {quoted(run)}")
        if run.only is None or len(run.only) != 1:
            raise ValueError("a lone call stands for exactly one request")
        if not isinstance(call, Entry):
            raise ValueError(f"call must be an Entry, got {quoted(call)}")
        require_text(run.plan_id, "plan_id")
        require_text(run.reason, "reason")
        self._run = run
        self._call = call
        self.decisions: list[Decision] = []

    def propose(self, seen: Seen) -> Adoption | None:
        """Decides the one request named; the walk passes every request through here."""
        if self._run.only is None or seen.step.id not in self._run.only:
            return None
        decision = self._judge(seen)
        self.decisions.append(decision)
        return decision.adoption

    def _judge(self, seen: Seen) -> Decision:
        step, call = seen.step, self._call
        settled = _already(step.id, seen.takes)
        if settled is not None:
            return settled
        if call.state != "verified":
            return _refused(
                step.id,
                f"the call {call.tool_use_id} is {call.state}, not verified; fetch it first with "
                f"`falkit fetch {call.tool_use_id} --out DIR`",
            )
        if call.endpoint != step.endpoint:
            asked = f"the request asks for {step.endpoint}"
            return _refused(step.id, f"the call ran on {call.endpoint}, and {asked}")
        redone = [review for review in call.reviews if review.verdict == "redo"]
        if redone:
            return _refused(step.id, f"a file of the call {call.tool_use_id} was judged redo")
        if seen.sent.unresolved:
            targets = ", ".join(seen.sent.unresolved)
            return _refused(step.id, f"its input refers to {targets}, which has no result yet")
        if seen.sent.unrecorded:
            return _refused(step.id, "a local file of its input has no recorded upload yet")
        if call.tool_use_id in seen.claimed and not has_file_for(call, step.id):
            return _refused(step.id, another_request(call.tool_use_id, step.id))
        adoption = Adoption(
            tool_use_id=call.tool_use_id,
            plan_id=self._run.plan_id,
            step_id=step.id,
            input_sha256=seen.sent.sha256,
            from_plan_id=None,
            from_file_sha256=None,
            from_file=None,
            reason=self._run.reason,
            at=self._run.at,
        )
        LOG.info("request %s is adopted from the lone call %s", step.id, call.tool_use_id)
        return Decision(step.id, "adopted", adoption=adoption, unjudged=not call.reviews)
