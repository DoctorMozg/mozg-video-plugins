"""The pair judge's answer, checked against its sheet, and the pair record written beside the take
its faults go to, with a journal row that names the joint."""

from __future__ import annotations

import glob
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast, get_args

from falkit.journal_store import JournalFactory
from falkit.judge_answer import RESULTS, Result
from falkit.judge_pair_frames import Side
from falkit.judge_pair_sheet import PairSheet, ShownTake
from falkit.judge_questions import ACTING
from falkit.judge_record import SUFFIX
from falkit.judge_render import question_document
from falkit.judge_sheet import SheetQuestion
from falkit.judge_supersede import plan_supersede, replace_record
from falkit.ledger_cli_write import Refusal
from falkit.ledger_export_file import write_new
from falkit.report_json import to_json
from falkit.review_journal import Judgement, journal_verdict
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

PAIR_SCHEMA_VERSION = 1
PAIR_TOP_KEYS = ("sheet", "answers", "summary")
PAIR_ENTRY_KEYS = ("result", "evidence", "fix", "frames")
PairDecision = Literal["pass", "redraw", "flag"]
PAIR_DECISIONS: tuple[str, ...] = get_args(PairDecision)
SIDES: tuple[str, ...] = get_args(Side)
_PROBLEMS_SHOWN = 8
_EVIDENCE_CHARS = 160
_REASON_CHARS = 900


@dataclass(frozen=True)
class PairEntry:
    """One answered question of a pair sheet; the evidence names what each side shows."""

    question: SheetQuestion
    result: Result
    evidence: str
    fix: str | None = None
    # The refs of the frames where a fault shows, such as A2 and B1.
    frames: tuple[str, ...] = ()

    @property
    def failed(self) -> bool:
        return self.result == "fail"

    @property
    def acts(self) -> bool:
        return self.failed and self.question.severity in ACTING

    def brief(self) -> str:
        where = f" ({', '.join(self.frames)})" if self.frames else ""
        evidence = clipped(self.evidence, _EVIDENCE_CHARS)
        return f"{self.question.id} {self.question.key}{where}: {evidence}"


@dataclass(frozen=True)
class PairAnswer:
    """A checked answer: one entry for every question of the pair sheet, in the sheet's order."""

    sheet: PairSheet
    entries: tuple[PairEntry, ...]
    summary: str

    @property
    def acting(self) -> tuple[PairEntry, ...]:
        return tuple(entry for entry in self.entries if entry.acts)

    @property
    def minor(self) -> tuple[PairEntry, ...]:
        return tuple(entry for entry in self.entries if entry.failed and not entry.acts)

    @property
    def unverified(self) -> tuple[PairEntry, ...]:
        return tuple(entry for entry in self.entries if entry.result == "unverified")

    def tags(self) -> tuple[str, ...]:
        """The tags of the faults that act, once each, in the order of the sheet."""
        return tuple(dict.fromkeys(entry.question.tag for entry in self.acting))

    def as_document(self, *, blocker: bool = False) -> dict[str, object]:
        """The entries by question id; on a blocker each acting fault is kept as critical."""
        found: dict[str, object] = {}
        for entry in self.entries:
            body: dict[str, object] = {
                "result": entry.result,
                "severity": "critical" if blocker and entry.acts else entry.question.severity,
                "evidence": entry.evidence,
            }
            if entry.fix is not None:
                body["fix"] = entry.fix
            if entry.frames:
                body["frames"] = list(entry.frames)
            found[entry.question.id] = body
        return found


def _text(entry: Mapping[str, object], key: str) -> str | None:
    value = entry.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


