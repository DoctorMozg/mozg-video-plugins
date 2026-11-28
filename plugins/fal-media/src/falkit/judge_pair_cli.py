"""`falkit judge pair`: the sheet that sets the two takes of a joint side by side, and the
judge's answer to it recorded, decided and, when the switch allows, drawn again."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, PROG
from falkit.fetch_process import require_tools
from falkit.journal_store import JournalFactory
from falkit.judge_actions import FileChoice, file_of, recheck_plan
from falkit.judge_contact import prepare_folder
from falkit.judge_context import JudgeContext
from falkit.judge_files import JudgedFile, reference_files
from falkit.judge_motion_file import read_motion
from falkit.judge_pair_decision import PairStanding, decide_pair, redraw_sentences
from falkit.judge_pair_frames import render_pair_frames
from falkit.judge_pair_record import (
    PairAnswer,
    PairVerdict,
    PairWritten,
    check_pair_answer,
    write_pair_record,
)
from falkit.judge_pair_sheet import (
    PairSheet,
    PairSheetView,
    ShownTake,
    build_pair_sheet,
    pair_sheet_document,
    pair_sheet_text,
)
from falkit.judge_pairs import TakePair, pair_of
from falkit.judge_plan_file import PlanFile, read_plan_file, replace_plan_file
from falkit.judge_record import filed_record, record_path
from falkit.judge_redraw import RedrawEdit, plan_pair_redraw
from falkit.judge_sent import SentCalls, as_sent
from falkit.judge_standing import standing_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import inspect_plan, status_of
from falkit.plan_model import Step
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import one_line
from falkit.trim_window import kept_extent

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class PairOptions:
    plan: Path
    join: str
    # A new folder for the frames; a temporary one when None.
    frames_folder: Path | None = None
    as_json: bool = False
    # The judge's answer to the sheet; given, it is recorded instead of the sheet being printed.
    answer: Path | None = None
    # The reason for filing a second record of the joint beside the take; None for a first one.
    supersede: str | None = None


def load_pair(
    sources: PlanSources, path: Path, join_id: str, journal: JournalFactory
) -> tuple[JudgeContext, TakePair]:
    """The plan must read; the context stands at the earlier take, the pair holds both."""
    if not join_id.strip():
        raise ValueError("--join needs a joint id")
    what = inspect_plan(path, sources)
    plan = what.review.plan
    if plan is None:
        LOG.warning("plan %s does not read: %d fault(s)", path, len(what.review.problems))
        raise Refusal(f"the plan {path} does not fit the contract; `falkit plan check` lists why")
    pair = pair_of(plan, join_id)
    status = status_of(what, sources)
    ctx = JudgeContext(path, what, plan, pair.earlier.current, status, sources, SentCalls(journal))
    return ctx, pair


def shown_take(ctx: JudgeContext, step: Step) -> ShownTake:
    """The chosen take of `step` with the scan its own `judge sheet` kept beside it."""
    judged = file_of(replace(ctx, step=step), FileChoice())
    if judged.kind != "video":
        raise Refusal(f"{step.id} made a {judged.kind}; a joint is judged between two takes")
    scan = read_motion(judged.path, judged.sha256)
    shown = as_sent(step, judged.sent)
    return ShownTake(
        judged, scan, shown, tuple(reference_files(ctx.status, shown, judged.sent, ctx.uploads))
    )


def run_pair_sheet(
    sources: PlanSources, journal: JournalFactory, options: PairOptions, out: TextIO
) -> int:
    ctx, pair = load_pair(sources, options.plan, options.join, journal)
    sheet = _sides(ctx, pair)
    runner = sources.runner()
    require_tools(runner, ("ffmpeg",))
    folder = prepare_folder(options.frames_folder)
    files = (sheet.earlier.judged.path, sheet.later.judged.path)
    drawn = render_pair_frames(*files, sheet.frames, folder, runner)
    view = PairSheetView(ctx.plan.plan_id, sheet, drawn)
    LOG.info("pair sheet %s of joint %s, frames in %s", sheet.fingerprint, pair.id, folder)
    out.write(to_json(pair_sheet_document(view)) if options.as_json else pair_sheet_text(view))
    return EXIT_OK


def _sides(ctx: JudgeContext, pair: TakePair) -> PairSheet:
    earlier, later = (shown_take(ctx, each.current) for each in (pair.earlier, pair.later))
    trimmed = TakePair(
        pair.joint,
        replace(
            pair.earlier,
            kept=kept_extent(ctx.calls.rows, earlier.judged.path, earlier.judged.sha256),
        ),
        replace(
            pair.later, kept=kept_extent(ctx.calls.rows, later.judged.path, later.judged.sha256)
        ),
    )
    return build_pair_sheet(trimmed, earlier, later)


def _read_answer(path: Path) -> object:
    try:
        return read_json_file(path, "the judge's answer")
    except StrictJsonError as error:
        raise Refusal(f"the answer is refused: {error}") from error


def earlier_broke(judged: JudgedFile) -> frozenset[str]:
    """The tags of the critical and major faults the take's own record holds; none without one."""
    if filed_record(judged.path, judged.sha256) is None:
        LOG.info("%s has no record of its own, so no fault of its own is known", judged.path.name)
        return frozenset()
    path = record_path(judged.path)
    document = read_json_file(path, "the record")
    tags = document.get("tags") if isinstance(document, dict) else None
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise Refusal(f"{path.name} lists no tags, so its faults cannot be weighed at the joint")
    return frozenset(tags)


