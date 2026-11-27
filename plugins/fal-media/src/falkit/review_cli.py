"""The `falkit review` command: the verdict on a fetched file, once the agent has looked at it."""

from __future__ import annotations

import argparse
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.config import SHA_SHOWN
from falkit.cover_check import check_covered, cover_of, insert_step
from falkit.cover_span import Cover
from falkit.file_review import VERDICTS, Review, check_verdict
from falkit.fill_gap import fills_cover_s, fills_for, gap_of, gap_text, voice_over
from falkit.journal_calls import JournalCall, join
from falkit.journal_fields import DISPOSITIONS, DISPOSITIONS_OF, REVIEWERS
from falkit.journal_rows import Row
from falkit.journal_store import Journal, JournalFactory
from falkit.journal_tags import shipped_tags, tag_name
from falkit.judge_answer import seconds_text
from falkit.judge_context import load_context
from falkit.judge_files import find_file
from falkit.judge_record import record_path
from falkit.judge_scale import SCALE_PREFIX
from falkit.judge_supersede import superseded_path
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import call_id, words
from falkit.ledger_cli_write import Refusal, require_call, write_row
from falkit.ledger_entry import Entry
from falkit.ledger_file import LedgerStorageError
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.ledger_state import LedgerState
from falkit.media_files import sha256_of
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_sources import PlanSources
from falkit.qc_record import FileQc, QcRecord, file_qc
from falkit.review_chain import chain_step_ids
from falkit.review_journal import Judgement, check_codes, check_disposition, journal_verdict
from falkit.run_state import (
    CLASSES,
    HEAD_TRIM,
    Approval,
    StateFinder,
    project_state,
    read_approvals,
)
from falkit.text import quoted
from falkit.trim_window import kept_window
from falkit.usable_spans import check_chosen, parse_span, user_spans
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# The ids `falkit judge` gives a redraw or a fix of a request: `<root>-redraw2`, `<root>-fix1`.
_CHAIN_SUFFIX = re.compile(r"(-(redraw|fix)\d+)+$")

# A stretch the user keeps may end this far short of the end of the take it is kept to the end of.
END_TOLERANCE_S = 0.1
# Reads the hash of the bytes of a file; a test hands in its own so no file is needed.
FileDigest = Callable[[Path], str]
# The QC of the file with these bytes, read from the judge records beside the path.
Findings = Callable[[Path, str], FileQc]


@dataclass(frozen=True)
class FileVerdict:
    """The verdict on one file of one call; a redo says what is wrong, codes name the findings.
    With no call, the call is the one the ledger holds the file's bytes for."""

    call: str | None
    file: Path
    verdict: str
    reason: str | None = None
    by: str = "agent"
    disposition: str | None = None
    codes: tuple[str, ...] = ()
    # The stretches of a take the user keeps, in seconds of the file.
    usable: tuple[tuple[float, float], ...] = ()
    # The class of the user's standing approval this pass rests on, with the user's pass as `by`.
    standing: str | None = None
    # True where the user asked to keep the whole take, so the measured window is not applied.
    keep_whole: bool = False
    # Who set `usable`: a --use of the user or the agent, the measured window taken as the
    # default, or the whole take kept with --no-trim; bind lays only the user's at its length.
    usable_source: str = "user"
    # True where the user names this passed take the one the cut keeps for its request.
    keep: bool = False
    # The request of an insert that plays over the fault this pass leaves, and, once the pass is
    # written, the span of the take it covers.
    covered_by: str | None = None
    cover: Cover | None = None

    def __post_init__(self) -> None:
        if self.call is not None and (not isinstance(self.call, str) or not self.call.strip()):
            raise ValueError(
                f"call must be an id, or None to find it by the file, got {quoted(self.call)}"
            )
        check_verdict(self.verdict, self.reason)
        if self.by not in REVIEWERS:
            raise ValueError(f"by must be one of {', '.join(REVIEWERS)}, got {quoted(self.by)}")
        check_disposition(self.verdict, self.disposition)
        check_codes(self.codes)
        if self.usable and self.verdict != "pass":
            raise ValueError(
                "--use records the stretch a pass keeps of a take: give it with --verdict pass"
            )

        if self.keep and (self.verdict != "pass" or self.by != "user"):
            raise ValueError(
                "--keep names the take the user keeps for its request: give it with "
                "--verdict pass --by user"
            )
        if self.covered_by is not None and self.verdict != "pass":
            raise ValueError(
                "--covered-by keeps a take under an insert, which is a pass: "
                "give it with --verdict pass"
            )
        if self.standing is not None and len(self.usable) > 1:
            raise ValueError(
                "--standing passes a blocker with the one cut that removes it: give one --use, "
                "or none to cut at the measured window"
            )

    @property
    def settles(self) -> str:
        """What the verdict makes of the findings it covers."""
        return self.disposition or DISPOSITIONS_OF[self.verdict][0]