class _Checker:
    """Walks the entries once, noting every fault instead of stopping at the first."""

    def __init__(self, sheet: PairSheet) -> None:
        self._sheet = sheet
        self._refs = tuple(frame.ref for frame in sheet.frames.all)
        self.problems: list[str] = []

    def answers(self, raw: object) -> tuple[PairEntry, ...]:
        if not isinstance(raw, Mapping):
            self.problems.append(f"answers must be an object of question ids, got {quoted(raw)}")
            return ()
        known = {question.id for question in self._sheet.questions}
        self.problems += [
            f"{name} is not a question of this sheet" for name in raw if name not in known
        ]
        found: list[PairEntry] = []
        for question in self._sheet.questions:
            if question.id not in raw:
                self.problems.append(f"{question.id} has no answer")
                continue
            entry = self._entry(question, raw[question.id])
            if entry is not None:
                found.append(entry)
        return tuple(found)

    def _entry(self, question: SheetQuestion, raw: object) -> PairEntry | None:
        name = question.id
        if not isinstance(raw, Mapping):
            self.problems.append(f"{name} must be an object, got {quoted(raw)}")
            return None
        unknown = sorted(str(key) for key in raw if key not in PAIR_ENTRY_KEYS)
        if unknown:
            self.problems.append(f"{name} has fields nobody reads: {', '.join(unknown)}")
        result = raw.get("result")
        if not isinstance(result, str) or result not in RESULTS:
            self.problems.append(
                f"{name} needs result: one of {', '.join(RESULTS)}, as "
                '{"result": "pass", "evidence": "what both takes show"}'
            )
            return None
        evidence, fix = _text(raw, "evidence"), _text(raw, "fix")
        if evidence is None:
            self.problems.append(
                f"{name} gives no evidence: every answer says what the A frames and the B frames "
                "show, a pass included"
            )
        if result == "fail" and question.severity in ACTING and fix is None:
            self.problems.append(
                f"{name} fails a {question.severity} question but gives no fix (one sentence of "
                "what both takes must show)"
            )
        frames = self._frames(name, raw.get("frames"), result)
        if evidence is None:
            return None
        return PairEntry(question, cast("Result", result), evidence, fix, frames)

    def _frames(self, name: str, raw: object, result: str) -> tuple[str, ...]:
        if raw is None:
            if result == "fail":
                self.problems.append(
                    f"{name} fails but names no frames: a list of {', '.join(self._refs)}"
                )
            return ()
        if not isinstance(raw, list) or not raw or not all(isinstance(ref, str) for ref in raw):
            self.problems.append(f"{name} frames must be a list of frame refs, got {quoted(raw)}")
            return ()
        strange = [ref for ref in raw if ref not in self._refs]
        if strange:
            self.problems.append(
                f"{name} names frames the sheet does not show: {', '.join(strange)}; "
                f"it shows {', '.join(self._refs)}"
            )
        return tuple(dict.fromkeys(raw))


def check_pair_answer(sheet: PairSheet, document: object) -> PairAnswer:
    """The answer for the pair sheet; every fault found is named in the refusal, not only one."""
    if not isinstance(sheet, PairSheet):
        raise ValueError(f"sheet must be a PairSheet, got {quoted(sheet)}")
    if not isinstance(document, Mapping):
        raise Refusal(f"the answer must be a JSON object, got {quoted(document)}")
    checker = _Checker(sheet)
    extra = sorted(str(key) for key in document if key not in PAIR_TOP_KEYS)
    if extra:
        checker.problems.append(f"the answer has fields nobody reads: {', '.join(extra)}")
    code = document.get("sheet")
    if code is not None and code != sheet.fingerprint:
        checker.problems.append(
            f"the answer is for sheet {quoted(code)}, and this sheet is {sheet.fingerprint}: "
            "ask for the pair sheet again, as a take, the plan or the questions changed"
        )
    entries = checker.answers(document.get("answers"))
    summary = _text(document, "summary")
    if summary is None:
        checker.problems.append("summary is needed: one or two sentences")
    if not checker.problems and all(entry.result == "unverified" for entry in entries):
        checker.problems.append(
            "every question is unverified, so nothing was judged; if a frame cannot be opened, "
            "say so instead of recording an answer"
        )
    if checker.problems or summary is None:
        shown = checker.problems[:_PROBLEMS_SHOWN]
        more = len(checker.problems) - len(shown)
        tail = f"; and {more} more" if more else ""
        LOG.warning(
            "the answer for joint %s is refused: %d problem(s)", sheet.pair.id, len(shown) + more
        )
        raise Refusal(f"the answer is refused: {'; '.join(shown)}{tail}")
    return PairAnswer(sheet, entries, summary)


@dataclass(frozen=True)
class PairVerdict:
    """What becomes of a pair: passed, its faulty take drawn again, or flagged for the person."""

    decision: PairDecision
    why: str
    # The take the faults go to, beside which the record is kept; a pass keeps it by the later.
    fault_to: Side = "later"
    # A flag whose redraw was refused or spent: the pair holds that take until the person decides.
    blocker: bool = False

    def __post_init__(self) -> None:
        if self.decision not in PAIR_DECISIONS:
            raise ValueError(
                f"decision must be one of {', '.join(PAIR_DECISIONS)}, got {quoted(self.decision)}"
            )
        if self.fault_to not in SIDES:
            raise ValueError(
                f"fault_to must be one of {', '.join(SIDES)}, got {quoted(self.fault_to)}"
            )
        if not isinstance(self.why, str) or not self.why.strip():
            raise ValueError(f"why must be a non-empty text, got {quoted(self.why)}")
        if self.blocker and self.decision != "flag":
            raise ValueError(f"only a flag is a blocker, got {quoted(self.decision)}")


