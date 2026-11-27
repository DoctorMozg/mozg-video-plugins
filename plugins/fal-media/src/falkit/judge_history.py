"""What the earlier judgements of a request's chain found, from the records beside its takes."""

from __future__ import annotations

import logging
from pathlib import Path

from falkit.judge_chain import chain_members
from falkit.judge_record import record_path
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus
from falkit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)


def _record_of(file: Path) -> dict[str, object]:
    """The record beside a file; empty where there is none."""
    path = record_path(file)
    if not path.exists():
        return {}
    try:
        document = read_json_file(path, "the record")
    except StrictJsonError as error:
        raise Refusal(
            f"{path.name} cannot be read, so the chain's history is unknown: {error}"
        ) from error
    return document if isinstance(document, dict) else {}


def _tags_in(file: Path) -> frozenset[str]:
    tags = _record_of(file).get("tags")
    if not isinstance(tags, list):
        return frozenset()
    return frozenset(tag for tag in tags if isinstance(tag, str))


def earlier_tags(status: PlanStatus, step: Step) -> frozenset[str]:
    """The tags recorded for every take of the requests of `step`'s chain that stand before it.

    A take that was never judged or recorded adds none: the history is only what was filed.
    """
    found: set[str] = set()
    for member in chain_members(status.plan, step):
        if member.index >= step.index:
            continue
        item = status.status_of(member.id)
        if item is None:
            continue
        for take in item.takes:
            for record in take.entry.files:
                name = record.get("path")
                if isinstance(name, str) and name.strip():
                    found |= _tags_in(Path(name))
    LOG.debug("%s: earlier judgements of its chain found %s", step.id, sorted(found))
    return frozenset(found)


def _failures_in(file: Path) -> tuple[str, ...]:
    """The failures the prior of a judged take listed; a passed take's list is no history."""
    record = _record_of(file)
    prior = record.get("prior")
    listed = prior.get("failures") if isinstance(prior, dict) else None
    if record.get("decision") == "pass" or not isinstance(listed, list):
        return ()
    return tuple(each.strip() for each in listed if isinstance(each, str) and each.strip())


def earlier_faults(status: PlanStatus, step: Step) -> tuple[str, ...]:
    """What the chain's earlier requests were sent back for: the reason of each redo, then the
    failures their priors named, the nearest request first and each text once."""
    reasons: list[str] = []
    failures: list[str] = []
    earlier = [each for each in chain_members(status.plan, step) if each.index < step.index]
    for member in sorted(earlier, key=lambda each: each.index, reverse=True):
        item = status.status_of(member.id)
        if item is None:
            continue
        for take in item.takes:
            reasons += [
                each.reason.strip()
                for each in take.entry.reviews
                if each.verdict == "redo" and each.reason is not None and each.reason.strip()
            ]
            for record in take.entry.files:
                name = record.get("path")
                if isinstance(name, str) and name.strip():
                    failures += _failures_in(Path(name))
    found = tuple(dict.fromkeys((*reasons, *failures)))
    LOG.debug("%s: its chain was sent back for %d fault(s)", step.id, len(found))
    return found
