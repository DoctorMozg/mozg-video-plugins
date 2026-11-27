"""Applying the approved items of a plan: an approval names the digest of exactly what was shown."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from dvrkit.init_files import DIGEST_LENGTH, write_with_backup
from dvrkit.init_items import INDENT, MAX_SHOWN, Item, Plan, State
from dvrkit.init_plan import Planner
from dvrkit.init_sources import InitSources
from dvrkit.report import clipped, one_line
from dvrkit.stamps import COMPACT_FORMAT

logger = logging.getLogger(__name__)

# Writes the text to the path, keeps the old file aside under the stamp, returns where it went.
Writer = Callable[[Path, str, str], Path | None]
Clock = Callable[[], datetime]

_APPROVAL = re.compile(rf"([a-z][a-z0-9-]*)=([0-9a-f]{{{DIGEST_LENGTH}}})")


class Outcome(StrEnum):
    APPLIED = "applied"
    SAME = "same"
    SKIPPED = "skipped"
    REFUSED = "refused"
    FAILED = "failed"


_TAGS = {
    Outcome.APPLIED: "[applied]",
    Outcome.SAME: "[same   ]",
    Outcome.SKIPPED: "[skipped]",
    Outcome.REFUSED: "[REFUSED]",
    Outcome.FAILED: "[FAILED ]",
}


def parse_approval(text: str) -> tuple[str, str]:
    """`ITEM=DIGEST` as the plan prints it: the item's id and the digest of its proposal."""
    match = _APPROVAL.fullmatch(text)
    if match is None:
        raise ValueError(f"an approval is ITEM=DIGEST, both copied from the plan, got {text!r}")
    return match[1], match[2]


@dataclass(frozen=True)
class Result:
    """What happened to one item; `backup` is where the replaced file went."""

    item: Item
    outcome: Outcome
    note: str = ""
    backup: Path | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "note", one_line(self.note))

    @property
    def detail(self) -> str:
        if self.outcome is not Outcome.APPLIED:
            return self.note
        if self.backup is None:
            return "created; there was no earlier file to keep"
        return f"earlier file kept as {self.backup}"

    def render(self) -> list[str]:
        lines = [f"{_TAGS[self.outcome]} {self.item.id}: {clipped(str(self.item.path), MAX_SHOWN)}"]
        if self.detail:
            lines.append(f"{INDENT}{clipped(self.detail, 2 * MAX_SHOWN)}")
        return lines

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.item.id,
            "path": str(self.item.path),
            "outcome": self.outcome.value,
            "note": self.note,
            "backup": None if self.backup is None else str(self.backup),
            "digest": self.item.digest,
        }


@dataclass(frozen=True)
class ApplyReport:
    plan: Plan
    results: tuple[Result, ...]

    @property
    def exit_code(self) -> int:
        """1 when something that should be in place is not: refused or failed."""
        bad = (Outcome.REFUSED, Outcome.FAILED)
        return 1 if any(result.outcome in bad for result in self.results) else 0

    def summary(self) -> str:
        counts = Counter(result.outcome for result in self.results)
        return "apply: " + ", ".join(f"{counts[outcome]} {outcome.value}" for outcome in Outcome)

    def render(self) -> str:
        scope, project = self.plan.scope, clipped(str(self.plan.project_dir), MAX_SHOWN)
        blocks = ["\n".join(result.render()) for result in self.results]
        return "\n\n".join([f"apply: scope {scope}, project {project}", *blocks, self.summary()])

    def as_dict(self) -> dict[str, object]:
        return {
            "scope": self.plan.scope,
            "project_dir": str(self.plan.project_dir),
            "ok": self.exit_code == 0,
            "results": [result.as_dict() for result in self.results],
        }

    def as_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Applier:
    """Plans again, then writes the items whose approval matches the proposal as it is now."""

    def __init__(
        self,
        sources: InitSources,
        *,
        clock: Clock = _utc_now,
        write: Writer = write_with_backup,
    ) -> None:
        self._planner = Planner(sources)
        self._clock = clock
        self._write = write

    def apply(
        self, scope: str, render_roots: Sequence[str], approvals: Mapping[str, str]
    ) -> ApplyReport:
        """Settles every item of the plan; `approvals` maps an item's id to its digest."""
        plan = self._planner.plan(scope, render_roots)
        known = [item.id for item in plan.items]
        unknown = [item_id for item_id in approvals if item_id not in known]
        if unknown:
            raise ValueError(
                f"cannot approve {', '.join(unknown)}: the plan has {', '.join(known)}"
            )
        stamp = self._clock().strftime(COMPACT_FORMAT)
        results = tuple(self._settle(item, approvals.get(item.id), stamp) for item in plan.items)
        report = ApplyReport(plan, results)
        logger.info("applied scope %s: %s", scope, report.summary())
        return report

    def _settle(self, item: Item, approved: str | None, stamp: str) -> Result:
        if item.state is State.BLOCKED:
            return Result(item, Outcome.REFUSED, item.note)
        text = item.to_write
        if text is None:
            return Result(item, Outcome.SAME, item.note)
        if approved is None:
            return Result(item, Outcome.SKIPPED, "not approved")
        if approved != item.digest:
            logger.warning(
                "%s: approval %s does not match proposal %s", item.id, approved, item.digest
            )
            return Result(
                item,
                Outcome.REFUSED,
                f"the approval {approved} does not match the proposal {item.digest}: "
                "the file or the options changed since the plan, so plan again",
            )
        try:
            backup = self._write(item.path, text, stamp)
        except OSError as error:
            logger.warning("%s: cannot write %s: %s", item.id, item.path, error)
            return Result(item, Outcome.FAILED, f"cannot write {item.path}: {error}")
        return Result(item, Outcome.APPLIED, backup=backup)
