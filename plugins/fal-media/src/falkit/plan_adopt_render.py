"""How a run of `plan adopt` is shown: a line for each request, then the count."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.config import SHA_SHOWN
from falkit.estimate_render import JsonObject
from falkit.plan_adopt import OUTCOMES, Decision, OldPlan
from falkit.plan_adopt_carry import Carried, CarryResult, NotCarried
from falkit.plan_status import PlanStatus
from falkit.text import one_line

_UNJUDGED = "unjudged: nobody has looked at the old file"
_UNJUDGED_LONE = "unjudged: nobody has looked at its file"


@dataclass(frozen=True)
class AdoptReport:
    """A run of `plan adopt`: the two plan files, what was decided, and how much was written."""

    new_path: str
    # The earlier plan file; None where a lone call stands for a request.
    old: OldPlan | None
    reason: str
    dry_run: bool
    decisions: Sequence[Decision]
    written: int
    # The new plan against the ledger as the walk left it, for the plan id and the ledger's damage.
    status: PlanStatus
    # A warning for stderr where the journal, which holds the judge's verdicts, is damaged.
    journal_note: str = ""
    # The fix chains of the old plan written into the new one, and those left behind.
    carry: CarryResult | None = None
    # The call made outside any plan that the run let stand, by its tool_use_id.
    lone_call: str | None = None

    @property
    def new_plan_id(self) -> str:
        return self.status.plan.plan_id

    @property
    def counts(self) -> Counter[str]:
        return Counter(decision.outcome for decision in self.decisions)


def _detail(decision: Decision) -> str:
    adoption = decision.adoption
    if adoption is None:
        return one_line(decision.why)
    parts = [f"call {one_line(adoption.tool_use_id)}"]
    if adoption.fix_step is not None:
        parts.append(f"the call of the fix {one_line(adoption.fix_step)}")
    if adoption.redraw_step is not None:
        parts.append(f"the call of the redraw {one_line(adoption.redraw_step)}")
    if decision.words is not None:
        parts.append(f"prompt {decision.words[0]} -> {decision.words[1]} words")
    if decision.unjudged:
        parts.append(_UNJUDGED_LONE if adoption.lone else _UNJUDGED)
    return "; ".join(parts)


def _carried_line(found: Carried, dry_run: bool) -> str:
    verb = "would carry" if dry_run else "carried"
    taken = ", ".join(one_line(name) for name in found.repointed) or "no request yet"
    return (
        f"  {verb} the fix {', '.join(one_line(name) for name in found.fixes)} of "
        f"{one_line(found.root)} into the plan; now taken by {taken}"
    )


def _left_line(found: NotCarried) -> str:
    fixes = ", ".join(one_line(name) for name in found.fixes)
    return f"  not carried: {fixes} of {one_line(found.root)}: {one_line(found.why)}"


def _carry_lines(report: AdoptReport) -> list[str]:
    if report.carry is None:
        return []
    return [
        *(_carried_line(found, report.dry_run) for found in report.carry.carried),
        *(_left_line(found) for found in report.carry.left),
        *(f"  note: {one_line(note)}" for note in report.carry.notes),
    ]


def _closing(report: AdoptReport) -> str:
    counts = report.counts
    line = ", ".join(f"{name} {counts[name]}" for name in OUTCOMES)
    if report.dry_run:
        return f"{line}; dry run, nothing written"
    edited = report.carry is not None and report.carry.changed
    tail = "; the plan file was edited" if edited else ""
    return f"{line}; {report.written} row(s) written to the ledger{tail}"


def _head(report: AdoptReport) -> str:
    old = report.old
    if old is None:
        source = f"the lone call {one_line(report.lone_call or '')}"
    else:
        source = (
            f"{one_line(old.file_name)} (plan {one_line(old.status.plan.plan_id)}, "
            f"sha256 {old.file_sha256[:SHA_SHOWN]})"
        )
    return f"plan {one_line(report.new_plan_id)} from {source}: {one_line(report.reason)}"


def adopt_text(report: AdoptReport) -> str:
    lines = [_head(report)]
    lines += _carry_lines(report)
    if report.decisions:
        width = max(len(decision.step_id) for decision in report.decisions)
        lines += [
            f"  {one_line(decision.step_id):<{width}}  {decision.outcome}  {_detail(decision)}"
            for decision in report.decisions
        ]
    lines.append(_closing(report))
    return "\n".join(lines) + "\n"


def _decision_document(decision: Decision) -> JsonObject:
    adoption = decision.adoption
    words = decision.words
    return {
        "id": decision.step_id,
        "outcome": decision.outcome,
        "why": decision.why,
        "call": None if adoption is None else adoption.tool_use_id,
        "fix_step": None if adoption is None else adoption.fix_step,
        "redraw_step": None if adoption is None else adoption.redraw_step,
        "input_sha256": None if adoption is None else adoption.input_sha256,
        "prompt_words": None if words is None else {"before": words[0], "after": words[1]},
        "unjudged": decision.unjudged,
    }


def adopt_document(report: AdoptReport) -> JsonObject:
    old = report.old
    counts = report.counts
    return {
        "plan": report.new_path,
        "plan_id": report.new_plan_id,
        "from_plan_id": None if old is None else old.status.plan.plan_id,
        "from_file": None if old is None else old.file_name,
        "from_file_sha256": None if old is None else old.file_sha256,
        "lone_call": report.lone_call,
        "reason": report.reason,
        "dry_run": report.dry_run,
        "written": report.written,
        "counts": {name: counts[name] for name in OUTCOMES},
        "requests": [_decision_document(decision) for decision in report.decisions],
        "carried": [
            {"root": each.root, "fixes": list(each.fixes), "repointed": list(each.repointed)}
            for each in (() if report.carry is None else report.carry.carried)
        ],
        "not_carried": [
            {"root": each.root, "fixes": list(each.fixes), "why": each.why}
            for each in (() if report.carry is None else report.carry.left)
        ],
        "ledger": {
            "damaged_lines": report.status.damaged_lines,
            "cut_off_row": report.status.cut_off_row,
        },
    }
