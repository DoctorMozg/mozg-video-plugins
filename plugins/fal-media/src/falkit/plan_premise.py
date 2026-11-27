"""The premise classes a plan's requests carry, and the classes no verified take has tried yet."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from falkit.plan_model import Premise
from falkit.plan_status import PlanStatus
from falkit.text import quoted

LOG = logging.getLogger(__name__)

_VERIFIED = "verified"


@dataclass(frozen=True)
class PremiseClass:
    """A premise class: the requests that carry it in plan order, and those with a verified take."""

    premise: Premise
    requests: tuple[str, ...]
    verified: tuple[str, ...]


def premise_classes(status: PlanStatus) -> tuple[PremiseClass, ...]:
    """Each class the plan's requests carry, in the order the plan first names it."""
    if not isinstance(status, PlanStatus):
        raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
    carriers: dict[Premise, list[str]] = {}
    verified: dict[Premise, list[str]] = {}
    for item in status.steps:
        for premise in item.step.premise:
            carriers.setdefault(premise, []).append(item.step.id)
            if item.state == _VERIFIED:
                verified.setdefault(premise, []).append(item.step.id)
    return tuple(
        PremiseClass(premise, tuple(ids), tuple(verified.get(premise, ())))
        for premise, ids in carriers.items()
    )


def untried(status: PlanStatus) -> tuple[PremiseClass, ...]:
    """The classes with no verified take yet: generators fail them in known ways, so probe first."""
    found = tuple(each for each in premise_classes(status) if not each.verified)
    if found:
        LOG.info("premise class(es) with no verified take: %s", ", ".join(c.premise for c in found))
    return found
