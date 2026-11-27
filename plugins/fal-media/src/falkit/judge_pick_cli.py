"""`falkit judge pick`: two passed takes of a key request set out in both orders, for a pick
agent to answer one order at a time; the two answers decided and offered, and an offered pick
applied on the user's word."""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.fetch_attempt import attempt_of
from falkit.fetch_process import ProcessRunner, require_tools
from falkit.journal_store import JournalFactory
from falkit.judge_contact import prepare_folder, render_contact
from falkit.judge_files import find_file
from falkit.judge_layout import plan_layout
from falkit.judge_motion_file import read_motion
from falkit.judge_pick import PickAnswer, PickVerdict, SetOut, check_pick_answer, decide_pick
from falkit.judge_pick_sheet import (
    ORDERS,
    PickSheet,
    PickTake,
    pick_sheet_document,
    pick_sheet_text,
    pick_sheets,
    sheet_code,
)
from falkit.judge_sent import SentCalls
from falkit.ledger import LedgerSession
from falkit.ledger_cli_write import Refusal, write_row
from falkit.ledger_entry import Entry
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.plan_inspect import inspect_plan, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus, StepStatus
from falkit.report_json import to_json
from falkit.strict_json import read_json_file
from falkit.text import one_line, quoted, shell_word
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

_FETCHED = ("fetched", "verified")


@dataclass(frozen=True)
class PickOptions:
    plan: Path
    shot: str
    # The two tries to set out when the request has more than two passed takes.
    attempts: tuple[int, ...] = ()
    # A new folder for the sheets and pictures; a temporary one when None.
    frames_folder: Path | None = None
    as_json: bool = False
    # The pick agent's answers, one for each sheet; given, they are decided instead.
    answers: tuple[Path, ...] = ()
    # Apply the offered pick; only `by` the user.
    apply: bool = False
    by: str | None = None


@dataclass(frozen=True)
class PassedTake:
    """A fetched take of the request whose file was passed, by its try number."""

    attempt: int
    entry: Entry
    sha256: str


def key_request(plan: Plan, shot: str) -> Step:
    """The one key request of the shot; a pick is made between takes of one request."""
    found = [step for step in plan.steps if step.key is not None and step.links.shot_id == shot]
    if len(found) == 1:
        return found[0]
    if found:
        ids = ", ".join(step.id for step in found)
        raise Refusal(f"shot {shot} has {len(found)} key requests ({ids}); a pick needs one")
    shots = sorted({s.links.shot_id for s in plan.steps if s.key and s.links.shot_id})
    raise Refusal(
        f"plan {plan.plan_id} has no key request of shot {quoted(shot)}; "
        f"its key shots: {', '.join(shots) or 'none'}"
    )


def _file_sha(entry: Entry) -> str | None:
    digests = [record.get("sha256") for record in entry.files]
    found = [digest for digest in digests if isinstance(digest, str) and is_sha256(digest)]
    return found[0] if len(found) == 1 else None


def passed_takes(item: StepStatus) -> tuple[PassedTake, ...]:
    """The fetched takes whose one file the agent or the user passed, in the order of their tries;
    a retake that stands in for a failed candidate is among them."""
    found = []
    for take in item.takes:
        entry = take.entry
        digest = _file_sha(entry)
        review = None if digest is None else entry.review_of(digest)
        if entry.state not in _FETCHED or digest is None or review is None:
            continue
        if review.verdict == "pass":
            found.append(PassedTake(attempt_of(item.step.id, entry, item.entries), entry, digest))
    return tuple(sorted(found, key=lambda each: each.attempt))


def _tries(passed: tuple[PassedTake, ...]) -> str:
    return ", ".join(str(each.attempt) for each in passed) or "none"


def chosen_pair(
    step_id: str, passed: tuple[PassedTake, ...], asked: tuple[int, ...]
) -> tuple[PassedTake, PassedTake]:
    """The two takes to set out: the two passed ones, or the two tries asked for."""
    if asked:
        if len(set(asked)) != 2 or len(asked) != 2:
            raise Refusal(f"--attempts names two different tries, such as 1,3; got {quoted(asked)}")
        by_try = {each.attempt: each for each in passed}
        missing = [number for number in asked if number not in by_try]
        if missing:
            raise Refusal(
                f"try {missing[0]} of {step_id} is no passed take; its passed tries: "
                f"{_tries(passed)}"
            )
        first, second = sorted(asked)
        return by_try[first], by_try[second]
    if len(passed) < 2:
        raise Refusal(
            f"{step_id} has {len(passed)} passed take(s) (tries {_tries(passed)}); a pick needs "
            "two: judge each candidate and record the verdict with `falkit review` first"
        )
    if len(passed) > 2:
        raise Refusal(
            f"{step_id} has {len(passed)} passed takes (tries {_tries(passed)}); name the two "
            "to set out with --attempts, such as --attempts 1,2"
        )
    return passed[0], passed[1]


