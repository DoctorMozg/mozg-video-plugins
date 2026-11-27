"""Which fetched pictures and takes have a current judge record: current, stale or missing, or
prefiltered where the prefilter's fail keeps the judge away; and which joints between two passed
takes have a pair record."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, get_args

from falkit.command import PROG
from falkit.estimate_render import JsonObject
from falkit.fetch_attempt import attempt_of
from falkit.journal_calls import join
from falkit.journal_rows import Row
from falkit.journal_store import JournalFactory
from falkit.judge_actions import FileChoice, file_of, recorded_sheet
from falkit.judge_chain import superseded_roots
from falkit.judge_context import JudgeContext
from falkit.judge_files import JudgedFile
from falkit.judge_pair_record import pair_record_path
from falkit.judge_pairs import TakePair, pairs_of
from falkit.judge_prefilter import CODES as PREFILTER_CODES
from falkit.judge_prefilter import check_path
from falkit.judge_record import filed_record
from falkit.judge_sent import SentCalls
from falkit.ledger_cli_write import Refusal
from falkit.ledger_entry import Entry
from falkit.plan_inspect import inspect_plan, status_of
from falkit.plan_sources import PlanSources
from falkit.plan_status import StepStatus
from falkit.qc_record import QcRecord, file_qc, journal_rows
from falkit.review_journal import Judgement, journal_verdict
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted, shell_word

LOG = logging.getLogger(__name__)

JudgeState = Literal["current", "stale", "missing", "prefiltered"]
JUDGE_STATES: Final[tuple[JudgeState, ...]] = get_args(JudgeState)
_JUDGED_KINDS = ("image", "video")
_FETCHED = ("fetched", "verified")
NOT_JUDGED: Final = "no record beside it"
NO_SHEET: Final = "its record names no sheet"
NO_SCAN: Final = "its record was made without a scan of the take"
OTHER_SHEET: Final = "its record answered other questions than the sheet asks today"
PREFILTERED: Final = "the prefilter fails it, so no judge is asked until the user's pass clears it"
# The tag on a pass of the user that accepts a file with no current judge record.
UNJUDGED_TAG: Final = "unjudged"
PairState = Literal["current", "missing", "waiting"]
PAIR_STATES: Final[tuple[PairState, ...]] = get_args(PairState)
NO_PAIR_RECORD: Final = "no pair record beside either take"
OTHER_TAKES: Final = "its pair record was made for other takes"


@dataclass(frozen=True)
class FileJudgement:
    """How the judge stands on one fetched try of a request; `why` says what is not current."""

    step_id: str
    attempt: int
    chosen: bool
    state: JudgeState
    file: Path | None = None
    sha256: str | None = None
    why: str | None = None
    # The call that fetched the file; None where the file could not be found.
    entry: Entry | None = None

    def __post_init__(self) -> None:
        if self.state not in JUDGE_STATES:
            raise ValueError(
                f"state must be one of {', '.join(JUDGE_STATES)}, got {quoted(self.state)}"
            )
        if (self.state == "current") != (self.why is None):
            raise ValueError("only a current record goes without a why, and it never has one")

    @property
    def current(self) -> bool:
        return self.state == "current"

    def as_document(self) -> JsonObject:
        return {
            "step_id": self.step_id,
            "attempt": self.attempt,
            "chosen": self.chosen,
            "state": self.state,
            "file": None if self.file is None else str(self.file),
            "sha256": self.sha256,
            "why": self.why,
            "call": None if self.entry is None else self.entry.tool_use_id,
        }

    def as_line(self) -> str:
        label = f"{self.step_id} t{self.attempt}" + (" (chosen)" if self.chosen else "")
        name = "" if self.file is None else f"  {self.file.name}"
        why = "" if self.why is None else f": {self.why}"
        return f"  {label}  {self.state}{name}{why}"


@dataclass(frozen=True)
class StepJudgement:
    """The judge's standing on the fetched tries of one request, and the context read for it."""

    ctx: JudgeContext
    files: tuple[FileJudgement, ...]

    @property
    def unjudged(self) -> tuple[FileJudgement, ...]:
        """The chosen try, the one the cut takes, while it has no current record and the judge
        may look at it."""
        return tuple(
            each
            for each in self.files
            if each.chosen and not each.current and each.state != "prefiltered"
        )

    @property
    def blocked(self) -> tuple[FileJudgement, ...]:
        """The chosen try while a prefilter fail holds it for the user."""
        return tuple(each for each in self.files if each.chosen and each.state == "prefiltered")


