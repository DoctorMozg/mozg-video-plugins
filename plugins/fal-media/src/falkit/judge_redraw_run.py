"""`falkit judge redraw`: the answer checked, a redraw added to the plan file, the takers moved."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.estimate import Estimate
from falkit.failure_registry import Restaging
from falkit.judge_actions import (
    FileChoice,
    acted_file,
    checked_answer,
    recheck_plan,
    without_findings,
)
from falkit.judge_answer import Answer
from falkit.judge_context import JudgeContext
from falkit.judge_decision import Verdict, verdict_for
from falkit.judge_history import earlier_tags
from falkit.judge_place_view import plate_opening
from falkit.judge_plan_file import PlanFile, read_plan_file, replace_plan_file
from falkit.judge_redraw import RedrawEdit, plan_redraw, plan_user_redraw
from falkit.judge_redraw_report import (
    PricedRestaging,
    Redrawn,
    offered_restagings,
    redraw_output,
    restaged_input,
)
from falkit.ledger_cli_write import Refusal
from falkit.models import UnpricedError
from falkit.plan_defaults import resolve_plan
from falkit.plan_model import Plan, Step
from falkit.plan_redraws import REDRAWN_KINDS

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class RedrawOptions:
    answer: Path | None
    as_json: bool
    which: FileChoice = field(default_factory=FileChoice)
    # The user's own redo: no answer is read, and this sentence is what the prompt is amended with.
    sentence: str | None = None
    by: str | None = None
    # Failed questions of the answer whose fix sentences stay out of the prompt.
    drop: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.by is not None and self.by != "user":
            raise ValueError(f"--by names the user for a redraw, got {self.by!r}")
        if (self.by == "user") == (self.answer is not None):
            raise ValueError("a redraw takes either an answer or the user's redo, not both")
        if (self.sentence is not None) != (self.by == "user"):
            raise Refusal("--sentence goes with --by user, and a redraw by the user needs it")
        if self.drop and self.by == "user":
            raise Refusal("--drop leaves out questions of an answer; a redo by the user has none")


def _require_redraw(verdict: Verdict) -> None:
    if verdict.decision != "redraw":
        raise Refusal(f"nothing is drawn again: the decision is {verdict.decision} ({verdict.why})")


def _sent(ctx: JudgeContext, edited: Plan, step_id: str) -> Step:
    """The new request as the plan sends it, its defaults filled in."""
    step = resolve_plan(edited, ctx.inspected.schemas).plan.step(step_id)
    if step is None:
        raise ValueError(f"the edited plan has no request {step_id}")
    return step


def _price(
    ctx: JudgeContext, step: Step, fields: Mapping[str, object]
) -> tuple[Estimate | None, str | None]:
    """The price of one call of the request with these inputs; a call without one says why."""
    try:
        return ctx.inspected.estimator.estimate(step.endpoint, fields), None
    except UnpricedError as error:
        LOG.warning("a call of %s cannot be priced: %s", step.id, error)
        return None, str(error)


def _restaged(
    ctx: JudgeContext, step: Step, offered: tuple[tuple[str, Restaging], ...]
) -> tuple[PricedRestaging, ...]:
    """Each restaging priced as the redraw's call, at its own length where it names one."""
    return tuple(
        PricedRestaging(tag, staging, *_price(ctx, step, restaged_input(step.input, staging)))
        for tag, staging in offered
    )


def _edit_for(
    ctx: JudgeContext, options: RedrawOptions, original: PlanFile
) -> tuple[RedrawEdit, Answer | None]:
    """The redraw to write: from a judge's answer, or from the user's redo whatever was decided."""
    if options.by == "user":
        LOG.info("%s sent back by the user, redrawn from their sentence", ctx.step.id)
        sentence = options.sentence or ""
        return plan_user_redraw(
            original.document, ctx.status, ctx.step, sentence, ctx.redraw_limit
        ), None
    assert options.answer is not None
    answer = checked_answer(ctx, acted_file(ctx, options.which), options.answer)
    _require_redraw(
        verdict_for(answer, ctx.status, ctx.redraw_limit, earlier_tags(ctx.status, ctx.step))
    )
    kept = without_findings(answer, options.drop)
    edit = plan_redraw(original.document, ctx.status, kept, ctx.inspected.schemas, ctx.redraw_limit)
    return edit, kept


def run_redraw(ctx: JudgeContext, options: RedrawOptions, out: TextIO) -> int:
    if ctx.step.kind not in REDRAWN_KINDS:
        raise Refusal(f"{ctx.step.id} makes {ctx.step.kind}; only a picture or a take is redrawn")
    original = read_plan_file(ctx.path)
    edit, answer = _edit_for(ctx, options, original)
    edited = recheck_plan(ctx, edit.document, "redraw")
    sent = _sent(ctx, edited, edit.request_id)
    estimate, problem = _price(ctx, sent, sent.input)
    acting = () if answer is None else answer.acting
    opening = plate_opening(acting, ctx.plan, ctx.step)
    offered = offered_restagings(acting, take=ctx.step.kind == "video", opening=opening)
    layout = replace_plan_file(original, edit.document)
    LOG.info("redraw %s written to %s", edit.request_id, ctx.path)
    redrawn = Redrawn(
        edit,
        str(edit.request["endpoint"]),
        estimate,
        problem,
        ctx.path,
        layout,
        original.layout,
        _restaged(ctx, sent, offered),
    )
    out.write(redraw_output(redrawn, as_json=options.as_json))
    return EXIT_OK
