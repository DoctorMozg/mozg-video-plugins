"""Carrying the fix chain of an old export into a new one, so paid and judged work still matches."""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from falkit.journal_calls import JournalCall
from falkit.judge_chain import chain_members, chain_root, holders_of
from falkit.judge_fix import FIX_CONTRACT
from falkit.judge_plan_file import bump_contract
from falkit.judge_repoint import json_object, position_of, repoint, requests_of
from falkit.plan_adopt_chain import stand_of
from falkit.plan_loader import parse_plan
from falkit.plan_model import Plan, Step
from falkit.plan_order import order_problems
from falkit.plan_status import PlanStatus, output_url
from falkit.request_hash import canonical_input

LOG = logging.getLogger(__name__)

Json = dict[str, object]
_MISSING = object()


@dataclass(frozen=True)
class Carried:
    """A fix chain written into the new plan, and the requests that now take its last picture."""

    root: str
    fixes: tuple[str, ...]
    repointed: tuple[str, ...]


@dataclass(frozen=True)
class NotCarried:
    """A fix chain of the old plan that stays behind, and why."""

    root: str
    fixes: tuple[str, ...]
    why: str


@dataclass(frozen=True)
class CarryResult:
    """The new plan with the chains that could be carried, and what became of the others."""

    document: Json
    plan: Plan
    carried: tuple[Carried, ...] = ()
    left: tuple[NotCarried, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.carried)


StatusOf = Callable[[Plan], PlanStatus]


def _same(old: Step, new: Step, name: str) -> bool:
    before, after = old.input.get(name, _MISSING), new.input.get(name, _MISSING)
    if before is _MISSING or after is _MISSING:
        return before is after
    return canonical_input({"v": before}) == canonical_input({"v": after})


def _changed_fields(old: Step, new: Step) -> list[str]:
    """What differs between the two requests, the prompt included: a new brief is a new look."""
    names = sorted(old.input.keys() | new.input.keys())
    found = [name for name in names if not _same(old, new, name)]
    if (old.kind, old.endpoint) != (new.kind, new.endpoint):
        found.insert(0, "endpoint")
    return found