@dataclass(frozen=True)
class PairJudgement:
    """How the pair judge stands on one joint: waiting until both chosen takes passed their own
    judge, then current with a pair record of those two takes, or missing."""

    joint: str
    kind: str
    state: PairState
    earlier: FileJudgement | None = None
    later: FileJudgement | None = None
    record: Path | None = None
    why: str | None = None
    # The chosen take whose own judge has not passed yet, for a joint that waits on it.
    waits_on: FileJudgement | None = None

    def __post_init__(self) -> None:
        if self.state not in PAIR_STATES:
            raise ValueError(
                f"state must be one of {', '.join(PAIR_STATES)}, got {quoted(self.state)}"
            )
        if (self.state == "current") != (self.why is None):
            raise ValueError("only a current pair goes without a why, and it never has one")
        if self.state != "waiting" and (self.earlier is None or self.later is None):
            raise ValueError(f"a {self.state} pair needs both chosen takes")

    @property
    def sides(self) -> tuple[FileJudgement, ...]:
        return tuple(each for each in (self.earlier, self.later) if each is not None)

    def as_document(self) -> JsonObject:
        return {
            "joint": self.joint,
            "kind": self.kind,
            "state": self.state,
            "earlier": None if self.earlier is None else self.earlier.as_document(),
            "later": None if self.later is None else self.later.as_document(),
            "record": None if self.record is None else str(self.record),
            "why": self.why,
        }

    def as_line(self) -> str:
        takes = " > ".join(f"{each.step_id} t{each.attempt}" for each in self.sides)
        label = f"{self.joint} ({self.kind})" + (f" {takes}" if takes else "")
        why = "" if self.why is None else f": {self.why}"
        return f"  {label}  {self.state}{why}"


@dataclass(frozen=True)
class PlanJudgement:
    """How the judge stands on every fetched try of a plan, in the order of its requests, and on
    each joint of its takes."""

    plan_id: str
    steps: tuple[StepJudgement, ...]
    pairs: tuple[PairJudgement, ...] = ()

    @property
    def files(self) -> tuple[FileJudgement, ...]:
        return tuple(each for step in self.steps for each in step.files)

    @property
    def unjudged(self) -> tuple[FileJudgement, ...]:
        return tuple(each for step in self.steps for each in step.unjudged)

    @property
    def blocked(self) -> tuple[FileJudgement, ...]:
        return tuple(each for step in self.steps for each in step.blocked)

    def count(self, state: JudgeState) -> int:
        return sum(1 for each in self.files if each.state == state)

    def count_pairs(self, state: PairState) -> int:
        return sum(1 for each in self.pairs if each.state == state)

    def as_document(self) -> JsonObject:
        return {
            "plan_id": self.plan_id,
            "counts": {state: self.count(state) for state in JUDGE_STATES},
            "files": [each.as_document() for each in self.files],
            "pair_counts": {state: self.count_pairs(state) for state in PAIR_STATES},
            "pairs": [each.as_document() for each in self.pairs],
        }

    def as_text(self) -> str:
        tally = ", ".join(f"{self.count(state)} {state}" for state in JUDGE_STATES)
        lines = [f"judge status of {self.plan_id}: {tally} of {len(self.files)} fetched file(s)"]
        lines.extend(each.as_line() for each in self.files)
        if self.pairs:
            joints = ", ".join(f"{self.count_pairs(state)} {state}" for state in PAIR_STATES)
            lines.append(f"joints: {joints} of {len(self.pairs)}")
            lines.extend(each.as_line() for each in self.pairs)
        return "\n".join(lines) + "\n"


def _waivers(rows: Iterable[Row]) -> list[Row]:
    # Only a verdict row holds these fields; the journal refuses them on any other kind.
    return [
        row
        for row in rows
        if row.fields.get("by") == "user"
        and row.fields.get("verdict") == "pass"
        and UNJUDGED_TAG in _tags(row)
    ]


def waived_files(rows: Iterable[Row]) -> frozenset[str]:
    """The bytes the user accepted with no current judge record: a pass of theirs tagged so."""
    # One that names a joint accepts that joint unjudged, not the file.
    return frozenset(
        str(row.fields["file_sha256"]) for row in _waivers(rows) if "join" not in row.fields
    )


def waived_pairs(rows: Iterable[Row]) -> frozenset[tuple[str, str]]:
    """The joint and the bytes of each take the user accepted at it without the pair judge."""
    return frozenset(
        (str(row.fields["join"]), str(row.fields["file_sha256"]))
        for row in _waivers(rows)
        if "join" in row.fields
    )


def lacking_pairs(judged: PlanJudgement, waived: Set[tuple[str, str]]) -> tuple[PairJudgement, ...]:
    """The joints between two passed takes with no pair record and no waiver of the user for
    both of those takes."""
    return tuple(
        each
        for each in judged.pairs
        if each.state == "missing"
        and not all((each.joint, side.sha256) in waived for side in each.sides)
    )


def waiting_on_stale(judged: PlanJudgement) -> tuple[PairJudgement, ...]:
    """The joints that wait for a take whose judge record is not current, so the judge's answer
    on that take makes them due."""
    return tuple(
        each
        for each in judged.pairs
        if each.state == "waiting" and each.waits_on is not None and not each.waits_on.current
    )