def qc_code(text: str) -> str:
    """The code of a finding: one word, or a scale tag as the judge prints it, names with spaces."""
    found = text.strip()
    if found.startswith(SCALE_PREFIX) and found != SCALE_PREFIX and "\n" not in found:
        return found
    if not found or any(char.isspace() for char in found):
        raise argparse.ArgumentTypeError(f"a code is one word, got {quoted(text)}")
    return found


def usable_span(text: str) -> tuple[float, float]:
    try:
        return parse_span(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _length_of(held: Mapping[str, object]) -> float | None:
    probe = held.get("probe")
    length = probe.get("duration_s") if isinstance(probe, Mapping) else None
    return float(length) if is_number(length) else None


def _check_usable(held: Mapping[str, object], verdict: FileVerdict) -> None:
    """The stretches lie inside the take the ledger measured, and apart from each other."""
    try:
        check_chosen(verdict.usable, _length_of(held), verdict.file.name)
    except ValueError as error:
        raise Refusal(str(error)) from error


def digest_of(path: Path) -> str:
    """The sha256 of the file that was looked at; a file that cannot be read has no verdict."""
    try:
        if not path.exists():
            raise ValueError(f"there is no file at {path}")
        if not path.is_file():
            raise ValueError(f"{path} is not a file")
        return sha256_of(path)[0]
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error.strerror or error}") from error


def _named(record: Mapping[str, object]) -> str:
    digest = record.get("sha256")
    shown = f" (sha256 {digest[:SHA_SHOWN]})" if isinstance(digest, str) else ""
    return f"{record.get('path')}{shown}"


def reviewed_call(state: LedgerState, verdict: FileVerdict, digest: str) -> Entry:
    """The call named; with none named, the one call of the ledger that fetched these bytes."""
    if verdict.call is not None:
        return require_call(state, verdict.call)
    holding = [
        entry
        for entry in state.entries.values()
        if any(record.get("sha256") == digest for record in entry.files)
    ]
    if not holding:
        raise Refusal(
            f"no call in the ledger fetched {verdict.file}: its sha256 begins "
            f"{digest[:SHA_SHOWN]}. A file that was cropped or converted is a new file, so the "
            "verdict goes to the one that was fetched"
        )
    if len(holding) > 1:
        named = ", ".join(entry.tool_use_id for entry in holding)
        raise Refusal(
            f"{len(holding)} calls fetched {verdict.file} ({named}): name the one the verdict "
            "is for"
        )
    LOG.info("%s: found by the sha256 of %s", holding[0].tool_use_id, verdict.file)
    return holding[0]


def with_measured_window(
    verdict: FileVerdict, beside: Path, digest: str, length: float | None
) -> FileVerdict:
    """The user's pass with the window `measure window` found, unless they gave their own stretch
    or asked to keep the whole take. A standing word cuts at the window's edge it names."""
    passing = verdict.verdict == "pass" and verdict.by == "user"
    if verdict.usable or not passing:
        return verdict
    window = kept_window(beside, digest)
    if verdict.keep_whole:
        if length is None:
            return verdict
        # Said in the verdict, as kept: with no stretch the export would fall back to the measured
        # window and cut what the user kept; bind fits the planned length inside the whole take.
        LOG.info("%s: the pass keeps the whole take, %.2f s", verdict.file.name, length)
        return replace(verdict, usable=((0.0, length),), usable_source="kept")
    if verdict.standing is not None:
        if window is None or length is None:
            raise Refusal(
                f"{verdict.standing} cuts at the measured window, and {verdict.file.name} has "
                "none: run `falkit measure window`, or give --use"
            )
        edge = (window[0], length) if verdict.standing == HEAD_TRIM else (0.0, window[1])
        return replace(verdict, usable=(edge,), usable_source="measure")
    if window is None or length is None:
        return verdict
    if window[0] <= END_TOLERANCE_S and window[1] >= length - END_TOLERANCE_S:
        return verdict
    LOG.info("%s: the pass keeps the measured window %s", verdict.file.name, window)
    return replace(verdict, usable=(window,), usable_source="measure")


