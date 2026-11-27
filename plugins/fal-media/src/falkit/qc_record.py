"""The QC state of one fetched file: the findings of the judge and of the prefilter's check by
code, and what a person decided."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Literal, get_args

from falkit.journal_fields import DISPOSITIONS_OF
from falkit.journal_rows import Row
from falkit.journal_store import JournalFactory
from falkit.judge_decision import QC_SEVERITY, QcSeverity, fixes_under_way
from falkit.judge_pair_record import PAIR_SCHEMA_VERSION, pair_code, pair_record_paths
from falkit.judge_prefilter import CheckRecordError, check_path, read_check
from falkit.judge_questions import ACTING
from falkit.judge_record import SCHEMA_VERSION, record_path
from falkit.judge_supersede import superseded_path
from falkit.ledger_file import LedgerStorageError
from falkit.moments import ledger_time
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import clipped, quoted
from falkit.validate import is_number, is_sha256

LOG = logging.getLogger(__name__)

Severity = QcSeverity
# Lightest first, so the index of a severity is its weight.
SEVERITIES: tuple[Severity, ...] = ("fyi", "issue", "blocker")
Disposition = Literal["open", "will_fix", "best_possible", "creative_intent"]
DISPOSITIONS: tuple[Disposition, ...] = get_args(Disposition)
Category = Literal["picture", "motion", "continuity", "sound", "speech", "technical"]
CATEGORIES: tuple[Category, ...] = get_args(Category)
QcSource = Literal["judge", "agent", "user", "check"]
QC_SOURCES: tuple[QcSource, ...] = get_args(QcSource)
DecidedBy = Literal["user", "agent", "none"]
DECIDERS: tuple[DecidedBy, ...] = get_args(DecidedBy)

# The code of a redo that names no fault the judge found.
REDO_CODE: Final = "redo"
# The code of a lip offset that a relip was offered for; the measure found it, not a question.
LIP_CODE: Final = "lip_offset"
# The code of a take synced to a voice whose lips no measure could read; it holds nothing.
LIP_UNCHECKED_CODE: Final = "lip_unchecked"
_EVIDENCE_CHARS: Final = 500
# The kinds of fault a journal tag names, grouped as the QC categories group them.
_CATEGORY_OF_TAG: Final[Mapping[str, Category]] = {
    "lips": "speech",
    "cut": "motion",
    "montage": "motion",
    "pull_out": "motion",
    "face_unlike": "continuity",
    "wardrobe": "continuity",
    "location": "continuity",
    "continuity": "continuity",
    "filter": "technical",
}
# Who outranks whom on the same record: a person's word stands until a person of rank changes it.
_RANK: Final[Mapping[str, int]] = {"judge": 0, "agent": 1, "user": 2}


def category_of(tag: object) -> Category:
    return _CATEGORY_OF_TAG.get(tag, "picture") if isinstance(tag, str) else "picture"


@dataclass(frozen=True)
class QcRecord:
    """One finding on a file and what became of it, in the words of the ledger contract."""

    code: str
    category: Category
    severity: Severity
    disposition: Disposition
    source: QcSource
    decided_by: DecidedBy = "none"
    evidence: str | None = None
    from_s: float | None = None
    to_s: float | None = None
    decided_at: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError(f"code must be a non-empty text, got {quoted(self.code)}")
        for name, value, allowed in (
            ("category", self.category, CATEGORIES),
            ("severity", self.severity, SEVERITIES),
            ("disposition", self.disposition, DISPOSITIONS),
            ("source", self.source, QC_SOURCES),
            ("decided_by", self.decided_by, DECIDERS),
        ):
            if value not in allowed:
                raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {quoted(value)}")
        if (self.disposition == "open") != (self.decided_by == "none"):
            raise ValueError(
                f"a finding that is {self.disposition} cannot be decided by {self.decided_by}: "
                "only an open one is decided by none"
            )
        for name in ("from_s", "to_s", "decided_at"):
            value = getattr(self, name)
            if value is not None and (not is_number(value) or value < 0):
                raise ValueError(f"{name} must be a number of seconds, got {quoted(value)}")

    @property
    def holds(self) -> bool:
        """An open blocker, or a file that is to be made again, holds whatever takes the file."""
        return self.disposition == "will_fix" or (
            self.severity == "blocker" and self.disposition == "open"
        )

    def as_document(self) -> dict[str, object]:
        """The record as `files[].qc[]` of the ledger document holds it."""
        document: dict[str, object] = {
            "code": self.code,
            "category": self.category,
            "severity": self.severity,
            "disposition": self.disposition,
            "source": self.source,
            "decided_by": self.decided_by,
        }
        if self.from_s is not None:
            document["from_s"] = self.from_s
        if self.to_s is not None:
            document["to_s"] = self.to_s
        if self.evidence is not None:
            document["evidence"] = self.evidence
        if self.decided_at is not None:
            document["decided_at"] = ledger_time(self.decided_at)
        return document


@dataclass(frozen=True)
class FileQc:
    """Every finding on one file, the heaviest first, and the judge records that were left out."""

    sha256: str
    records: tuple[QcRecord, ...] = ()
    left_out: tuple[str, ...] = ()

    @property
    def held_by(self) -> QcRecord | None:
        return next((record for record in self.records if record.holds), None)

    @property
    def open_blockers(self) -> tuple[QcRecord, ...]:
        return tuple(
            record
            for record in self.records
            if record.severity == "blocker" and record.disposition == "open"
        )


class _Damaged(Exception):
    """A judge record that cannot be used; the message says why."""


@dataclass(frozen=True)
class _Judged:
    """One judge record of the file: its failed questions as findings, and when it was made."""

    findings: tuple[QcRecord, ...]
    t: float


@dataclass(frozen=True)
class _Decision:
    """A verdict row of the agent or the user; no codes means every finding known at the time."""

    t: float
    by: str
    verdict: str
    disposition: Disposition
    codes: tuple[str, ...] | None
    tags: tuple[str, ...]
    reason: str | None
    # A verdict that names a joint, such as one accepting it unjudged, covers only that joint.
    join: str | None = None


@dataclass(frozen=True)
class _State:
    record: QcRecord
    rank: int = 0


def file_qc(file: Path, sha256: str, rows: Iterable[Row]) -> FileQc:
    """The QC state of the file with these bytes, from its judge records and the journal rows."""
    if not isinstance(file, Path):
        raise ValueError(f"file must be a Path, got {quoted(file)}")
    if not is_sha256(sha256):
        raise ValueError(f"sha256 must be 64 lowercase hex digits, got {quoted(sha256)}")
    verdicts = [
        row for row in rows if row.kind == "verdict" and row.fields.get("file_sha256") == sha256
    ]
    judges = [row for row in verdicts if row.text("by") == "judge"]
    # A pair row names its joint, so the take's own records are dated by the other judge rows.
    judged, left_out = _records(file, sha256, [row.t for row in judges if "join" not in row.fields])
    paired, unpaired = _pair_records(file, sha256, judges)
    checked, unchecked = _check_records(file, sha256)
    judged += paired + checked
    left_out += unpaired + unchecked
    events: list[tuple[float, int, _Judged | _Decision]] = [
        (record.t, order, record) for order, record in enumerate(judged)
    ]
    events.extend(
        (row.t, len(judged), _decision(row)) for row in verdicts if row.text("by") != "judge"
    )
    fold = _Fold()
    # A record and a verdict of the same moment: the verdict answers the record.
    for _, _, event in sorted(events, key=lambda item: (item[0], item[1])):
        if isinstance(event, _Judged):
            fold.see(event)
        else:
            fold.decide(event)
    return FileQc(sha256, fold.records(), tuple(left_out))


def journal_rows(journal: JournalFactory) -> tuple[tuple[Row, ...], str | None]:
    """The rows the decisions on findings come from; none, and why, when it cannot be read."""
    try:
        return journal().read().rows, None
    except (OSError, LedgerStorageError) as error:
        # The judge records still show the findings, and every one counts as undecided.
        LOG.warning("the journal cannot be read for the decisions on findings: %s", error)
        return (), f"the journal cannot be read, so no decision on a finding counts: {error}"


def _decision(row: Row) -> _Decision:
    verdict = str(row.fields["verdict"])
    allowed = DISPOSITIONS_OF[verdict]
    stated = row.text("disposition")
    disposition = next((option for option in allowed if option == stated), allowed[0])
    codes = row.fields.get("codes")
    tags = row.fields.get("tags")
    return _Decision(
        row.t,
        str(row.fields["by"]),
        verdict,
        disposition,
        tuple(str(code) for code in codes) if isinstance(codes, list) else None,
        tuple(str(tag) for tag in tags) if isinstance(tags, list) else (),
        row.text("reason"),
        row.text("join"),
    )


def _record_paths(file: Path) -> list[Path]:
    """The superseded records of the file, oldest first, then the one beside it now."""
    paths: list[Path] = []
    number = 1
    while superseded_path(file, number).exists():
        paths.append(superseded_path(file, number))
        number += 1
    if record_path(file).exists():
        paths.append(record_path(file))
    return paths


def _records(file: Path, sha256: str, times: list[float]) -> tuple[list[_Judged], list[str]]:
    """The records of these bytes, dated; the others are named and left out."""
    read: list[tuple[tuple[QcRecord, ...], float]] = []
    left_out: list[str] = []
    for path in _record_paths(file):
        try:
            findings = _findings(read_json_file(path, "the record"), sha256)
            written = path.stat().st_mtime
        except (OSError, StrictJsonError, _Damaged) as error:
            LOG.warning("the judge record %s is left out of the QC: %s", path.name, error)
            left_out.append(f"{path.name} is left out: {clipped(str(error))}")
            continue
        read.append((findings, written))
    # The newest records take the times of the newest judge rows. One older than the journal keeps
    # the time its file was written: a superseding move keeps it, and a person can answer after it.
    rows = sorted(times)[-len(read) :] if read else []
    unmatched = len(read) - len(rows)
    return [
        _Judged(findings, rows[index - unmatched] if index >= unmatched else written)
        for index, (findings, written) in enumerate(read)
    ], left_out


def _pair_records(file: Path, sha256: str, judges: list[Row]) -> tuple[list[_Judged], list[str]]:
    """The pair records beside the file, each dated by the newest judge row of its joint."""
    found: list[_Judged] = []
    left_out: list[str] = []
    for path in pair_record_paths(file):
        try:
            document = read_json_file(path, "the pair record")
            findings = _findings(document, sha256, PAIR_SCHEMA_VERSION)
            joint = document.get("joint") if isinstance(document, Mapping) else None
            if not isinstance(joint, str) or not joint.strip():
                raise _Damaged("it names no joint")
            written = path.stat().st_mtime
        except (OSError, StrictJsonError, _Damaged) as error:
            LOG.warning("the pair record %s is left out of the QC: %s", path.name, error)
            left_out.append(f"{path.name} is left out: {clipped(str(error))}")
            continue
        times = [row.t for row in judges if row.fields.get("join") == joint]
        coded = tuple(
            replace(each, code=pair_code(each.code, joint), category="continuity")
            for each in findings
        )
        found.append(_Judged(coded, max(times, default=written)))
    return found, left_out


def _check_records(file: Path, sha256: str) -> tuple[list[_Judged], list[str]]:
    """The prefilter's fails as open blockers of the check, dated by when they were first found."""
    path = check_path(file)
    try:
        fails = read_check(file, sha256)
        written = path.stat().st_mtime if fails is not None else 0.0
    except (OSError, CheckRecordError) as error:
        LOG.warning("the prefilter record %s is left out of the QC: %s", path.name, error)
        return [], [f"{path.name} is left out: {clipped(str(error))}"]
    if not fails:
        return [], []
    findings = tuple(
        QcRecord(
            fail.code,
            "technical",
            "blocker",
            "open",
            "check",
            evidence=clipped(fail.evidence, _EVIDENCE_CHARS),
        )
        for fail in fails
    )
    return [_Judged(findings, written)], []