def unpaired_text(path: Path, missing: Sequence[PairJudgement]) -> str:
    """Why the plan is not done for its joints, each on a line, and the two ways on."""
    plan = shell_word(str(path))
    lines = [
        f"{PROG}: every request is verified, but {len(missing)} joint(s) between two passed takes "
        "have no pair record, so the plan is not done:",
        *(each.as_line() for each in missing),
        f"{PROG}: `falkit judge backfill {plan}` writes their sheets for the pair judge; only the "
        f"user may accept them unjudged, with `falkit plan next {plan} --accept-unjudged REASON`",
    ]
    return "\n".join(lines) + "\n"


def prefiltered_text(blocked: Sequence[FileJudgement]) -> str:
    """Why the plan is not done for takes the prefilter failed, and who may go on."""
    lines = [
        f"{PROG}: every request is verified, but {len(blocked)} chosen take(s) failed the "
        "prefilter and wait for the user, so the plan is not done:",
        *(each.as_line() for each in blocked),
        f"{PROG}: only the user's pass clears a fail (`falkit review --file FILE --verdict pass "
        "--by user --code CODE --reason TEXT`), and the judge looks after it; a redo is a retake",
    ]
    return "\n".join(lines) + "\n"


def _tags(row: Row) -> tuple[str, ...]:
    tags = row.fields.get("tags")
    return tuple(str(tag) for tag in tags) if isinstance(tags, list) else ()


def lacking(judged: PlanJudgement, waived: Set[str]) -> tuple[FileJudgement, ...]:
    """The chosen files the cut would take with no current record and no waiver of the user."""
    return tuple(each for each in judged.unjudged if each.sha256 not in waived)


def waivable(judgement: FileJudgement) -> bool:
    """A file can be accepted unjudged only as the bytes its call fetched, still in place."""
    return _fetched(judgement) is not None


def _fetched(judgement: FileJudgement) -> tuple[Entry, Path, str] | None:
    entry, file, sha256 = judgement.entry, judgement.file, judgement.sha256
    return None if entry is None or file is None or sha256 is None else (entry, file, sha256)


def accept_unjudged(
    journal: JournalFactory, files: Sequence[FileJudgement], reason: str, joint: str | None = None
) -> tuple[str, ...]:
    """Files a pass of the user tagged unjudged for each file, naming the joint it accepts if
    any; the faults of rows not written."""
    if not reason.strip():
        raise ValueError("the user's acceptance needs a reason: say why the judge is skipped")
    faults: list[str] = []
    for each in files:
        fetched = _fetched(each)
        if fetched is None:
            raise ValueError(f"{each.step_id} t{each.attempt} has no fetched file to accept")
        entry, file, sha256 = fetched
        verdict = Judgement(
            entry, "pass", sha256, file.name, "user", reason, (UNJUDGED_TAG,), join=joint
        )
        fault = journal_verdict(journal, verdict)
        if fault is not None:
            faults.append(f"{file.name}: {fault}")
    LOG.info("the user accepted %d file(s) unjudged, %d not filed", len(files), len(faults))
    return tuple(faults)


def judge_plan(sources: PlanSources, path: Path, journal: JournalFactory) -> PlanJudgement:
    """The plan read once, then every fetched try of each picture and take request looked up."""
    what = inspect_plan(path, sources)
    plan = what.review.plan
    if plan is None:
        LOG.warning("plan %s does not read: %d fault(s)", path, len(what.review.problems))
        raise Refusal(f"the plan {path} does not fit the contract; `falkit plan check` lists why")
    status, calls = status_of(what, sources), SentCalls(journal)
    rows, note = journal_rows(journal)
    if note is not None:
        LOG.warning("no joint is due and no prefilter fail is cleared while %s", note)
    found: list[StepJudgement] = []
    drawn_again = superseded_roots(status, rows)
    for item in status.steps:
        if item.step.kind in _JUDGED_KINDS:
            ctx = JudgeContext(path, what, plan, item.step, status, sources, calls)
            chosen, tries = _tries(item)
            if item.step.id in drawn_again:
                chosen = None
            files = tuple(_judgement(ctx, number, number == chosen, rows) for number in tries)
            found.append(StepJudgement(ctx, files))
    chosen_files = {each.step_id: each for step in found for each in step.files if each.chosen}
    passed = _passed(rows)
    pairs = tuple(_pair_judgement(pair, chosen_files, passed) for pair in pairs_of(plan))
    judged = PlanJudgement(plan.plan_id, tuple(found), pairs)
    LOG.info(
        "judge status of %s: %s",
        plan.plan_id,
        ", ".join(f"{judged.count(state)} {state}" for state in JUDGE_STATES),
    )
    return judged


