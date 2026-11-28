"""What `judge record` and `judge fix` tell the agent: the decision, the faults, what comes next."""

from __future__ import annotations

from pathlib import Path

from falkit.estimate import Estimate
from falkit.estimate_core import usd
from falkit.judge_answer import Answer
from falkit.judge_decision import Verdict
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.judge_files import JudgedFile
from falkit.judge_fix import FixEdit
from falkit.judge_record import LipCheck, Written, journal_tags
from falkit.judge_render import NOT_JUDGED
from falkit.text import one_line, shell_word

# What the agent is told of a relip: the offer and its price, and the notes of the measure.
RELIP_REASON = "the person said yes to a relip"


def _journal_line(answer: Answer, verdict: Verdict, written: Written) -> str:
    if written.journal_fault is not None:
        return f"journal: not written ({one_line(written.journal_fault)})"
    if not written.journaled:
        return "journal: not written: the file is not one a call of the ledger fetched"
    word = "pass" if verdict.decision == "pass" else "redo"
    found = journal_tags(answer, verdict)
    tags = f", tags {', '.join(found)}" if found else ""
    return f"journal: verdict {word} by judge{tags}"


def _relip_lines(lip: LipCheck, verdict: Verdict, paths: tuple[Path, str, Path]) -> list[str]:
    offered = lip.offered
    lines = [f"note: {note}" for note in lip.notes]
    if lip.unchecked is not None:
        lines.append(f"open issue: {lip.unchecked} (it holds nothing, the gate shows it)")
    if offered is None:
        if verdict.decision == "relip":
            lines.append(
                "relip: decided on the person's yes; no lip offset outside the bands was read"
            )
        return lines
    price = (
        f"not known ({one_line(offered.price_problem or 'no price')})"
        if offered.worst_case_usd is None
        else f"{usd(offered.worst_case_usd)} at most while the take and its voice run a minute "
        "or less (each started minute is billed)"
    )
    if verdict.decision == "relip":
        return [*lines, f"relip: decided on the person's yes; it costs {price}"]
    plan, step_id, answer = paths
    yes = (
        f"falkit judge record {shell_word(str(plan))} --step {shell_word(step_id)} "
        f"--answer {shell_word(str(answer))} --relip --by user "
        f"--supersede {shell_word(RELIP_REASON)}"
    )
    return [
        *lines,
        f"relip offered: {offered.offer.describe()} (a measure, UNTESTED); one relip costs {price}",
        "  only the person decides it: ask them, and on their yes run " + yes,
    ]


def _next_line(verdict: Verdict, plan: Path, step_id: str, answer: Path, kind: str) -> str:
    if verdict.decision == "fix":
        command = (
            f"falkit judge fix {shell_word(str(plan))} --step {shell_word(step_id)} "
            f"--answer {shell_word(str(answer))}"
        )
        return f"next: {command}"
    if verdict.decision == "redraw":
        command = (
            f"falkit judge redraw {shell_word(str(plan))} --step {shell_word(step_id)} "
            f"--answer {shell_word(str(answer))}"
        )
        return f"next: {command}"
    if verdict.decision == "flag":
        flagged = (
            "next: the picture is flagged for the person: say so at the gate. "
            "Nothing is edited or drawn again on its own"
        )
        if kind != "video":
            return flagged
        command = f"falkit judge offer {shell_word(str(plan))} --step {shell_word(step_id)}"
        return f"{flagged}; `{command}` prices an insert or an extension to put to them"
    if verdict.decision == "relip":
        command = f"falkit judge relip {shell_word(str(plan))} --step {shell_word(step_id)}"
        return f"next: {command}"
    return "next: none, the picture may go on"


def record_text(
    answer: Answer,
    verdict: Verdict,
    judged: JudgedFile,
    written: Written,
    paths: tuple[Path, str, Path],
    lip: LipCheck | None = None,
) -> str:
    """`paths` holds the plan file, the request id and the answer file, for the next command."""
    plan, step_id, answered = paths
    lines = [
        f"judged {judged.path.name} (request {step_id}, {judged.kind}): {verdict.decision}",
        f"  {verdict.why}",
    ]
    lines += [f"  {entry.severity} {entry.brief()}" for entry in answer.acting]
    lines += [f"  minor {entry.brief()}" for entry in answer.minor]
    if answer.unverified:
        lines.append("  unverified: " + ", ".join(e.question.id for e in answer.unverified))
    lines += [f"warning: size not measured, {entry.brief()}" for entry in answer.unmeasured]
    lines.append(f"summary: {one_line(answer.summary)}")
    lines += [f"note: {note}" for note in answer.notes]
    if judged.kind == "video":
        lines.append(f"note: {NOT_JUDGED}")
    if judged.sent is not None:
        lines.append(f"note: {judged.sent.note}")
    lines.append(f"record: {written.path}")
    if written.kept is not None:
        lines.append(f"earlier record kept: {written.kept}")
    lines += _relip_lines(lip or LipCheck(), verdict, paths)
    lines.append(_journal_line(answer, verdict, written))
    lines.append(_next_line(verdict, plan, step_id, answered, judged.kind))
    return "\n".join(lines) + "\n"


def _layout_line(layout: str, before: str) -> str:
    if before == layout:
        return f"({layout})"
    return f"(it was in another layout; now the {layout})"


def fix_text(edit: FixEdit, estimate: Estimate, plan: Path, layout: str, before: str) -> str:
    """The new request, its price, who now takes it, and that the plan is to be checked next."""
    lines = [
        f"fix added: {edit.request_id} ({EDIT_ENDPOINT}), right after {edit.request['fixes']}",
        f"  picture 1 is the picture to repair; {edit.pictures - 1} reference picture(s) follow",
        f"  prompt: {one_line(edit.prompt)}",
    ]
    if edit.repointed:
        lines.append(f"  now take it instead: {', '.join(edit.repointed)}")
    if edit.kept:
        lines.append(
            f"  kept on the old picture (already called): {', '.join(edit.kept)}; "
            "a retake of each is the person's decision"
        )
    lines += [f"  note: {note}" for note in edit.notes]
    lines.append(
        f"  price: expected {usd(estimate.expected_usd)}, worst case {usd(estimate.worst_case_usd)}"
        " (one edit; the plan's worst case already counts it)"
    )
    lines += [
        f"plan file replaced: {plan} {_layout_line(layout, before)}",
        f"next: falkit plan check {shell_word(str(plan))}, then send {edit.request_id} through "
        "the guard like any other request",
    ]
    return "\n".join(lines) + "\n"