def _findings(document: object, sha256: str, schema: int = SCHEMA_VERSION) -> tuple[QcRecord, ...]:
    if not isinstance(document, Mapping) or document.get("schema_version") != schema:
        raise _Damaged(f"it is not a judge record of schema_version {schema}")
    if document.get("sha256") != sha256:
        raise _Damaged("it was made for other bytes than the file holds")
    questions, answers = document.get("questions"), document.get("answers")
    if not isinstance(questions, list) or not isinstance(answers, Mapping):
        raise _Damaged("it lacks its questions or answers")
    will_fix = fixes_under_way(document.get("decision"))
    asked = {
        question.get("id"): question for question in questions if isinstance(question, Mapping)
    }
    found: list[QcRecord] = []
    for key, answer in answers.items():
        question = asked.get(key)
        if not isinstance(answer, Mapping) or question is None:
            continue
        result = answer.get("result")
        weight = answer.get("severity") or question.get("severity")
        # A deciding question nobody checked holds the take like a fault of the same weight.
        if result == "fail" or (result == "unverified" and weight in ACTING):
            found.append(_finding(question, answer, will_fix))
    offer = document.get("relip_offer")
    if offer is not None:
        found.append(_lip_finding(offer))
    unchecked = document.get("lip_unchecked")
    if unchecked is not None:
        if not isinstance(unchecked, str) or not unchecked.strip():
            raise _Damaged(f"its lip_unchecked is no reason: {quoted(unchecked)}")
        evidence = unchecked[:_EVIDENCE_CHARS]
        found.append(
            QcRecord(LIP_UNCHECKED_CODE, "speech", "issue", "open", "check", "none", evidence)
        )
    return tuple(found)