def _held_file(entry: Entry, digest: str, given: Path) -> Mapping[str, object]:
    """The file of the call with these bytes; the refusal says if the call has no files at all."""
    if not entry.files:
        raise Refusal(
            f"{entry.tool_use_id} has no recorded file yet (it is {entry.state}): "
            f"run `falkit fetch {entry.tool_use_id} --out DIR` first"
        )
    for record in entry.files:
        if record.get("sha256") == digest:
            return record
    held = ", ".join(_named(record) for record in entry.files)
    raise Refusal(
        f"{given} is not a file that {entry.tool_use_id} fetched: its sha256 begins "
        f"{digest[:SHA_SHOWN]}, and the call holds {held}. A file that was cropped or converted "
        "is a new file, so the verdict goes to the one that was fetched"
    )


def _judged_beside(given: Path, held: Mapping[str, object]) -> Path:
    """The judge writes beside the fetched file, so a copy with no records reads the ones there."""
    fetched = held.get("path")
    if not isinstance(fetched, str) or any(
        path.exists() for path in (record_path(given), superseded_path(given, 1))
    ):
        return given
    return Path(fetched)


def check_findings(qc: FileQc, verdict: FileVerdict) -> tuple[str, ...]:
    """The codes the verdict settles; refused when it decides what only the user may decide."""
    known = {record.code: record for record in qc.records}
    name = verdict.file.name
    unknown = [code for code in dict.fromkeys(verdict.codes) if code not in known]
    if unknown and verdict.verdict == "pass":
        raise Refusal(
            f"--code {', '.join(unknown)} names no finding of {name}; its findings are "
            f"{', '.join(known) or 'none'}"
        )
    covered = (
        [known[code] for code in dict.fromkeys(verdict.codes) if code in known]
        if verdict.codes
        else list(qc.records)
    )
    if verdict.verdict == "redo":
        return tuple(record.code for record in covered) + tuple(unknown)
    # A pass leaves alone what is closed already; the rest is what it decides.
    pending = [record for record in covered if record.disposition in ("open", "will_fix")]
    if verdict.by == "agent":
        _check_agent_pass(pending, verdict)
    return tuple(record.code for record in pending)


def standing_pass(
    qc: FileQc, verdict: FileVerdict, approval: Approval, length: float | None
) -> FileVerdict:
    """The user's pass for the blockers that the cut removes, as the user's words allow it.

    Refused when the cut is longer than they allowed, keeps less than the rest of the take, or
    leaves a blocker that it does not remove: that blocker is still for the user.
    """
    name = verdict.file.name
    if length is None:
        raise Refusal(f"the ledger holds no length for {name}, so a standing cut cannot be checked")
    start, end = verdict.usable[0]
    head = approval.cls == HEAD_TRIM
    cut = start if head else length - end
    kept_whole = end >= length - END_TOLERANCE_S if head else start <= END_TOLERANCE_S
    if not kept_whole:
        raise Refusal(
            f"{approval.cls} keeps the take to its {'end' if head else 'start'}: "
            f"{start:g}-{end:g} s of {name} cuts the other end too"
        )
    if cut > approval.max_s:
        raise Refusal(
            f"the user allowed {approval.cls} up to {approval.max_s:g} s, and this cut is "
            f"{cut:g} s: ask them for more"
        )
    pending = [
        record
        for record in qc.records
        if record.severity == "blocker"
        and record.disposition in ("open", "will_fix")
        and (not verdict.codes or record.code in verdict.codes)
    ]
    if not pending:
        raise Refusal(f"{name} has no blocker for a standing approval to clear")
    sent_back = [record.code for record in pending if record.decided_by == "user"]
    if sent_back:
        raise Refusal(
            f"the user sent back {', '.join(sent_back)} of {name}, so only the user passes it"
        )
    for record in pending:
        _check_removed(record, start if head else end, head, name)
    off = "head" if head else "tail"
    reason = f"standing approval {approval.describe()}; cut {cut:g} s off the {off}"
    return replace(
        verdict,
        codes=tuple(record.code for record in pending),
        reason=reason if verdict.reason is None else f"{reason}; {verdict.reason}",
    )


