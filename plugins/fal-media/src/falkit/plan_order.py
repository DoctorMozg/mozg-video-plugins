"""Ids, dependencies and `@ref:`, `@tail:` or `@part:` strings of a plan: each must lead earlier."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from falkit.plan_input import dependencies_in
from falkit.plan_model import Plan, Step, id_problem
from falkit.text import quoted

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Need:
    """Something a step waits for: a depends_on entry or an `@ref:`, `@tail:` or `@part:`."""

    target: str
    path: str
    by_reference: bool
    image: int | None = None

    @property
    def says(self) -> str:
        if self.by_reference:
            return f"{self.path} refers to {self.target}"
        return f"depends_on names {self.target}"


def needs_of(step: Step) -> tuple[Need, ...]:
    """The depends_on entries of a step, then the references of its input, in document order."""
    listed = [Need(target, "depends_on", False) for target in step.depends_on]
    referred = [Need(ref.target, ref.path, True, ref.image) for ref in dependencies_in(step.input)]
    return tuple(listed + referred)


def waits_for(step: Step) -> tuple[str, ...]:
    """The ids of the requests a step cannot start before, each once."""
    return tuple(dict.fromkeys(need.target for need in needs_of(step)))


def _listed(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


class _Order:
    def __init__(self, plan: Plan) -> None:
        self._plan = plan
        self._first: dict[str, int] = {}
        for step in plan.steps:
            self._first.setdefault(step.id, step.index)
        self._leads_to: dict[str, list[str]] = {}
        for step in plan.steps:
            known = self._leads_to.setdefault(step.id, [])
            known += waits_for(step)
        self._cycles: set[frozenset[str]] = set()

    def problems(self) -> tuple[str, ...]:
        found = self._repeated_ids()
        for step in self._plan.steps:
            found += [text for need in needs_of(step) if (text := self._problem(step, need))]
        return tuple(found)

    def _repeated_ids(self) -> list[str]:
        places: dict[str, list[str]] = {}
        for step in self._plan.steps:
            places.setdefault(step.id, []).append(f"requests[{step.index}]")
        return [
            f"{name}: the id is used by {_listed(where)}"
            for name, where in places.items()
            if len(where) > 1
        ]

    def _problem(self, step: Step, need: Need) -> str | None:
        reason = id_problem(need.target)
        if reason is not None:
            return (
                f"{step.id}: {need.path} refers to {quoted(need.target)}, "
                f"which is no request id: it {reason}"
            )
        first = self._first.get(need.target)
        if first is None:
            return f"{step.id}: {need.says}, but no request has that id"
        if first >= step.index:
            return self._not_earlier(step, need)
        if need.target not in step.depends_on:
            return f"{step.id}: {need.says}, but depends_on does not list {need.target}"
        return self._beyond_the_pictures(step, need)

    def _beyond_the_pictures(self, step: Step, need: Need) -> str | None:
        if need.image is None:
            return None
        target = self._plan.step(need.target)
        made = 1 if target is None else target.input.get("num_images", 1)
        if not isinstance(made, int) or isinstance(made, bool) or need.image <= made:
            return None
        noun = "picture" if made == 1 else "pictures"
        return (
            f"{step.id}: {need.path} refers to picture {need.image} of {need.target}, "
            f"which makes {made} {noun}"
        )

    def _not_earlier(self, step: Step, need: Need) -> str | None:
        route = self._route(need.target, step.id)
        if route is None:
            return (
                f"{step.id}: {need.says}, which comes later in the plan; "
                f"move {need.target} before {step.id}"
            )
        return self._cycle([step.id, *route])

    def _cycle(self, members: list[str]) -> str | None:
        """One message for each set of requests; the other edge of the same loop adds none."""
        key = frozenset(members)
        if key in self._cycles:
            return None
        self._cycles.add(key)
        LOG.debug("dependency cycle through %s", ", ".join(members))
        chain = ", ".join(f"{a} depends on {b}" for a, b in pairwise(members))
        return f"dependency cycle: {chain}"

    def _route(self, start: str, goal: str) -> list[str] | None:
        """The shortest way from `start` to `goal` over the requests each one waits for."""
        came_from: dict[str, str | None] = {start: None}
        queue = deque([start])
        while queue:
            here = queue.popleft()
            if here == goal:
                return self._walked_back(came_from, goal)
            for there in self._leads_to.get(here, ()):
                if there not in came_from:
                    came_from[there] = here
                    queue.append(there)
        return None

    @staticmethod
    def _walked_back(came_from: dict[str, str | None], goal: str) -> list[str]:
        route = [goal]
        while (before := came_from[route[-1]]) is not None:
            route.append(before)
        return route[::-1]


def order_problems(plan: Plan) -> tuple[str, ...]:
    """What is wrong with the order of the requests, in file order; empty when all is in place."""
    return _Order(plan).problems()