def _lip_finding(offer: object) -> QcRecord:
    """The offset a relip was offered for: an issue that holds nothing, open until the person's
    yes makes it a relip, which they decided."""
    if not isinstance(offer, Mapping) or not isinstance(offer.get("accepted"), bool):
        raise _Damaged(f"its relip offer is not one: {quoted(offer)}")
    ms, lead, lag = offer.get("ms"), offer.get("lead_ms"), offer.get("lag_ms")
    whole = (lead, lag) if ms is None else (ms, lead, lag)
    if not all(isinstance(each, int) and not isinstance(each, bool) for each in whole):
        raise _Damaged(f"its relip offer lacks the offset or the band: {quoted(offer)}")
    person = offer.get("person")
    who = f" ({person})" if isinstance(person, str) else ""
    if ms is None:
        peak = offer.get("peak")
        evidence = (
            f"the mouth does not follow the speech within 300 ms{who}, peak {peak} "
            "(a measure, UNTESTED)"
        )
    else:
        evidence = f"lip offset {ms:+d} ms{who}, outside +{lead}/-{lag} ms (a measure, UNTESTED)"
    accepted = offer["accepted"]
    return QcRecord(
        LIP_CODE,
        "speech",
        "issue",
        "will_fix" if accepted else "open",
        "check",
        "user" if accepted else "none",
        evidence,
    )