def _check_removed(record: QcRecord, edge: float, head: bool, name: str) -> None:
    """The finding lies wholly in the part the cut takes off, or it is still the user's."""
    if record.from_s is None:
        raise Refusal(
            f"{record.code} of {name} has no time, so nothing says the cut removes it: "
            "only the user clears it"
        )
    last = record.to_s if record.to_s is not None else record.from_s
    if (last > edge) if head else (record.from_s < edge):
        told = seconds_text(record.from_s, None if last == record.from_s else last)
        raise Refusal(f"{record.code} lies at {told}, outside the cut, so only the user clears it")


def _check_agent_pass(pending: list[QcRecord], verdict: FileVerdict) -> None:
    name = verdict.file.name
    sent_back = [record.code for record in pending if record.decided_by == "user"]
    if sent_back:
        raise Refusal(
            f"the user sent back {', '.join(sent_back)} of {name}, so only the user passes it: "
            "record their word with `--by user`"
        )
    blockers = [record.code for record in pending if record.severity == "blocker"]
    if blockers:
        raise Refusal(
            f"only the user clears a blocker, and {name} has {', '.join(blockers)}: show the user "
            "the findings and record their word with `--by user`, or pass the other findings by "
            "`--code`"
        )
    if pending and verdict.reason is None:
        raise Refusal(
            f"a pass by the agent closes {', '.join(r.code for r in pending)} of {name}, so it "
            "needs `--reason`: say why each may stand"
        )


def _told(
    entry: Entry,
    held: Mapping[str, object],
    verdict: FileVerdict,
    earlier: Review | None,
    settled: tuple[str, ...],
) -> tuple[str, ...]:
    reason = "" if verdict.reason is None else f" ({verdict.reason})"
    lines = [f"reviewed {entry.tool_use_id} {held.get('path')}: {verdict.verdict}{reason}"]
    if earlier is not None:
        lines.append(f"it replaces the earlier verdict: {earlier.verdict}")
    if settled:
        lines.append(f"findings now {verdict.settles}: {', '.join(settled)}")
    if verdict.usable:
        kept = ", ".join(f"{start:g} s to {end:g} s" for start, end in verdict.usable)
        how = (
            "the window the measure found, as the pass takes it unless --use gives another or "
            "--no-trim keeps the whole take"
            if verdict.usable_source == "measure"
            else "the whole take, which the bind fits the planned length inside"
            if verdict.usable_source == "kept"
            else "as the agent chose, which the bind fits the planned length inside"
            if verdict.usable_source == "agent"
            else "as the user chose"
        )
        lines.append(f"usable {how}: {kept}")
    if verdict.verdict == "redo":
        lines.append(
            "next: a redo is a new billable call; price it with `falkit estimate`, tell the user "
            "what it costs, and send it only through the guard"
        )
    return tuple(lines)


@dataclass(frozen=True)
class Covering:
    """The insert a pass rests on and the shot of the take it plays over."""

    insert: Step
    shot: str

    def span(self, verdict: FileVerdict) -> Cover:
        """The span of the file the insert plays over, counted from where the kept part starts."""
        return cover_of(self.insert, self.shot, verdict.usable[0][0] if verdict.usable else 0.0)


