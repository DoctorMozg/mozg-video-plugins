"""The requests whose chosen file the judge decided to draw again, and whose redraw is not in the
plan yet."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from falkit.judge_record import record_path
from falkit.plan_status import PlanStatus, StepStatus
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)


def awaiting_redraw(status: PlanStatus, decided: frozenset[str]) -> Mapping[str, str]:
    """Each request by id whose standing file has a judge record that decided a redraw no request
    of the plan makes yet, with what to run; one the user passed has no redraw to wait for."""
    answered = _answered(status)
    found: dict[str, str] = {}
    for item in status.steps:
        step_id = item.step.id
        if step_id in decided or step_id in answered:
            continue
        if _decision_of(item) == "redraw":
            LOG.info("%s: its judge decided a redraw, and the plan has none yet", step_id)
            found[step_id] = (
                f"its judge decided a redraw; run falkit judge redraw PLAN --step {step_id}"
            )
    return MappingProxyType(found)


def _answered(status: PlanStatus) -> frozenset[str]:
    """The requests a redraw answers: a root by any redraw of it, and a redraw by a later one of
    its chain, since every redraw names the root and a redraw goes in right after what it redraws.
    """
    answered: set[str] = set()
    seen_in_chain: dict[str, list[str]] = {}
    for step in status.plan.steps:
        if step.redraws is None:
            continue
        answered.add(step.redraws)
        answered.update(seen_in_chain.setdefault(step.redraws, []))
        seen_in_chain[step.redraws].append(step.id)
    return frozenset(answered)


def _decision_of(item: StepStatus) -> object:
    chosen = item.chosen
    if chosen is None or chosen.entry.state != "verified":
        return None
    for file in chosen.entry.files:
        path, sha256 = file.get("path"), file.get("sha256")
        if not isinstance(path, str) or not is_sha256(sha256):
            continue
        record = record_path(Path(path))
        if not record.is_file():
            continue
        try:
            document = read_json_file(record, "the record")
        except (OSError, StrictJsonError) as error:
            LOG.warning("the judge record %s cannot be read: %s", record.name, error)
            continue
        if isinstance(document, Mapping) and document.get("sha256") == sha256:
            return document.get("decision")
    return None
