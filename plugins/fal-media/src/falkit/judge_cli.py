"""The `falkit judge` command: questions for a picture or take, the answer filed, fixes, redraws."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP, PROG, refuse
from falkit.fetch_process import ToolMissingError
from falkit.journal_fields import REVIEWERS
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_actions import (
    FileChoice,
    FixOptions,
    RecordOptions,
    ScanOptions,
    SheetOptions,
    run_fix,
    run_record,
    run_scan,
    run_sheet,
)
from falkit.judge_backfill import BackfillOptions, run_backfill
from falkit.judge_context import load_context
from falkit.judge_ingest import WAVE, IngestOptions, run_ingest
from falkit.judge_insert import OfferOptions, run_offer
from falkit.judge_keep import run_keep
from falkit.judge_pair_cli import PairOptions, run_pair_answer, run_pair_sheet
from falkit.judge_pick_cli import PickOptions, run_pick_answer, run_pick_apply, run_pick_sheet
from falkit.judge_redraw_run import RedrawOptions, run_redraw
from falkit.judge_relip import RelipOptions, run_relip
from falkit.judge_standing import MAX_REDRAWS
from falkit.judge_status import judge_plan
from falkit.judge_supersede import FLAG, require_reason
from falkit.ledger_cli_args import call_id
from falkit.ledger_cli_write import Refusal
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)


def _path(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the path needs a name")
    return Path(os.path.abspath(text))


def _reason(text: str) -> str:
    try:
        return require_reason(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _sentence(text: str) -> str:
    # The user's words go into a prompt, so they are folded to one line but never cut.
    folded = one_line(text)
    if not folded:
        raise argparse.ArgumentTypeError("a sentence cannot be empty")
    return folded


def _two_tries(text: str) -> tuple[int, ...]:
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 2 or not all(part.isdigit() and int(part) > 0 for part in parts):
        raise argparse.ArgumentTypeError(f"two try numbers such as 1,3 are needed, got {text!r}")
    return tuple(int(part) for part in parts)


def _wave_size(text: str) -> int:
    if not text.strip().isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"--wave is a number of sheets, 1 or more, got {text!r}")
    return int(text)


def _plan_and_step(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json with the request")
    parser.add_argument(
        "--step", required=True, type=call_id, metavar="ID", help="the id of the request judged"
    )


def _drop(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--drop",
        action="append",
        default=[],
        metavar="QUESTION",
        help="a failed question of the answer, by number (Q3) or key (support), whose fix "
        "sentence is left out, such as a fault the person will mend in post; repeat for more",
    )


def _redraw_limit(text: str) -> int:
    try:
        limit = int(text)
    except ValueError:
        limit = 0
    if not 1 <= limit <= MAX_REDRAWS:
        raise argparse.ArgumentTypeError(f"--max is 1 to {MAX_REDRAWS} redraws, got {quoted(text)}")
    return limit


def _max_redraws(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--max",
        type=_redraw_limit,
        metavar="N",
        help=(
            f"redraws a request's chain may hold in this run, 1 to {MAX_REDRAWS} (the most "
            "allowed when left out); a chain at the limit is flagged for the person, never "
            "drawn again"
        ),
    )


def _which_file(parser: argparse.ArgumentParser) -> None:
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--attempt",
        type=int,
        metavar="N",
        help="the try to judge; the request's chosen fetched take when left out",
    )
    which.add_argument(
        "--file",
        type=_path,
        metavar="PATH",
        help="judge this file against the request's questions; the ledger need not know it",
    )


class JudgeCommand:
    name = "judge"
    summary = (
        "the physical judge: a take scanned, questions for a picture, a take or a joint, the "
        "answer filed, a still fixed, a request drawn again, a take relipped or a repair "
        "offered; and the pick between two passed takes of a key shot"
    )

    def __init__(
        self,
        sources: PlanSources | None = None,
        journal: JournalFactory = Journal.at_default_home,
        stdin: TextIO | None = None,
    ) -> None:
        self._sources = PlanSources() if sources is None else sources
        self._journal = journal
        self._stdin = sys.stdin if stdin is None else stdin

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="judge_command", required=True, metavar="action")
        sheet = actions.add_parser(
            "sheet",
            help="list the questions, the pictures and the references for one request",
            description=(
                "Print what a judge needs for one request: its file (for a take, its scan, "
                "contact sheets of cells with a legend, a window around each cut, flash or "
                "black run, and the last frame large), the pictures it was made from, its "
                "prompt and the numbered questions with the answer format. A take is scanned "
                "here, and the scan is kept beside it as <file>.motion.json for `record`."
            ),
        )
        _plan_and_step(sheet)
        _which_file(sheet)
        sheet.add_argument(
            "--frames",
            type=_path,
            metavar="DIR",
            help="a new folder for the pictures of a take; a temporary one when left out",
        )
        sheet.add_argument("--json", action="store_true", help="print JSON")
        sheet.add_argument(
            "--held-from",
            type=_path,
            metavar="ANSWER",
            help=(
                "print the window sheet of a take instead: every frame between the cells where "
                "the answer's held_track loses a prop, drawn into --frames"
            ),
        )
        record = actions.add_parser(
            "record",
            help="check the judge's answer and file it: a record beside the file, a journal row",
            description=(
                "Check the answer to a sheet, decide (pass, fix, redraw or flag), write the "
                "record beside the file as <file>.judge.json and a verdict row, by judge, to "
                "the journal. A still with a critical or major fault and an edit left is to be "
                "fixed; a still whose edits are spent, and a take with a critical fault, is to "
                "be drawn again while redraws are left; every other fault is flagged for the "
                "person. A take needs the scan that `sheet` kept beside it."
            ),
        )
        _plan_and_step(record)
        _which_file(record)
        _max_redraws(record)
        record.add_argument(
            "--answer", required=True, type=_path, metavar="FILE", help="the answer as JSON"
        )
        record.add_argument(
            "--window-answer",
            type=_path,
            metavar="FILE",
            help=(
                "the answer to the window sheet that `sheet --held-from` printed; needed where "
                "the held track loses a prop between cells"
            ),
        )
        record.add_argument(
            "--relip",
            action="store_true",
            help=(
                "file the person's yes to the relip offered for a take whose picture passed and "
                "whose lip offset lies outside the bands: the decision becomes relip. Needs "
                "--by user, and --supersede once the take has a record"
            ),
        )
        record.add_argument(
            "--by",
            choices=REVIEWERS,
            help="who said yes to --relip (only the user's yes decides one); agent is the default",
        )
        record.add_argument(
            FLAG,
            type=_reason,
            metavar="REASON",
            help=(
                "file a second record of a file that has one: the earlier record is kept beside "
                "it as <file>.judge.superseded-<n>.json and the reason goes into the journal"
            ),
        )
        scan = actions.add_parser(
            "scan",
            help="measure every frame of a take for cuts, flashes, black frames and freezes",
            description=(
                "Decode every frame of a video file once and report where it cuts, flashes, "
                "goes black or freezes, and whether it starts dark or garbled, with frame "
                "numbers and times from its first frame. Free and quick; nothing is written "
                "and nothing is sent. The thresholds are in data/motion_scan.json."
            ),
        )
        scan.add_argument("file", type=_path, metavar="FILE", help="the video file to scan")
        scan.add_argument("--json", action="store_true", help="print JSON")
        fix = actions.add_parser(
            "fix",
            help="add an edit request that repairs a still the judge failed",
            description=(
                "For an answer whose decision is fix, add a request that edits the picture "
                "(nano-banana-pro/edit) right after it in the plan file, and point the requests "
                "that took the picture at the edit. With --by user and --sentence, no answer is "
                "read: the user's own edit is added whatever the judge decided, such as after a "
                "flag at the redraw limit. --drop leaves a failed question's sentence out. The "
                "plan file is replaced in place; check it with `falkit plan check` next. Nothing "
                "is sent to fal."
            ),
        )
        _plan_and_step(fix)
        _which_file(fix)
        _max_redraws(fix)
        fixed_by = fix.add_mutually_exclusive_group(required=True)
        fixed_by.add_argument("--answer", type=_path, metavar="FILE", help="the answer as JSON")
        fixed_by.add_argument(
            "--by",
            choices=("user",),
            help="the user chose an edit: add it whatever the judge decided, such as a flag",
        )
        fix.add_argument(
            "--sentence",
            type=_sentence,
            metavar="TEXT",
            help="with --by user: what the edit changes, one sentence after the repair opening",
        )
        _drop(fix)
        redraw = actions.add_parser(
            "redraw",
            help="add a request that draws a picture or a take again from an amended prompt",
            description=(
                "For an answer whose decision is redraw, add <root>-redraw<n> right after the "
                "request judged: the root's request again, its prompt amended with the "
                "answer's fix sentences and the failure registry's correction for the tag of "
                "each fault (the second redraw carries the findings of both judgements). "
                "Requests that took the output and have no call are pointed at the redraw; one "
                "that has a call stops it. A fault the take's first frame shows is fixed in "
                "that picture first, and the redraw starts from the fix. The report also lists "
                "the registry's cheaper restagings for the faults, each priced, for the agent "
                "to offer the person; they are not added. With --by user and --sentence, no answer "
                "is read: the user's own redo adds the same request, its prompt amended with that "
                "sentence, whatever the judge decided; only the user's word starts it. The plan "
                "file is replaced in place; check it with `falkit plan check` next. Nothing is "
                "sent to fal."
            ),
        )
        _plan_and_step(redraw)
        _which_file(redraw)
        _max_redraws(redraw)
        source = redraw.add_mutually_exclusive_group(required=True)
        source.add_argument("--answer", type=_path, metavar="FILE", help="the answer as JSON")
        source.add_argument(
            "--by",
            choices=("user",),
            help="the user sent the picture or take back: draw it again whatever the judge decided",
        )
        redraw.add_argument(
            "--sentence",
            type=_sentence,
            metavar="TEXT",
            help="with --by user: what the picture shows instead, one sentence added to the prompt",
        )
        _drop(redraw)
        redraw.add_argument("--json", action="store_true", help="print JSON")
        keep = actions.add_parser(
            "keep",
            help="drop a fix or redraw that came out worse and point its takers at the original",
            description=(
                "For a fix or a redraw that came out worse than the request it replaced, take "
                "that request out of the plan file and point the requests that took it at the "
                "request just before it, the original, again. A taker that has a call stops it. "
                "The calls of the dropped request stay in the ledger and its files on disk. The "
                "plan file is replaced in place; check it with `falkit plan check` next. "
                "Nothing is sent to fal."
            ),
        )
        _plan_and_step(keep)
        relip = actions.add_parser(
            "relip",
            help="add a request that syncs a take's lips again to its voice, on the person's yes",
            description=(
                "For a take whose record decides relip (the person's yes, filed with `judge "
                "record --relip --by user`), add <root>-relip<n> right after it: "
                "fal-ai/sync-lipsync/v2/pro with video_url @ref:<take> and audio_url the take's "
                "voice input, and repairs naming the take. Requests that took the take and have "
                "no call are pointed at the relip; one that has a call stops it. A take that "
                "speaks in its own sound has no voice to sync to and is refused, and so is a "
                "relip that cannot be priced: its price follows the lengths of the take and the "
                "voice, which are not known before the call while they are outputs of other "
                "requests. The plan file is replaced in place; check it with `falkit plan "
                "check` next. Nothing is sent to fal."
            ),
        )
        _plan_and_step(relip)
        _which_file(relip)
        relip.add_argument("--json", action="store_true", help="print JSON")
        offer = actions.add_parser(
            "offer",
            help="price an insert and an extension of a flagged take, for the person to decide",
            description=(
                "For a take whose record decides flag, print an H3 Max insert (a new scene in "
                "place of a stretch of the take) and an H3 Max extension (a continuation after "
                "its end), each at the smallest of its sizes that fits the size the plan asks "
                "of the take, with its price. A repair none of whose sizes fits is offered only "
                "at the size the person accepts, given with --accept. Nothing is added to the "
                "plan, and nothing is sent to fal."
            ),
        )
        _plan_and_step(offer)
        _which_file(offer)
        offer.add_argument(
            "--accept",
            metavar="SIZE",
            help="a size such as 768p that the person accepts for a repair that fits no size",
        )
        offer.add_argument("--json", action="store_true", help="print JSON")
        pair = actions.add_parser(
            "pair",
            help="set the two takes of a joint side by side, or record the judge's answer to them",
            description=(
                "Print the sheet of one joint between two takes: the earlier take's frames at "
                "its out point and half a second before it, the later take's at its in point "
                "and half a second after it, what the plan says carries across, both takes' "
                "references and the numbered questions with the answer format. A side whose "
                "request was drawn again is shown by its newest redraw. Each take needs the "
                "scan its own `sheet` kept beside it; nothing is sent. With --answer, the "
                "answer is checked against that sheet and filed beside the take at fault as "
                "<file>.pair-<joint>.judge.json: the later take, or the earlier one when its "
                "own record holds a fault of the same kind. A critical or major fault flags "
                "the pair for the person while pair redraws are off."
            ),
        )
        pair.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json with the joint")
        pair.add_argument(
            "--join", required=True, type=call_id, metavar="ID", help="the id of the joint"
        )
        given = pair.add_mutually_exclusive_group()
        given.add_argument(
            "--frames",
            type=_path,
            metavar="DIR",
            help="a new folder for the frames; a temporary one when left out",
        )
        given.add_argument(
            "--answer", type=_path, metavar="FILE", help="record the judge's answer, as JSON"
        )
        pair.add_argument(
            FLAG,
            type=_reason,
            metavar="REASON",
            help=(
                "with --answer, replace the record of the joint beside that take, such as one "
                "made for a take since drawn again: the earlier record is kept beside it as "
                "<file>.pair-<joint>.judge.superseded-<n>.json"
            ),
        )
        pair.add_argument("--json", action="store_true", help="print JSON")
        pick = actions.add_parser(
            "pick",
            help="set two passed takes of a key shot out in both orders, decide the two answers",
            description=(
                "Write two pick sheets for the key request of a shot: its two passed takes, "
                "the earlier try first in one and the later try first in the other, each with "
                "its contact sheets and large frames drawn from the scan its own `sheet` kept "
                "beside it, the shot's key and prompt, and the question. Each sheet goes to its "
                "own take-pick agent. A request with more than two passed takes needs the two "
                "named with --attempts. Nothing is sent. With --answer twice, the two answers "
                "are checked against their sheets and decided: the pick holds only when both "
                "orders name the same take, else it is either and the kept take stays. The "
                "outcome goes into the ledger as offered; --apply --by user makes an offered "
                "pick the kept take, on the user's word only."
            ),
        )
        pick.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json with the shot")
        pick.add_argument(
            "--shot", required=True, type=call_id, metavar="ID", help="the id of the key shot"
        )
        pick.add_argument(
            "--attempts",
            type=_two_tries,
            default=(),
            metavar="N,M",
            help="the two passed tries to set out; needed when there are more than two",
        )
        picked = pick.add_mutually_exclusive_group()
        picked.add_argument(
            "--frames",
            type=_path,
            metavar="DIR",
            help="a new folder for the sheets and pictures; a temporary one when left out",
        )
        picked.add_argument(
            "--answer",
            type=_path,
            action="append",
            metavar="FILE",
            help="a take-pick agent's answer, as JSON; given once for each of the two sheets",
        )
        picked.add_argument(
            "--apply",
            action="store_true",
            help="make the offered pick the kept take; needs --by user",
        )
        pick.add_argument("--by", choices=REVIEWERS, help="who said yes to --apply")
        pick.add_argument("--json", action="store_true", help="print the sheets as JSON")
        status = actions.add_parser(
            "status",
            help="list each fetched picture and take of a plan as judged current, stale or missing",
            description=(
                "List every fetched try of the plan's picture and take requests by the sha256 "
                "of its file: current when the record beside it answered the sheet today's "
                "questions make, stale when it answered other questions or a take's record has "
                "no scan, missing when there is no record for those bytes or the file cannot "
                "be read. A take's sheet is rebuilt from the scan kept beside it, so nothing is "
                "decoded, written or sent."
            ),
        )
        status.add_argument(
            "plan", type=Path, metavar="PLAN", help="the plan.json whose fetched files are listed"
        )
        status.add_argument("--json", action="store_true", help="print JSON")
        ingest = actions.add_parser(
            "ingest",
            help="file a judge agent's final message as its sheet's answer, name the next wave",
            description=(
                "Read the final message of each judge agent (a file, or - for what is piped "
                "in), take the JSON answer out of it (a fenced block or bare, prose around it "
                "is dropped) and file it as <name>.answer.json beside the sheet <name>.txt of "
                "the backfill folder whose sheet code the answer names. Then list the sheets "
                "still without an answer, the first --wave of them as the next to send out, "
                "since a session runs about 20 sub-agents at once. The answer is not checked "
                "here; `record` checks it. Nothing is sent."
            ),
        )
        ingest.add_argument(
            "folder", type=_path, metavar="FOLDER", help="the folder `backfill` wrote its sheets to"
        )
        ingest.add_argument(
            "outputs", nargs="*", metavar="OUTPUT", help="an agent's final message: a file or -"
        )
        ingest.add_argument(
            "--wave",
            type=_wave_size,
            default=WAVE,
            metavar="N",
            help=f"sheets to send out at once (default {WAVE}, under the session's agent limit)",
        )
        ingest.add_argument(
            "--replace", action="store_true", help="file over an answer the slot already holds"
        )
        ingest.add_argument("--json", action="store_true", help="print JSON")
        backfill = actions.add_parser(
            "backfill",
            help="write a sheet for each chosen picture and take whose record is not current",
            description=(
                "For the chosen try of each picture and take request whose judge record is "
                "missing or stale (see `status`), write the sheet `sheet` would print into a new "
                "folder, as <step>-t<n>.txt, with a take's pictures in <step>-t<n>/, and print "
                "the `record` line that files the judge's answer; a record already beside the "
                "file is replaced through --supersede. A take is scanned on the way and its scan "
                "kept beside it, as `sheet` does. Nothing is sent and nothing is recorded."
            ),
        )
        backfill.add_argument(
            "plan", type=Path, metavar="PLAN", help="the plan.json whose chosen files are judged"
        )
        backfill.add_argument(
            "--into",
            type=_path,
            metavar="DIR",
            help="a new folder for the sheets and pictures; a temporary one when left out",
        )
        backfill.add_argument("--json", action="store_true", help="print JSON")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            return self._run(args, out, err)
        except Refusal as error:
            LOG.warning("judge %s refused: %s", args.judge_command, error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        except ToolMissingError as error:
            LOG.warning("judge %s needs a tool: %s", args.judge_command, error)
            return refuse(PROG, err, error, EXIT_SETUP)

    def _pick(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        answers = tuple(args.answer or ())
        if args.by is not None and not args.apply:
            raise Refusal("--by names who said yes to --apply; add --apply or leave it out")
        if (answers or args.apply) and (args.attempts or args.json):
            raise Refusal("--attempts and --json are for writing the sheets")
        picked = PickOptions(
            args.plan,
            args.shot,
            args.attempts,
            args.frames,
            args.json,
            answers,
            args.apply,
            args.by,
        )
        if picked.apply:
            return run_pick_apply(self._sources, picked, out, err)
        if picked.answers:
            return run_pick_answer(self._sources, picked, out, err)
        return run_pick_sheet(self._sources, self._journal, picked, out)

    def _run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.judge_command == "scan":
            return run_scan(self._sources.runner(), ScanOptions(args.file, args.json), out)
        if args.judge_command == "status":
            judged = judge_plan(self._sources, args.plan, self._journal)
            out.write(to_json(judged.as_document()) if args.json else judged.as_text())
            return EXIT_OK
        if args.judge_command == "backfill":
            asked = BackfillOptions(args.plan, args.into, args.json)
            return run_backfill(self._sources, self._journal, asked, out)
        if args.judge_command == "ingest":
            taken = IngestOptions(
                args.folder, tuple(args.outputs), args.wave, args.replace, args.json
            )
            return run_ingest(taken, self._stdin, out)
        if args.judge_command == "pair":
            paired = PairOptions(
                args.plan, args.join, args.frames, args.json, args.answer, args.supersede
            )
            if paired.answer is not None:
                return run_pair_answer(self._sources, self._journal, paired, out, err)
            return run_pair_sheet(self._sources, self._journal, paired, out)
        if args.judge_command == "pick":
            return self._pick(args, out, err)
        ctx = load_context(self._sources, args.plan, args.step, self._journal)
        if getattr(args, "max", None) is not None:
            ctx = replace(ctx, redraw_limit=args.max)
        if args.judge_command == "keep":
            return run_keep(ctx, out)
        which = FileChoice(args.attempt, args.file)
        if args.judge_command == "fix":
            dropped = frozenset(args.drop)
            fixing = FixOptions(args.answer, which, args.sentence, args.by, dropped)
            return run_fix(ctx, fixing, out)
        if args.judge_command == "redraw":
            again = RedrawOptions(
                args.answer, args.json, which, args.sentence, args.by, frozenset(args.drop)
            )
            return run_redraw(ctx, again, out)
        if args.judge_command == "relip":
            return run_relip(ctx, RelipOptions(args.json, which), out)
        if args.judge_command == "offer":
            return run_offer(ctx, OfferOptions(args.json, args.accept, which), out)
        if args.judge_command == "sheet":
            shown = SheetOptions(which, args.frames, args.json, args.held_from)
            return run_sheet(ctx, shown, out, err)
        if args.by == "user" and not args.relip:
            raise Refusal("--by user names who said yes to --relip; add --relip or leave it out")
        relip_by = (args.by or "agent") if args.relip else None
        options = RecordOptions(
            which, args.answer, self._journal, args.supersede, relip_by, args.window_answer
        )
        return run_record(ctx, options, out, err)