def record_verdict(
    session: LedgerSession,
    entry: Entry,
    verdict: FileVerdict,
    digest: str,
    findings: Findings,
    approval: Approval | None = None,
    covering: Covering | None = None,
) -> tuple[tuple[str, ...], FileVerdict]:
    """Adds the `reviewed` row for a file the call fetched; the latest verdict of a file stands.

    Returns what it told and the verdict as it was written: a standing pass names the findings
    its cut removes and cites the user's words.
    """
    held = _held_file(entry, digest, verdict.file)
    beside = _judged_beside(verdict.file, held)
    qc = findings(beside, digest)
    verdict = with_measured_window(verdict, beside, digest, _length_of(held))
    if approval is not None:
        verdict = standing_pass(qc, verdict, approval, _length_of(held))
    if verdict.usable:
        _check_usable(held, verdict)
    if covering is not None:
        cover = covering.span(verdict)
        check_covered(qc.records, cover, verdict.file.name)
        verdict = replace(verdict, cover=cover)
    settled = check_findings(qc, verdict)
    earlier = entry.review_of(digest)
    session.append(
        "reviewed",
        tool_use_id=entry.tool_use_id,
        file_sha256=digest,
        verdict=verdict.verdict,
        reason=verdict.reason,
    )
    LOG.info(
        "%s: %s judged %s, it was %s",
        entry.tool_use_id,
        held.get("path"),
        verdict.verdict,
        "not judged" if earlier is None else earlier.verdict,
    )
    return _told(entry, held, verdict, earlier, settled), verdict


