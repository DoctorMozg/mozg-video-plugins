"""`falkit judge backfill`: a sheet for each chosen picture and take without a current record,
and for each joint between two passed takes without a pair record."""

from __future__ import annotations

import io
import logging
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, PROG
from falkit.estimate_render import JsonObject
from falkit.journal_store import JournalFactory
from falkit.judge_actions import FileChoice, SheetOptions, print_sheet
from falkit.judge_contact import prepare_folder
from falkit.judge_context import JudgeContext
from falkit.judge_pair_cli import PairOptions, run_pair_sheet
from falkit.judge_record import record_path
from falkit.judge_status import (
    PREFILTERED,
    FileJudgement,
    PairJudgement,
    PlanJudgement,
    judge_plan,
    waiting_on_stale,
)
from falkit.judge_supersede import FLAG
from falkit.ledger_cli_write import Refusal
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.text import shell_word

LOG = logging.getLogger(__name__)

HELD = (
    "    held: each fail is an open blocker that only the user's pass clears; the judge looks "
    "after it"
)
NEXT = (
    "next: give each sheet as it is to the physical judge, save its reply as the answer file "
    "named, then run the record line"
)


@dataclass(frozen=True)
class BackfillOptions:
    plan: Path
    # A new folder for the sheets and the pictures of takes; a temporary one when None.
    folder: Path | None
    as_json: bool


@dataclass(frozen=True)
class Backfilled:
    """One chosen file: its sheet and the command that files the judge's answer, or the fails of
    the prefilter that keep the judge away, or why neither."""

    judgement: FileJudgement
    sheet: Path | None = None
    answer: Path | None = None
    record: tuple[str, ...] = ()
    problem: str | None = None
    prefiltered: tuple[str, ...] = ()

    @property
    def lacks_sheet(self) -> bool:
        return self.sheet is None and not self.prefiltered

    def as_document(self) -> JsonObject:
        return self.judgement.as_document() | {
            "sheet": None if self.sheet is None else str(self.sheet),
            "answer": None if self.answer is None else str(self.answer),
            "record": list(self.record) or None,
            "problem": self.problem,
            "prefiltered": list(self.prefiltered) or None,
        }

    def as_lines(self) -> list[str]:
        each = self.judgement
        head = f"  {each.step_id} t{each.attempt}  {each.state}"
        if self.prefiltered:
            return [
                f"{head}: no judge is asked",
                *(f"    {line}" for line in self.prefiltered),
                HELD,
            ]
        if self.sheet is None:
            return [f"{head}  no sheet: {self.problem}"]
        return [
            f"{head}  sheet: {self.sheet}",
            f"    record: {' '.join(shell_word(word) for word in self.record)}",
        ]


@dataclass(frozen=True)
class PairBackfilled:
    """One joint due: its pair sheet and the command that files the judge's answer, or why not."""

    pair: PairJudgement
    sheet: Path | None = None
    answer: Path | None = None
    record: tuple[str, ...] = ()
    problem: str | None = None

    @property
    def lacks_sheet(self) -> bool:
        return self.sheet is None

    def as_document(self) -> JsonObject:
        return self.pair.as_document() | {
            "sheet": None if self.sheet is None else str(self.sheet),
            "answer": None if self.answer is None else str(self.answer),
            "record": list(self.record) or None,
            "problem": self.problem,
        }

    def as_lines(self) -> list[str]:
        head = f"  joint {self.pair.joint} ({self.pair.kind})  {self.pair.state}"
        if self.sheet is None:
            return [f"{head}  no sheet: {self.problem}"]
        return [
            f"{head}  sheet: {self.sheet}",
            f"    record: {' '.join(shell_word(word) for word in self.record)}",
        ]


def run_backfill(
    sources: PlanSources, journal: JournalFactory, options: BackfillOptions, out: TextIO
) -> int:
    plan = Path(os.path.abspath(options.plan))
    judged = judge_plan(sources, plan, journal)
    # A take already held by the prefilter is listed again with its fails, still with no sheet.
    wanted = [(s.ctx, each) for s in judged.steps for each in (*s.unjudged, *s.blocked)]
    joints = [each for each in judged.pairs if each.state == "missing"]
    folder: Path | None = None
    done: list[Backfilled] = []
    paired: list[PairBackfilled] = []
    if wanted or joints:
        folder = prepare_folder(options.folder)
        done = [_backfilled(ctx, each, folder, plan) for ctx, each in wanted]
        paired = [_pair_backfilled(sources, journal, each, folder, plan) for each in joints]
    missed = [each for each in _all(done, paired) if each.lacks_sheet]
    waiting = waiting_on_stale(judged)
    LOG.info(
        "backfill of %s: %d sheet(s) in %s, %d without, %d joint(s) wait on records listed",
        judged.plan_id,
        sum(1 for each in _all(done, paired) if each.sheet is not None),
        folder,
        len(missed),
        len(waiting),
    )
    if options.as_json:
        out.write(_json(judged, folder, done, paired, waiting))
    else:
        out.write(_report(judged, folder, done, paired, waiting))
    if missed:
        raise Refusal(
            f"{len(missed)} {_noun(paired)} got no sheet; each line above says why, and "
            "`falkit judge status` lists them"
        )
    return EXIT_OK