def _finding(
    question: Mapping[str, object], answer: Mapping[str, object], will_fix: bool
) -> QcRecord:
    # A size pair has no severity of its own: its answer carries the one its ratio gave.
    weight = answer.get("severity") or question.get("severity")
    severity = QC_SEVERITY.get(weight) if isinstance(weight, str) else None
    # The wardrobe question is answered unverified only when the part of the body that wears the
    # item is out of the frame, which a close shot does by design: a note, no hold at the bind.
    if answer.get("result") == "unverified" and question.get("tag") == "wardrobe":
        severity = "issue"
    code = question.get("key")
    if severity is None or not isinstance(code, str) or not code.strip():
        raise _Damaged(f"a failed question has no key or no known severity: {quoted(question)}")
    moving = bool(question.get("timed")) or "scan_event" in question
    evidence = answer.get("evidence")
    if answer.get("result") == "unverified":
        evidence = f"unverified: {evidence}" if isinstance(evidence, str) else "unverified"
    return QcRecord(
        code,
        "motion" if moving else category_of(question.get("tag")),
        severity,
        "will_fix" if will_fix else "open",
        "judge",
        "agent" if will_fix else "none",
        clipped(evidence, _EVIDENCE_CHARS) if isinstance(evidence, str) else None,
        _seconds(answer.get("from_s")),
        _seconds(answer.get("to_s")),
    )