class ReviewCommand:
    name = "review"
    summary = "record the verdict on a fetched picture: pass, or redo with the reason"

    def __init__(
        self,
        ledger: LedgerFactory = Ledger.at_default_home,
        digest: FileDigest = digest_of,
        journal: JournalFactory = Journal.at_default_home,
        state: StateFinder = project_state,
        sources: PlanSources | None = None,
    ) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger
        self._digest = digest
        self._journal = journal
        self._state = state
        self._sources = PlanSources() if sources is None else sources

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Write down what the agent decided after opening a fetched file: pass, or redo with "
            "the reason. The file is named by its path and the verdict is tied to its sha256, so "
            "it holds for those bytes only; with no call named, the call that fetched those "
            "bytes is found in the ledger, which reaches a call older than the journal. The "
            "latest verdict of a file stands, and `falkit ledger export` carries it. The "
            "verdict settles the findings of the judge that "
            "`--code` names, or all of them: only the user passes a blocker, and a pass by the "
            "agent that closes a finding gives its reason. A redo is a new billable call, which "
            "this command does not make."
        )
        parser.add_argument(
            "call",
            nargs="?",
            type=call_id,
            help="tool_use_id or request id of the call that fetched the file; left out, the call "
            "is the one the ledger holds the bytes of --file for",
        )
        which = parser.add_mutually_exclusive_group(required=True)
        which.add_argument("--file", type=Path, help="the fetched file that was opened")
        which.add_argument(
            "--step",
            type=call_id,
            metavar="ID",
            help="the id of a request of --plan, for its one fetched take, found as `falkit "
            "judge` finds it; refused with the takes listed where the request has several",
        )
        parser.add_argument(
            "--verdict",
            required=True,
            choices=VERDICTS,
            help="pass, or redo when the picture is to be made again",
        )
        parser.add_argument(
            "--reason",
            type=words,
            help="what is wrong; required for a redo, and for a pass by the agent that closes a "
            "finding of the judge. A redo's reason is asked of every later request of the chain "
            "as a fault to look for, so name the fault seen, not the choice that followed",
        )
        parser.add_argument(
            "--by",
            choices=REVIEWERS,
            default=None,
            help="who judged: the agent from its own look at the file (default), or the user, "
            "whose word the journal keeps apart from the agent's",
        )
        parser.add_argument(
            "--tag",
            action="append",
            type=tag_name,
            metavar="TAG",
            help="a name for what is wrong, repeated for more; one of "
            f"{', '.join(shipped_tags().names)}",
        )
        parser.add_argument(
            "--code",
            action="append",
            type=qc_code,
            metavar="CODE",
            help="a finding the verdict settles, by the key of its question, repeated for more; "
            "none means every finding of the file. A redo may name a fault the judge did not find",
        )
        parser.add_argument(
            "--disposition",
            choices=DISPOSITIONS,
            help="what becomes of the findings: a pass closes them as best_possible (the "
            "default) or creative_intent, a redo leaves them will_fix",
        )
        parser.add_argument(
            "--use",
            action="append",
            type=usable_span,
            metavar="FROM-TO",
            help="a stretch of the take that the pass keeps, in seconds of the file, such as "
            "2-3 to keep the last second of a 3-second take; repeated for more. Only with "
            "--verdict pass. The user's latest verdict on the file decides, so a later one "
            "without --use drops it; the export carries it as usable, source user, or agent for "
            "a pass by the agent, which counts only where the user chose no stretch",
        )
        parser.add_argument(
            "--keep",
            action="store_true",
            help="the user's word that this passed take, though not the newest, is the one the cut "
            "keeps for its request; only with --verdict pass --by user, and the journal must tie "
            "the call to its request. With --plan it is kept over every take of the chain of "
            "redraws and fixes of its request, and the pass says over which",
        )
        parser.add_argument(
            "--plan",
            type=Path,
            metavar="PLAN",
            help="the plan.json the call belongs to: a pass that keeps less of the take than "
            "its shot plans then lists the footage that could fill the gap, priced",
        )
        parser.add_argument(
            "--covered-by",
            metavar="INSERT",
            help="keep the take under the insert (a request of --plan with `insert`, by its id or "
            "its shot) that plays over its fault: the pass is refused while a finding still to be "
            "mended lies outside the span the insert covers, and the ledger export carries the "
            "span as under_insert. Needs --plan and --verdict pass",
        )
        parser.add_argument(
            "--voice-over",
            action="append",
            type=voice_over,
            metavar="SHOT=SECONDS",
            help="with --plan: the seconds of a voice line heard over a shot, such as s03=4.1; "
            "a pass that keeps less than that leaves a gap",
        )
        parser.add_argument(
            "--no-trim",
            action="store_true",
            help="keep the whole take: without --use, the user's pass keeps the window that "
            "`falkit measure window` found, when it trims the take. The pass records the whole "
            "take as the user's stretch, so the export carries no measured one",
        )
        parser.add_argument(
            "--standing",
            choices=CLASSES,
            help="pass the blockers that the one --use cut removes, as the user's pass, on the "
            "words they gave once with `falkit run allow`: head_trim keeps the take from the "
            "start of --use to its end, tail_trim from its start to the end of --use, each by no "
            "more than the user allowed. A blocker the cut does not remove stays for the user. "
            "Takes no --by",
        )
        parser.add_argument(
            "--state",
            type=Path,
            metavar="FILE",
            help="the run state that holds the approvals; the newest .mz/task/*_fal_run_*/state.md "
            "of the folder when left out",
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.standing is not None and args.by is not None:
            raise ValueError(
                "--standing is the user's standing word, so it takes no --by: leave --by out"
            )
        if args.step is not None and args.plan is None:
            raise ValueError("--step names a request of a plan: give --plan too")
        try:
            file = args.file if args.step is None else self._step_file(args.plan, args.step)
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        by = "user" if args.standing else args.by or "agent"
        verdict = FileVerdict(
            args.call,
            file,
            args.verdict,
            args.reason,
            by,
            args.disposition,
            tuple(args.code or ()),
            tuple(args.use or ()),
            args.standing,
            args.no_trim,
            usable_source="user" if by == "user" else "agent",
            keep=args.keep,
            covered_by=args.covered_by,
        )
        if verdict.covered_by is not None and args.plan is None:
            raise ValueError("--covered-by names a request of a plan: give --plan too")
        try:
            covering_of = (
                self._covering(args.plan, verdict.covered_by) if verdict.covered_by else None
            )
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        digest = self._digest(verdict.file)
        notes: list[str] = []
        verdict = self._with_typed_stretch(verdict, digest, notes)
        try:
            chain_plan = (
                self._checked_plan(args.plan).review.plan if args.plan and verdict.keep else None
            )
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        judged: list[Entry] = []
        written: list[FileVerdict] = []

        def findings(file: Path, sha256: str) -> FileQc:
            qc = file_qc(file, sha256, self._journal_rows(notes))
            notes.extend(qc.left_out)
            return qc

        def record(session: LedgerSession) -> tuple[str, ...]:
            entry = reviewed_call(session.state, verdict, digest)
            judged.append(entry)
            # Asked before the verdict is written, so a refused keep leaves the ledger as it was.
            pick = self._pick_of(entry, digest, notes, chain_plan) if verdict.keep else None
            covering = covering_of(entry) if covering_of is not None else None
            told, final = record_verdict(
                session,
                entry,
                verdict,
                digest,
                findings,
                self._approval(verdict, args.state),
                covering,
            )
            written.append(final)
            if pick is None:
                return told
            session.append("note", topic=PICK_TOPIC, **pick_fields(pick))
            LOG.info("%s: kept for %s by the user's word", pick.take, pick.step_id)
            over = f" over {', '.join(pick.over)}" if pick.over else ""
            return (*told, f"kept: {pick.take} is the take the cut uses for {pick.step_id}{over}")

        status = write_row(self._ledger(), record, out, err)
        err.writelines(f"{PROG}: note: {note}\n" for note in notes)
        if status == EXIT_OK:
            self._journal_verdict(judged[0], written[0], digest, args, err)
            if args.plan is not None and verdict.verdict == "pass":
                out.write(self._gap_note(args, judged[0], verdict.file, digest, notes))
        return status

    def _step_file(self, plan: Path, step_id: str) -> Path:
        """The fetched file of the request's one take; with several, the choice is the user's."""
        ctx = load_context(self._sources, plan, step_id, self._journal)
        item = ctx.status.status_of(step_id)
        fetched = [take for take in item.takes if take.entry.files] if item else []
        if len(fetched) > 1:
            listed = ", ".join(f"{take.entry.tool_use_id} ({take.entry.state})" for take in fetched)
            raise Refusal(
                f"{step_id} has {len(fetched)} takes ({listed}): name the one with --file"
            )
        found = find_file(ctx.status, step_id, ctx.sources.runner(), calls=ctx.calls)
        LOG.info("%s: --step found %s", step_id, found.path)
        return found.path

    def _covering(self, plan: Path, name: str) -> Callable[[Entry], Covering]:
        """What a pass rests on, read before the ledger is locked: the insert named, and the shot
        each call of the plan makes a take of."""
        what = self._checked_plan(plan)
        status = status_of(what, self._sources)
        insert = insert_step(status.plan, name)
        shots = {
            take.entry.tool_use_id: item.step.links.shot_id or item.step.id
            for item in status.steps
            for take in item.takes
        }

        def of(entry: Entry) -> Covering:
            shot = shots.get(entry.tool_use_id)
            if shot is None:
                raise Refusal(
                    f"{entry.tool_use_id} is no call of {plan}, so no insert can cover it"
                )
            return Covering(insert, shot)

        return of

    def _checked_plan(self, plan: Path) -> Inspected:
        what = inspect_plan(plan, self._sources)
        if what.review.plan is None:
            raise Refusal(
                f"the plan {plan} does not fit the contract; `falkit plan check` lists why"
            )
        return what

    def _gap_note(
        self, args: argparse.Namespace, entry: Entry, file: Path, digest: str, notes: list[str]
    ) -> str:
        """What could fill the gap this pass leaves in its shot; empty where it leaves none."""
        plan = args.plan
        what = self._checked_plan(plan)
        status = status_of(what, self._sources)
        item = next(
            (
                each
                for each in status.steps
                if any(take.entry.tool_use_id == entry.tool_use_id for take in each.takes)
            ),
            None,
        )
        if item is None:
            return (
                f"{PROG}: note: {entry.tool_use_id} is no call of {plan}, no gap was looked for\n"
            )
        rows = self._journal_rows(notes)
        step = item.step
        voice = dict(args.voice_over or ())
        gap = gap_of(
            step,
            file,
            digest,
            rows,
            voice_s=voice.get(step.id) or voice.get(step.links.shot_id or ""),
            filled_s=fills_cover_s(status, step, rows),
        )
        if gap is None:
            return ""
        return gap_text(gap, fills_for(gap, step, what.estimator, what.schemas))

    def _pick_of(self, entry: Entry, digest: str, notes: list[str], plan: Plan | None) -> TakePick:
        """The user's pick of this take for the request the journal ties the call to, over the
        other takes of that request and, with the plan, of the redraws and fixes of its chain;
        over none where it is the request's only take."""
        calls = {call.call: call for call in join(self._journal_rows(notes))}
        call = calls.get(entry.tool_use_id)
        if call is None or call.plan_id is None or call.step_id is None:
            raise Refusal(
                f"the journal ties {entry.tool_use_id} to no request, so --keep cannot say which "
                "request it is the kept take of"
            )
        chain = chain_step_ids(plan, call.step_id)
        others = tuple(
            each.call
            for each in calls.values()
            if each.plan_id == call.plan_id and each.step_id in chain and each.call != call.call
        )
        if plan is None:
            self._refuse_unseen_chain(calls, call)
        why = "kept by the user's word with falkit review --keep"
        return TakePick(
            call.plan_id, call.step_id, (), call.call, digest, others, True, True, why, "user"
        )

    @staticmethod
    def _refuse_unseen_chain(calls: Mapping[str, JournalCall], call: JournalCall) -> None:
        """Without the plan, a take of another request of the chain would lose its supersede record;
        the chain shows in the ids the judge gives redraws and fixes (`s1-redraw1`)."""
        root = _CHAIN_SUFFIX.sub("", call.step_id or "")
        unseen = [
            each.call
            for each in calls.values()
            if each.plan_id == call.plan_id
            and each.call != call.call
            and each.step_id != call.step_id
            and _CHAIN_SUFFIX.sub("", each.step_id or "") == root
        ]
        if unseen:
            raise Refusal(
                f"{call.step_id} has takes in other requests of its chain ({', '.join(unseen)}): "
                "give --plan to count them, so the keep says what it is kept over"
            )

    def _approval(self, verdict: FileVerdict, named: Path | None) -> Approval | None:
        """What the user allowed for the class a pass rests on; refused where nothing says so."""
        if verdict.standing is None:
            return None
        state = self._state(named)
        if state is None:
            raise Refusal(
                "no run state was found under .mz/task of this folder, so no standing approval "
                "can be read: name it with --state, or ask the user and record their word with "
                "`--by user`"
            )
        approval = read_approvals(state).get(verdict.standing)
        if approval is None:
            raise Refusal(
                f"{state} holds no standing approval for {verdict.standing}: only the user clears "
                "a blocker, so ask them and record their words with `falkit run allow`, or "
                "record their pass with `--by user`"
            )
        return approval

    def _with_typed_stretch(
        self, verdict: FileVerdict, digest: str, notes: list[str]
    ) -> FileVerdict:
        """A user's pass that names no stretch keeps the one the user typed on these bytes before,
        so a later pass never swaps it for the measured window; --use or --no-trim replace it."""
        bare = verdict.verdict == "pass" and verdict.by == "user" and verdict.standing is None
        if not bare or verdict.usable or verdict.keep_whole:
            return verdict
        # An unreadable journal is told by the findings read; here it only means no earlier word.
        earlier = user_spans(self._journal_rows([]), digest)
        if not earlier or any(span.source != "user" for span in earlier):
            return verdict
        stretches = ", ".join(f"{span.from_s:g} s to {span.to_s:g} s" for span in earlier)
        LOG.info("%s: the stretch the user typed earlier, %s, stands", verdict.file.name, stretches)
        notes.append(
            f"the stretch you chose, {stretches}, stands; give --use for another or --no-trim "
            "for the whole take"
        )
        return replace(verdict, usable=tuple((span.from_s, span.to_s) for span in earlier))

    def _journal_rows(self, notes: list[str]) -> tuple[Row, ...]:
        try:
            return self._journal().read().rows
        except (OSError, LedgerStorageError) as error:
            # The judge records still show the findings, and every one counts as undecided.
            LOG.warning("the journal cannot be read for the findings: %s", error)
            notes.append(f"the journal cannot be read, so no decision on a finding counts: {error}")
            return ()

    def _journal_verdict(
        self, entry: Entry, verdict: FileVerdict, digest: str, args: argparse.Namespace, err: TextIO
    ) -> None:
        tags = shipped_tags().require(args.tag or [])
        judgement = Judgement(
            entry,
            verdict.verdict,
            digest,
            verdict.file.name,
            verdict.by,
            verdict.reason,
            tags,
            verdict.disposition,
            verdict.codes,
            verdict.usable,
            usable_source=verdict.usable_source,
            covered=verdict.cover,
        )
        fault = journal_verdict(self._journal, judgement)
        if fault is not None:
            err.write(
                f"{PROG}: note: the verdict is in the ledger, but the journal did not take it: "
                f"{fault}\n"
            )