def load_pick(sources: PlanSources, path: Path, shot: str) -> tuple[PlanStatus, StepStatus]:
    what = inspect_plan(path, sources)
    plan = what.review.plan
    if plan is None:
        LOG.warning("plan %s does not read: %d fault(s)", path, len(what.review.problems))
        raise Refusal(f"the plan {path} does not fit the contract; `falkit plan check` lists why")
    status = status_of(what, sources)
    step = key_request(plan, shot)
    item = status.status_of(step.id)
    if item is None:
        raise Refusal(f"the plan has no status for {step.id}")
    return status, item


def _drawn(
    status: PlanStatus,
    item: StepStatus,
    passed: PassedTake,
    folder: Path,
    runner: ProcessRunner,
    calls: SentCalls,
) -> PickTake:
    """The take's file as the ledger recorded it, and its pictures from the scan kept beside it."""
    judged = find_file(status, item.step.id, runner, passed.attempt, calls=calls)
    if judged.sha256 != passed.sha256:
        raise Refusal(f"{judged.path.name} is not the file that passed; judge it again first")
    scan = read_motion(judged.path, judged.sha256)
    # Named by the bytes, so a folder name tells no try apart from another.
    place = folder / f"take-{judged.sha256[:12]}"
    place.mkdir()
    return PickTake(judged, render_contact(judged.path, plan_layout(scan), place, runner))


@dataclass(frozen=True)
class WrittenSheet:
    sheet: PickSheet
    path: Path


def _report_text(options: PickOptions, written: tuple[WrittenSheet, ...], folder: Path) -> str:
    sheet = written[0].sheet
    step = sheet.step
    lines = [
        f"pick sheets of shot {one_line(sheet.shot)} (request {step.id}, key {step.key}), plan "
        f"{sheet.plan_id}: tries {sheet.first.judged.attempt} and {sheet.second.judged.attempt}",
        *(
            f"  sheet {each.sheet.order} (try {each.sheet.first.judged.attempt} first): "
            f"{each.path}  code {each.sheet.code}"
            for each in written
        ),
        f"pictures: {folder}",
        "next: give each sheet to its own take-pick agent, one call for each sheet, then file "
        "both answers:",
        f"  falkit judge pick {shell_word(str(options.plan))} --shot {shell_word(options.shot)} "
        "--answer FILE --answer FILE",
    ]
    LOG.debug("pick sheets of %s written for %s", step.id, options.plan)
    return "\n".join(lines) + "\n"


def run_pick_sheet(
    sources: PlanSources, journal: JournalFactory, options: PickOptions, out: TextIO
) -> int:
    status, item = load_pick(sources, options.plan, options.shot)
    pair = chosen_pair(item.step.id, passed_takes(item), options.attempts)
    runner = sources.runner()
    require_tools(runner, ("ffmpeg",))
    folder = prepare_folder(options.frames_folder)
    calls = SentCalls(journal)
    takes = (
        _drawn(status, item, pair[0], folder, runner, calls),
        _drawn(status, item, pair[1], folder, runner, calls),
    )
    written = []
    for sheet in pick_sheets(status.plan.plan_id, item.step, takes):
        path = folder / f"pick-sheet-{sheet.order}.txt"
        path.write_text(pick_sheet_text(sheet), encoding="utf-8")
        written.append(WrittenSheet(sheet, path))
    LOG.info("pick sheets of %s in %s", item.step.id, folder)
    if options.as_json:
        sheets = [pick_sheet_document(each.sheet) | {"file": str(each.path)} for each in written]
        out.write(to_json({"folder": str(folder), "sheets": sheets}))
    else:
        out.write(_report_text(options, tuple(written), folder))
    return EXIT_OK


def set_outs(plan_id: str, step: Step, passed: tuple[PassedTake, ...]) -> dict[str, SetOut]:
    """Every sheet two of the passed takes can be set out on, by its code, so an answer is
    checked against the takes as they stand without drawing a picture."""
    found: dict[str, SetOut] = {}
    for earlier, later in itertools.combinations(passed, 2):
        for order, (first, second) in zip(
            ORDERS, ((earlier, later), (later, earlier)), strict=True
        ):
            takes = [(first.sha256, first.attempt), (second.sha256, second.attempt)]
            code = sheet_code(plan_id, step, order, takes)
            found[code] = SetOut(code, order, first.entry.tool_use_id, second.entry.tool_use_id)
    return found


def _answer_of(path: Path) -> PickAnswer:
    try:
        return check_pick_answer(read_json_file(path, "the pick agent's answer"))
    except (OSError, ValueError) as error:
        raise Refusal(f"the answer in {path.name} is refused: {error}") from error