def _seconds(value: object) -> float | None:
    return float(value) if is_number(value) and value >= 0 else None


class _Fold:
    """The findings by code as the records and the verdicts arrive, oldest first."""

    def __init__(self) -> None:
        self._states: dict[str, _State] = {}

    def records(self) -> tuple[QcRecord, ...]:
        found = [state.record for state in self._states.values()]
        return tuple(sorted(found, key=lambda r: (-SEVERITIES.index(r.severity), r.code)))

    def see(self, judged: _Judged) -> None:
        for finding in judged.findings:
            if finding.disposition == "will_fix":
                finding = replace(finding, decided_at=judged.t)
            self._see(finding)

    def _see(self, finding: QcRecord) -> None:
        state = self._states.get(finding.code)
        if state is None:
            self._states[finding.code] = _State(finding)
            return
        held = state.record
        heavier = SEVERITIES.index(finding.severity) > SEVERITIES.index(held.severity)
        if held.disposition in ("best_possible", "creative_intent"):
            # Closed items are not flagged again; only a heavier finding reopens one.
            if heavier:
                LOG.info("a newer %s on %s reopens what was passed", finding.severity, finding.code)
                self._states[finding.code] = _State(finding)
            return
        # A judge never eases a finding: the heavier words stay, and so does a will_fix.
        kept = finding if heavier or finding.severity == held.severity else held
        fixing = held if held.disposition == "will_fix" else finding
        if fixing.disposition == "will_fix":
            kept = replace(
                kept,
                disposition="will_fix",
                decided_by=fixing.decided_by,
                decided_at=fixing.decided_at,
            )
        self._states[finding.code] = _State(kept, state.rank)

    def decide(self, decision: _Decision) -> None:
        if decision.codes is not None:
            known = list(decision.codes)
        elif decision.join is None:
            known = list(self._states)
        else:
            known = [code for code in self._states if code.endswith(f"@{decision.join}")]
        covered = [code for code in known if code in self._states]
        for code in covered:
            self._settle(code, decision)
        if decision.verdict != "redo":
            return
        if decision.codes is None:
            raised = [] if covered else list(decision.tags) or [REDO_CODE]
        else:
            raised = [code for code in decision.codes if code not in self._states]
        for code in raised:
            self._raise(code, decision)

    def _settle(self, code: str, decision: _Decision) -> None:
        state = self._states[code]
        rank = _RANK[decision.by]
        if rank < state.rank:
            LOG.info("%s on %s stays as the user left it", decision.verdict, code)
            return
        if (
            decision.by != "user"
            and decision.verdict == "pass"
            and state.record.severity == "blocker"
        ):
            LOG.info("only the user clears the blocker %s", code)
            return
        settled = replace(
            state.record,
            disposition=decision.disposition,
            decided_by="user" if decision.by == "user" else "agent",
            decided_at=decision.t,
        )
        self._states[code] = _State(settled, rank)

    def _raise(self, code: str, decision: _Decision) -> None:
        """A redo that names a fault no record holds is a finding of its own: the user's blocks."""
        user = decision.by == "user"
        self._states[code] = _State(
            QcRecord(
                code,
                category_of(code),
                "blocker" if user else "issue",
                "will_fix",
                "user" if user else "agent",
                "user" if user else "agent",
                None if decision.reason is None else clipped(decision.reason, _EVIDENCE_CHARS),
                decided_at=decision.t,
            ),
            _RANK[decision.by],
        )