@dataclass(frozen=True)
class _Decided:
    verdict: PairVerdict
    original: PlanFile | None = None
    edit: RedrawEdit | None = None


def _decide(ctx: JudgeContext, pair: TakePair, answer: PairAnswer) -> _Decided:
    """The verdict, with the plan edit of its redraw; a refused edit makes the pair a blocker."""
    standing = PairStanding(
        standing_of(ctx.status, pair.earlier.current),
        standing_of(ctx.status, pair.later.current),
        earlier_broke(answer.sheet.earlier.judged),
    )
    verdict = decide_pair(answer, standing)
    if verdict.decision != "redraw":
        return _Decided(verdict)
    side = pair.earlier if verdict.fault_to == "earlier" else pair.later
    original = read_plan_file(ctx.path)
    try:
        sentences = redraw_sentences(answer, verdict.fault_to)
        edit = plan_pair_redraw(original.document, ctx.status, side.current, sentences)
        recheck_plan(ctx, edit.document, "redraw")
    except Refusal as error:
        LOG.warning("the redraw at joint %s is refused: %s", pair.id, error)
        return _Decided(decide_pair(answer, standing, refusal=str(error)))
    return _Decided(verdict, original, edit)


def _journal_line(written: PairWritten, verdict: PairVerdict) -> str:
    if written.journal_fault is not None:
        return f"journal: not written ({one_line(written.journal_fault)})"
    if written.journaled:
        return "journal: verdict redo by judge, with the joint"
    if verdict.decision == "pass":
        return "journal: not written: a pass leaves the takes as their own records stand"
    return "journal: not written: the file is not one a call of the ledger fetched"


def _next_line(verdict: PairVerdict) -> str:
    if verdict.decision == "redraw":
        return "next: falkit plan check, then run the plan; the new take is judged on its own first"
    if verdict.blocker:
        return "next: the pair is a blocker; only the user clears it, so show them the findings"
    if verdict.decision == "flag":
        return "next: the pair is flagged for the person: say so at the gate"
    return "next: none, the joint holds"


def pair_answer_text(answer: PairAnswer, decided: _Decided, written: PairWritten) -> str:
    verdict, pair = decided.verdict, answer.sheet.pair
    lines = [f"judged joint {pair.id} ({pair.kind}): {verdict.decision}", f"  {verdict.why}"]
    lines += [f"  {entry.question.severity} {entry.brief()}" for entry in answer.acting]
    lines += [f"  minor {entry.brief()}" for entry in answer.minor]
    if answer.unverified:
        lines.append("  unverified: " + ", ".join(e.question.id for e in answer.unverified))
    lines += [f"summary: {one_line(answer.summary)}", f"record: {written.path}"]
    lines.append(_journal_line(written, verdict))
    edit = decided.edit
    if edit is not None:
        lines.append(f"redraw added: {edit.request_id}, redraw {edit.number} of {edit.root}")
        lines.append(f"  prompt: {one_line(edit.prompt)}")
        if edit.repointed:
            lines.append(f"  now take it instead: {', '.join(edit.repointed)}")
        lines += [f"  note: {note}" for note in edit.notes]
    lines.append(_next_line(verdict))
    return "\n".join(lines) + "\n"


def pair_answer_document(
    answer: PairAnswer, decided: _Decided, written: PairWritten
) -> dict[str, object]:
    verdict, edit = decided.verdict, decided.edit
    return {
        "joint": answer.sheet.pair.id,
        "decision": verdict.decision,
        "why": verdict.why,
        "fault_to": verdict.fault_to,
        "blocker": verdict.blocker,
        "tags": list(answer.tags()),
        "record": str(written.path),
        "journaled": written.journaled,
        "journal_fault": written.journal_fault,
        "redraw": None
        if edit is None
        else {
            "request": edit.request_id,
            "root": edit.root,
            "number": edit.number,
            "prompt": edit.prompt,
            "repointed": list(edit.repointed),
            "kept_with_calls": list(edit.kept),
            "notes": list(edit.notes),
        },
    }


def run_pair_answer(
    sources: PlanSources, journal: JournalFactory, options: PairOptions, out: TextIO, err: TextIO
) -> int:
    """The record first, so a second answer for the joint is refused before the plan is edited."""
    if options.answer is None:
        raise ValueError("run_pair_answer needs the answer file")
    ctx, pair = load_pair(sources, options.plan, options.join, journal)
    answer = check_pair_answer(_sides(ctx, pair), _read_answer(options.answer))
    decided = _decide(ctx, pair, answer)
    written = write_pair_record(answer, decided.verdict, journal, options.supersede)
    if written.journal_fault is not None:
        err.write(f"{PROG}: note: the record is written, but the journal did not take it\n")
    if decided.original is not None and decided.edit is not None:
        replace_plan_file(decided.original, decided.edit.document)
        LOG.info("pair redraw %s written to %s", decided.edit.request_id, ctx.path)
    done = (answer, decided, written)
    out.write(to_json(pair_answer_document(*done)) if options.as_json else pair_answer_text(*done))
    return EXIT_OK