def _try_of(item: StepStatus, call: str) -> int:
    entry = next(each for each in item.entries if each.tool_use_id == call)
    return attempt_of(item.step.id, entry, item.entries)


def _tries_text(item: StepStatus, calls: tuple[str, ...]) -> str:
    return " and ".join(f"try {_try_of(item, call)}" for call in calls)


def _verdict_lines(options: PickOptions, item: StepStatus, verdict: PickVerdict) -> list[str]:
    shot = one_line(options.shot)
    if verdict.take is None:
        return [
            f"no pick of shot {shot}: the two orders named no same take, so the kept take stays"
        ]
    picked = f"try {_try_of(item, verdict.take)}"
    if not verdict.both_orders:
        return [
            f"no pick of shot {shot}: {picked} was named in one order only, so the pick does not "
            "hold and the kept take stays"
        ]
    apply = f"falkit judge pick {shell_word(str(options.plan))} --shot {shell_word(options.shot)}"
    return [
        f"pick of shot {shot}: {picked} over {_tries_text(item, verdict.over)}, "
        "named in both orders",
        "offered: the kept take stays until the user says yes to the pick; on that word, "
        f"{apply} --apply --by user",
    ]


def run_pick_answer(sources: PlanSources, options: PickOptions, out: TextIO, err: TextIO) -> int:
    """Checks each answer against the sheet its code names, decides, and records the offer."""
    if len(options.answers) != len(ORDERS):
        raise Refusal("--answer is given twice: one answer for each of the two sheets")
    status, item = load_pick(sources, options.plan, options.shot)
    passed = passed_takes(item)
    known = set_outs(status.plan.plan_id, item.step, passed)
    answered = []
    for path in options.answers:
        answer = _answer_of(path)
        set_out = known.get(answer.sheet)
        if set_out is None:
            raise Refusal(
                f"sheet {quoted(answer.sheet)} in {path.name} is no pick sheet of shot "
                f"{options.shot} as its passed takes stand now; write the sheets again"
            )
        answered.append((set_out, answer))
    try:
        verdict = decide_pick(answered)
    except ValueError as error:
        raise Refusal(f"the answers are refused: {error}") from error
    shas = {each.entry.tool_use_id: each.sha256 for each in passed}
    codes = tuple(each.code for each, _ in sorted(answered, key=lambda pair: pair[0].order))
    pick = TakePick(
        status.plan.plan_id,
        item.step.id,
        codes,
        verdict.take,
        None if verdict.take is None else shas[verdict.take],
        verdict.over,
        verdict.both_orders,
        False,
        verdict.why,
        "agent",
    )
    lines = [*_verdict_lines(options, item, verdict), f"  why: {one_line(verdict.why)}"]
    return write_row(sources.ledger(), lambda session: _recorded(session, pick, lines), out, err)


def _recorded(session: LedgerSession, pick: TakePick, lines: list[str]) -> tuple[str, ...]:
    session.append("note", topic=PICK_TOPIC, **pick_fields(pick))
    LOG.info("pick of %s recorded: %s, both orders %s", pick.step_id, pick.take, pick.both_orders)
    return tuple(lines)


def run_pick_apply(sources: PlanSources, options: PickOptions, out: TextIO, err: TextIO) -> int:
    """Makes the offered pick the kept take, on the user's word only."""
    if options.by != "user":
        raise Refusal("only the user's word applies a pick: pass --by user once the user said yes")
    status, item = load_pick(sources, options.plan, options.shot)
    passed = {each.entry.tool_use_id: each for each in passed_takes(item)}

    def apply(session: LedgerSession) -> tuple[str, ...]:
        shot = one_line(options.shot)
        pick = session.state.picks_of(status.plan.plan_id).get(item.step.id)
        if pick is None:
            raise Refusal(f"no pick of shot {shot} is on record; file both answers first")
        if pick.applied:
            raise Refusal(f"the pick of shot {shot} is applied already")
        if not pick.holds or pick.take is None:
            raise Refusal(
                f"the last pick of shot {shot} did not hold in both orders, so there is nothing "
                "to apply and the kept take stays"
            )
        take = passed.get(pick.take)
        if take is None or take.sha256 != pick.sha256:
            raise Refusal(f"the picked take of shot {shot} is no passed take any more; pick again")
        session.append(
            "note", topic=PICK_TOPIC, **pick_fields(replace(pick, applied=True, by="user"))
        )
        LOG.info("pick of %s applied on the user's word: %s", pick.step_id, pick.take)
        return (
            f"pick applied on the user's word: try {take.attempt} is the kept take of shot {shot}, "
            f"over {_tries_text(item, pick.over)}",
        )

    return write_row(sources.ledger(), apply, out, err)