def _all(done: list[Backfilled], paired: list[PairBackfilled]) -> list[Backfilled | PairBackfilled]:
    return [*done, *paired]


def _noun(paired: list[PairBackfilled]) -> str:
    return "chosen file(s) or joint(s)" if paired else "chosen file(s)"


def _pair_backfilled(
    sources: PlanSources, journal: JournalFactory, pair: PairJudgement, folder: Path, plan: Path
) -> PairBackfilled:
    name = f"pair-{pair.joint}"
    printed = io.StringIO()
    try:
        run_pair_sheet(sources, journal, PairOptions(plan, pair.joint, folder / name), printed)
    except Refusal as error:
        LOG.warning("no sheet for joint %s: %s", pair.joint, error)
        return PairBackfilled(pair, problem=str(error))
    sheet = folder / f"{name}.txt"
    try:
        sheet.write_text(printed.getvalue(), encoding="utf-8")
    except OSError as error:
        LOG.error("writing the sheet %s failed: %s", sheet, error)
        raise Refusal(
            f"the sheet cannot be written to {sheet}: {error.strerror or error}"
        ) from error
    answer = folder / f"{name}.answer.json"
    words = (PROG, "judge", "pair", str(plan), "--join", pair.joint, "--answer", str(answer))
    return PairBackfilled(pair, sheet, answer, words)


def _backfilled(
    ctx: JudgeContext, judgement: FileJudgement, folder: Path, plan: Path
) -> Backfilled:
    if judgement.file is None:
        # A file that is gone or changed since the fetch has nothing a sheet could show.
        return Backfilled(judgement, problem=judgement.why)
    name = f"{judgement.step_id}-t{judgement.attempt}"
    frames = folder / name if ctx.step.kind == "video" else None
    options = SheetOptions(FileChoice(judgement.attempt, None), frames, False)
    try:
        printed = print_sheet(ctx, options, io.StringIO())
    except Refusal as error:
        LOG.warning("no sheet for %s: %s", name, error)
        return Backfilled(judgement, problem=str(error))
    if printed.skipped is not None:
        fails = printed.skipped.fails
        LOG.info("backfill: the prefilter fails %s, so no judge is asked", name)
        held = ", ".join(f"{fail.code} open" for fail in fails)
        blocked = replace(judgement, state="prefiltered", why=f"{PREFILTERED}: {held}")
        return Backfilled(blocked, prefiltered=tuple(f"{f.code}: {f.evidence}" for f in fails))
    sheet = folder / f"{name}.txt"
    try:
        sheet.write_text(printed.text, encoding="utf-8")
    except OSError as error:
        LOG.error("writing the sheet %s failed: %s", sheet, error)
        raise Refusal(
            f"the sheet cannot be written to {sheet}: {error.strerror or error}"
        ) from error
    answer = folder / f"{name}.answer.json"
    return Backfilled(judgement, sheet, answer, _record(judgement, plan, answer))


def _record(judgement: FileJudgement, plan: Path, answer: Path) -> tuple[str, ...]:
    """The record line; a record already beside the file is replaced only with a reason."""
    words = [PROG, "judge", "record", str(plan), "--step", judgement.step_id]
    words += ["--attempt", str(judgement.attempt), "--answer", str(answer)]
    if judgement.file is not None and record_path(judgement.file).exists():
        words += [FLAG, f"backfill: {judgement.why}"]
    return tuple(words)


def _report(
    judged: PlanJudgement,
    folder: Path | None,
    done: list[Backfilled],
    paired: list[PairBackfilled],
    waiting: tuple[PairJudgement, ...],
) -> str:
    if folder is None:
        joints = ", and no joint lacks its pair record" if judged.pairs else ""
        return f"backfill of {judged.plan_id}: every chosen file has a current record{joints}\n"
    every = _all(done, paired)
    built = sum(1 for each in every if each.sheet is not None)
    lacking = sum(1 for each in every if each.lacks_sheet)
    prefiltered = len(every) - built - lacking
    failed = f", {prefiltered} take(s) the prefilter failed" if prefiltered else ""
    lines = [
        f"backfill of {judged.plan_id}: {built} sheet(s) in {folder}, "
        f"{lacking} {_noun(paired)} without one{failed}"
    ]
    for each in every:
        lines.extend(each.as_lines())
    if waiting:
        lines.append(
            f"then {len(waiting)} joint(s) wait on the records above, and come due once their "
            "takes pass; run backfill again for them:"
        )
        lines.extend(each.as_line() for each in waiting)
    if built:
        lines.append(NEXT)
    return "\n".join(lines) + "\n"


def _json(
    judged: PlanJudgement,
    folder: Path | None,
    done: list[Backfilled],
    paired: list[PairBackfilled],
    waiting: tuple[PairJudgement, ...],
) -> str:
    return to_json(
        {
            "plan_id": judged.plan_id,
            "folder": None if folder is None else str(folder),
            "files": [each.as_document() for each in done],
            "joints": [each.as_document() for each in paired],
            "waiting_joints": [each.as_document() for each in waiting],
        }
    )