def _tries(item: StepStatus) -> tuple[int | None, list[int]]:
    """The number of the chosen take, and the numbers of the fetched tries, each once."""
    numbered = [(attempt_of(item.step.id, take.entry, item.entries), take) for take in item.takes]
    numbers = sorted({n for n, take in numbered if take.entry.state in _FETCHED})
    chosen = next((n for n, take in numbered if take is item.chosen), None)
    return chosen, numbers


def _judgement(ctx: JudgeContext, number: int, chosen: bool, rows: Sequence[Row]) -> FileJudgement:
    step_id = ctx.step.id
    try:
        judged = file_of(ctx, FileChoice(number, None))
    except Refusal as error:
        # A try whose file is gone or changed cannot be judged as it is, so nothing is current.
        return FileJudgement(step_id, number, chosen, "missing", why=str(error))
    holding = _prefilter_holds(judged, rows)
    state, why = (
        ("prefiltered", f"{PREFILTERED}: {holding}") if holding else standing_of(ctx, judged)
    )
    return FileJudgement(
        step_id, number, chosen, state, judged.path, judged.sha256, why, judged.entry
    )


def standing_of(ctx: JudgeContext, judged: JudgedFile) -> tuple[JudgeState, str | None]:
    """Current when the record beside the file answered the sheet that today's questions make."""
    try:
        filed = filed_record(judged.path, judged.sha256)
    except Refusal as error:
        return "missing", str(error)
    if filed is None:
        return "missing", NOT_JUDGED
    if filed.sheet is None:
        return "stale", NO_SHEET
    if judged.kind == "video" and not filed.scanned:
        return "stale", NO_SCAN
    try:
        today = recorded_sheet(ctx, judged).fingerprint
    except Refusal as error:
        # The sheet of a take is built from its kept scan; without it nothing can be compared.
        return "stale", f"today's sheet cannot be built: {error}"
    return ("current", None) if today == filed.sheet else ("stale", OTHER_SHEET)


def _prefilter_holds(judged: JudgedFile, rows: Sequence[Row]) -> str:
    """The prefilter's fails that still hold the take, with what became of each; empty where
    none does, so the judge may look."""
    if judged.kind != "video" or not check_path(judged.path).exists():
        return ""
    held: list[QcRecord] = [
        record
        for record in file_qc(judged.path, judged.sha256, rows).records
        if record.code in PREFILTER_CODES and record.holds
    ]
    return ", ".join(f"{record.code} {record.disposition}" for record in held)


def _passed(rows: Sequence[Row]) -> Callable[[FileJudgement], bool]:
    """A take passed its own judge when its record is current and its call's latest word is a
    pass; a journal that cannot be read passes nothing, so no joint is due."""
    # A row that names a joint is a word on the pair, not on the take.
    own = [row for row in rows if "join" not in row.fields]
    standing = {call.call: call.standing() for call in join(own)}

    def passed(file: FileJudgement) -> bool:
        return (
            file.current
            and file.entry is not None
            and standing.get(file.entry.tool_use_id) == "pass"
        )

    return passed


def _pair_judgement(
    pair: TakePair,
    chosen: Mapping[str, FileJudgement],
    passed: Callable[[FileJudgement], bool],
) -> PairJudgement:
    sides: list[FileJudgement] = []
    for side in (pair.earlier.current, pair.later.current):
        file = chosen.get(side.id)
        if file is None:
            return PairJudgement(pair.id, pair.kind, "waiting", why=f"{side.id} has no take yet")
        if not passed(file):
            waits = f"{side.id} t{file.attempt} has not passed its own judge"
            return PairJudgement(pair.id, pair.kind, "waiting", why=waits, waits_on=file)
        sides.append(file)
    earlier, later = sides
    record, why = _pair_record(pair.id, earlier, later)
    state: PairState = "current" if why is None else "missing"
    return PairJudgement(pair.id, pair.kind, state, earlier, later, record, why)


def _pair_record(
    joint: str, earlier: FileJudgement, later: FileJudgement
) -> tuple[Path | None, str | None]:
    """The pair record of these two takes, beside whichever it was kept by, or why there is none."""
    why = NO_PAIR_RECORD
    for file in (later.file, earlier.file):
        path = None if file is None else pair_record_path(file, joint)
        if path is None or not path.exists():
            continue
        try:
            document = read_json_file(path, "the pair record")
        except StrictJsonError as error:
            why = f"{path.name} cannot be read: {error}"
            continue
        if (
            _side_sha(document, "earlier") == earlier.sha256
            and _side_sha(document, "later") == later.sha256
        ):
            return path, None
        why = OTHER_TAKES
    return None, why


def _side_sha(document: object, side: str) -> object:
    body = document.get(side) if isinstance(document, dict) else None
    return body.get("sha256") if isinstance(body, dict) else None
