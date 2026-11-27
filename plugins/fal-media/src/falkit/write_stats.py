"""`write stats`: how often the first redraw of a chain passes, by who wrote its prompt."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.judge_chain import chain_members
from falkit.judge_record import record_path
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus
from falkit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tally:
    judged: int = 0
    passed: int = 0

    def add(self, passed: bool) -> Tally:
        return Tally(self.judged + 1, self.passed + int(passed))

    def as_document(self) -> dict[str, object]:
        rate = None if not self.judged else round(self.passed / self.judged, 3)
        return {"judged": self.judged, "passed": self.passed, "pass_rate": rate}


@dataclass(frozen=True)
class Stats:
    by_writer: dict[str, Tally]
    not_judged: int

    def as_document(self) -> dict[str, object]:
        return {
            "first_retry": {
                who: tally.as_document() for who, tally in sorted(self.by_writer.items())
            },
            "not_judged": self.not_judged,
        }

    def text(self) -> str:
        lines = ["first redraw of a chain, passed on its first look, by who wrote its prompt:"]
        for who, tally in sorted(self.by_writer.items()):
            rate = "-" if not tally.judged else f"{tally.passed / tally.judged:.0%}"
            lines.append(f"  {who}: {tally.passed} of {tally.judged} ({rate})")
        if not self.by_writer:
            lines.append("  no redraw has been judged yet")
        if self.not_judged:
            lines.append(f"  {self.not_judged} first redraw(s) without a judged take")
        return "\n".join(lines) + "\n"


def _first_redraws(status: PlanStatus) -> list[Step]:
    """The earliest redraw of each chain; a chain's later redraws are retries of a retry."""
    found: list[Step] = []
    seen: set[str] = set()
    for step in status.plan.steps:
        if step.redraws is None:
            continue
        members = chain_members(status.plan, step)
        root = members[0].id
        if root not in seen:
            seen.add(root)
            found.append(next(each for each in members if each.redraws is not None))
    return found


def _first_decision(status: PlanStatus, step: Step) -> str | None:
    item = status.status_of(step.id)
    if item is None or not item.takes:
        return None
    first = min(item.takes, key=lambda take: (take.attempt or 0, take.entry.started_at))
    for record in first.entry.files:
        name = record.get("path")
        if not isinstance(name, str) or not name.strip():
            continue
        path = record_path(Path(name))
        if not path.exists():
            continue
        try:
            document = read_json_file(path, "the record")
        except StrictJsonError as error:
            raise Refusal(
                f"{path.name} cannot be read, so the pass rate is unknown: {error}"
            ) from error
        decision = document.get("decision") if isinstance(document, dict) else None
        return decision if isinstance(decision, str) else None
    return None


def stats_of(status: PlanStatus) -> Stats:
    tallies: dict[str, Tally] = {}
    unjudged = 0
    for step in _first_redraws(status):
        decision = _first_decision(status, step)
        if decision is None:
            unjudged += 1
            continue
        who = "code" if step.prompt_source is None else step.prompt_source.by
        tallies[who] = tallies.get(who, Tally()).add(decision == "pass")
    LOG.info("write stats: %s, %d without a judged take", tallies, unjudged)
    return Stats(tallies, unjudged)


@dataclass(frozen=True)
class AbReport:
    by_arm: dict[str, Tally]
    by_shot: dict[str, dict[str, Tally]]
    not_judged: int

    def as_document(self) -> dict[str, object]:
        return {
            "by_arm": {who: tally.as_document() for who, tally in sorted(self.by_arm.items())},
            "by_shot": {
                shot: {who: tally.as_document() for who, tally in sorted(arms.items())}
                for shot, arms in sorted(self.by_shot.items())
            },
            "not_judged": self.not_judged,
        }

    def text(self) -> str:
        lines = ["takes of a paired plan that passed on their first look, by who wrote the prompt:"]
        for who, tally in sorted(self.by_arm.items()):
            rate = "-" if not tally.judged else f"{tally.passed / tally.judged:.0%}"
            lines.append(f"  {who}: {tally.passed} of {tally.judged} ({rate})")
        if not self.by_arm:
            lines.append("  no take has been judged yet")
        for shot, arms in sorted(self.by_shot.items()):
            counts = ", ".join(f"{who} {t.passed} of {t.judged}" for who, t in sorted(arms.items()))
            lines.append(f"  {shot}: {counts}")
        if self.not_judged:
            lines.append(f"  {self.not_judged} take(s) without a judged file")
        return "\n".join(lines) + "\n"


def ab_report_of(status: PlanStatus) -> AbReport:
    """Every take that has a prompt source, counted by shot and by who wrote its prompt."""
    by_arm: dict[str, Tally] = {}
    by_shot: dict[str, dict[str, Tally]] = {}
    unjudged = 0
    for step in status.plan.steps:
        if step.kind != "video" or step.prompt_source is None:
            continue
        decision = _first_decision(status, step)
        if decision is None:
            unjudged += 1
            continue
        who = step.prompt_source.by
        shot = step.links.shot_id or step.id
        passed = decision == "pass"
        by_arm[who] = by_arm.get(who, Tally()).add(passed)
        arms = by_shot.setdefault(shot, {})
        arms[who] = arms.get(who, Tally()).add(passed)
    LOG.info("write ab-report: %s, %d without a judged take", by_arm, unjudged)
    return AbReport(by_arm, by_shot, unjudged)