def pair_record_path(file: Path, joint_id: str) -> Path:
    """`s03-t1.mp4` keeps its record of joint j1 in `s03-t1.mp4.pair-j1.judge.json`, beside it."""
    if not isinstance(joint_id, str) or not joint_id.strip():
        raise ValueError(f"joint_id must be a non-empty text, got {quoted(joint_id)}")
    return file.with_name(f"{file.name}.pair-{joint_id}{SUFFIX}")


def pair_record_paths(file: Path) -> list[Path]:
    """Every pair record kept beside the file, by name."""
    pattern = f"{glob.escape(file.name)}.pair-*{SUFFIX}"
    return sorted(file.parent.glob(pattern))


def pair_code(key: str, joint_id: str) -> str:
    """A pair finding's QC code: the question key at the joint, so two joints never merge."""
    return f"{key}@{joint_id}"


def _side_document(shown: ShownTake, at_s: float) -> dict[str, object]:
    return {
        "request": shown.step.id,
        "file": shown.judged.path.name,
        "sha256": shown.judged.sha256,
        "attempt": shown.judged.attempt,
        "at_s": at_s,
    }


def _faulted(answer: PairAnswer, verdict: PairVerdict) -> ShownTake:
    sheet = answer.sheet
    return sheet.earlier if verdict.fault_to == "earlier" else sheet.later


def pair_document(answer: PairAnswer, verdict: PairVerdict) -> dict[str, object]:
    """The record; `sha256` is that of the take it is kept beside, as a take record's is."""
    sheet, pair = answer.sheet, answer.sheet.pair
    kept = _faulted(answer, verdict)
    return {
        "schema_version": PAIR_SCHEMA_VERSION,
        "joint": pair.id,
        "kind": pair.kind,
        "fault_to": verdict.fault_to,
        "file": kept.judged.path.name,
        "sha256": kept.judged.sha256,
        "earlier": _side_document(sheet.earlier, pair.earlier.at_s),
        "later": _side_document(sheet.later, pair.later.at_s),
        "sheet": sheet.fingerprint,
        "decision": verdict.decision,
        "why": verdict.why,
        "tags": list(answer.tags()),
        "summary": answer.summary,
        "carried": list(pair.carried),
        "questions": [question_document(question) for question in sheet.questions],
        "blocker": verdict.blocker,
        "answers": answer.as_document(blocker=verdict.blocker),
    }


def pair_reason(answer: PairAnswer, verdict: PairVerdict) -> str:
    """The joint and the take on its other side, then the faults in a line each, heavy first."""
    sheet, pair = answer.sheet, answer.sheet.pair
    other = sheet.later if verdict.fault_to == "earlier" else sheet.earlier
    parts = [f"joint {pair.id} ({pair.kind}) with {other.step.id}"]
    if answer.acting:
        parts.append("; ".join(entry.brief() for entry in answer.acting))
    if answer.minor:
        parts.append("minor: " + "; ".join(entry.brief() for entry in answer.minor))
    if answer.unverified:
        parts.append("unverified: " + ", ".join(entry.question.id for entry in answer.unverified))
    return clipped(" | ".join(parts), _REASON_CHARS)


@dataclass(frozen=True)
class PairWritten:
    """Where the record went, and whether the journal took a row for it."""

    path: Path
    journaled: bool
    journal_fault: str | None = None


def write_pair_record(
    answer: PairAnswer,
    verdict: PairVerdict,
    journal: JournalFactory,
    supersede: str | None = None,
) -> PairWritten:
    """The record file first, so a second record of the joint beside that take is refused before
    the journal unless `supersede` says why; a pass adds no row, which would outvote a fault at
    the take's other joint."""
    kept = _faulted(answer, verdict)
    joint = answer.sheet.pair.id
    path = pair_record_path(kept.judged.path, joint)
    text = to_json(pair_document(answer, verdict))
    # The joint's name goes into the file stem so the kept record never takes the take's own
    # superseded name.
    stem = path.with_name(path.name.removesuffix(SUFFIX))
    earlier = plan_supersede(stem, path, supersede)
    if earlier is None:
        write_new(path, text)
    else:
        replace_record(path, text, earlier)
    LOG.info("wrote %s: %s, faults to the %s take", path.name, verdict.decision, verdict.fault_to)
    entry = kept.judged.entry
    if verdict.decision == "pass" or entry is None:
        return PairWritten(path, journaled=False)
    judgement = Judgement(
        entry,
        "redo",
        kept.judged.sha256,
        kept.judged.path.name,
        "judge",
        pair_reason(answer, verdict),
        answer.tags(),
        join=joint,
    )
    fault = journal_verdict(journal, judgement)
    return PairWritten(path, journaled=fault is None, journal_fault=fault)
