"""What the three judge actions share: the plan read and checked once, the request, the ledger."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.journal_store import JournalFactory
from falkit.judge_sent import SentCalls
from falkit.judge_standing import MAX_REDRAWS
from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus
from falkit.text import clipped, quoted
from falkit.upload_records import Records

LOG = logging.getLogger(__name__)

_IDS_SHOWN = 8
_ID_CHARS = 40


@dataclass(frozen=True)
class JudgeContext:
    """A plan file with one of its requests, and the ledger matched against the plan."""

    path: Path
    inspected: Inspected
    plan: Plan
    step: Step
    status: PlanStatus
    sources: PlanSources
    # The journal's calls, read only when a call no longer matches its request.
    calls: SentCalls
    # What the run allows a chain; the budget unless the command lowers it.
    redraw_limit: int = MAX_REDRAWS

    def uploads(self) -> Records | None:
        """The upload records, which tie a link a call sent back to the local file it was."""
        try:
            return self.sources.uploads().read()
        except Exception:
            # Like the journal, the records are evidence beside the ledger; judging goes on.
            LOG.warning("the upload records could not be read", exc_info=True)
            return None


def load_context(
    sources: PlanSources, path: Path, step_id: str, journal: JournalFactory
) -> JudgeContext:
    """The plan must read; its problems do not stop a look at a picture it already made."""
    if not step_id.strip():
        raise ValueError("--step needs a request id")
    what = inspect_plan(path, sources)
    plan = what.review.plan
    if plan is None:
        LOG.warning("plan %s does not read: %d fault(s)", path, len(what.review.problems))
        raise Refusal(f"the plan {path} does not fit the contract; `falkit plan check` lists why")
    step = plan.step(step_id)
    if step is None:
        ids = ", ".join(clipped(each.id, _ID_CHARS) for each in plan.steps[:_IDS_SHOWN])
        more = ", ..." if len(plan.steps) > _IDS_SHOWN else ""
        raise Refusal(f"the plan has no request {quoted(step_id)}; its requests are {ids}{more}")
    return JudgeContext(
        path, what, plan, step, status_of(what, sources), sources, SentCalls(journal)
    )