class FixCarry:
    """Writes the old plan's fix chains into the new plan where the picture is unchanged."""

    def __init__(
        self,
        old: PlanStatus,
        old_document: Mapping[str, object],
        calls: Mapping[str, JournalCall],
        status_of: StatusOf,
    ) -> None:
        self._old = old
        self._old_requests = requests_of(old_document)
        self._calls = calls
        self._status_of = status_of

    def carry(self, new: Plan, document: Mapping[str, object]) -> CarryResult:
        """The new plan with the fix chains of the old one that still fit; nothing is written."""
        result = CarryResult(copy.deepcopy(dict(document)), new)
        for root, links in self._chains().items():
            result = self._one(result, root, links)
        return result

    def _chains(self) -> dict[str, list[Step]]:
        """The fixes of the old plan by the picture they repair, in file order."""
        plan = self._old.plan
        found: dict[str, list[Step]] = {}
        for step in plan.steps:
            if step.fixes is not None:
                found.setdefault(chain_root(plan, step).id, []).append(step)
        return found

    def _one(self, so_far: CarryResult, root: str, links: list[Step]) -> CarryResult:
        new = so_far.plan
        names = tuple(link.id for link in links)
        target = new.step(root)
        if target is None or any(root in (s.fixes, s.redraws) for s in new.steps):
            return so_far  # the picture is gone, or the new plan keeps a chain of its own
        problem = self._shape_problem(root, links, target) or self._place_problem(new, root, names)
        if problem is None:
            problem = self._holders_problem(new, root)
        if problem is None:
            passed = self._last_passed(links)
            if isinstance(passed, str):
                problem = passed
            else:
                return self._write(so_far, root, tuple(links[: passed + 1]))
        LOG.info("fix chain of %s is not carried: %s", root, problem)
        return replace(so_far, left=(*so_far.left, NotCarried(root, names, problem)))

    def _shape_problem(self, root: str, links: list[Step], target: Step) -> str | None:
        was = self._old.plan.step(root)
        if was is None:
            return None
        changed = _changed_fields(was, target)
        if changed:
            return (
                f"{root} changed in the new plan ({', '.join(changed)}), so its picture needs a "
                "new judgment; the old fix is not taken over"
            )
        if len(chain_members(self._old.plan, was)) != len(links) + 1:
            return "the old chain also holds a redraw or a repair, which are adopted one by one"
        parents = [root, *(each.id for each in links)]
        if any(link.fixes != parent for parent, link in zip(parents, links, strict=False)):
            return "the old fixes do not form one line from the picture"
        return None

    @staticmethod
    def _place_problem(new: Plan, root: str, names: tuple[str, ...]) -> str | None:
        taken = next((step.id for step in new.steps if step.id in names), None)
        return None if taken is None else f"the new plan already has a request named {taken}"

    def _holders_problem(self, new: Plan, root: str) -> str | None:
        """A holder with a call of its own made from the plain picture cannot be moved off it."""
        status = self._status_of(new)
        called = [
            step.id
            for step in holders_of(new, root)
            if (held := status.status_of(step.id)) is not None and held.takes
        ]
        if not called:
            return None
        return (
            f"{', '.join(called)} took the picture of {root} and has a call, so it is not "
            "repointed under the call"
        )

    def _last_passed(self, links: list[Step]) -> int | str:
        """The place of the last fix that the judge or a user passed, or why none counts."""
        passed: int | None = None
        gaps: list[int] = []
        reasons: list[str] = []
        for place, link in enumerate(links):
            item = self._old.status_of(link.id)
            chosen = None if item is None else item.chosen
            if chosen is None or chosen.entry.state != "verified" or not output_url(chosen.entry):
                gaps.append(place)
                reasons.append(f"{link.id} has no verified take with an output")
                continue
            entry = chosen.entry
            problem = stand_of(entry, self._calls.get(entry.tool_use_id)).problem(chained=True)
            if problem is None:
                passed = place
            else:
                reasons.append(f"{link.id} {problem}")
        if passed is None:
            return "no fix of the old chain stands: " + "; ".join(reasons)
        # The later fix was made from the earlier picture, so that call has to exist too.
        if any(place < passed for place in gaps):
            return "a fix before the last passed one has no call: " + "; ".join(reasons)
        return passed

    def _write(self, so_far: CarryResult, root: str, chain: tuple[Step, ...]) -> CarryResult:
        new = so_far.plan
        names = tuple(link.id for link in chain)
        edited: Json = copy.deepcopy(so_far.document)
        requests = requests_of(edited)
        holders = tuple(step.id for step in holders_of(new, root))
        at = position_of(requests, root)
        for offset, link in enumerate(chain, 1):
            requests.insert(at + offset, self._old_request(link.id))
        for holder in holders:
            repoint(requests[position_of(requests, holder)], root, names[-1])
        note = bump_contract(edited, FIX_CONTRACT, "fixes")
        plan = self._edited_plan(edited, new, chain)
        if isinstance(plan, str):
            LOG.info("fix chain of %s is not carried: %s", root, plan)
            return replace(so_far, left=(*so_far.left, NotCarried(root, names, plan)))
        LOG.info("fix chain %s of %s carried; %d request(s) repointed", names, root, len(holders))
        notes = so_far.notes if note is None else (*so_far.notes, note)
        carried = (*so_far.carried, Carried(root, names, holders))
        return CarryResult(edited, plan, carried, so_far.left, notes)

    def _old_request(self, step_id: str) -> Json:
        at = position_of(self._old_requests, step_id)
        return copy.deepcopy(json_object(self._old_requests[at]))

    def _edited_plan(self, edited: Json, new: Plan, chain: Sequence[Step]) -> Plan | str:
        """The edited plan, or why it cannot stand: it must parse, keep order and find the calls."""
        parsed = parse_plan(edited)
        if parsed.plan is None:
            return f"the plan with the fix would break: {'; '.join(parsed.problems[:3])}"
        plan = replace(parsed.plan, folder=new.folder)
        problems = order_problems(plan)
        if problems:
            return f"the plan with the fix would break: {'; '.join(problems[:3])}"
        status = self._status_of(plan)
        for link in chain:
            made = status.status_of(link.id)
            # A fix that would be planned again is a purchase the old export already made.
            if made is None or made.chosen is None or made.chosen.entry.state != "verified":
                return f"the call of {link.id} does not match the picture in the new plan"
        return plan
