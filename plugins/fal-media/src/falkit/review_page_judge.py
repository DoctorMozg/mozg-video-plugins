"""The physical judge's word as the review page shows it, read from the record beside a file."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

from falkit.estimate_render import JsonObject
from falkit.judge_decision import Decision
from falkit.judge_record import SCHEMA_VERSION, record_path
from falkit.judge_render import NOT_JUDGED
from falkit.judge_scale import drawn_off_text
from falkit.strict_json import read_json_file
from falkit.text import clipped
from falkit.validate import is_number, is_sha256

LOG = logging.getLogger(__name__)

DECISIONS: tuple[str, ...] = get_args(Decision)
FLAG = "flag"
# Critical faults first, as the contract lists them.
_WEIGHT = ("critical", "major", "minor")
_DECIDING = _WEIGHT[:2]
_QUESTION_CHARS = 300
_EVIDENCE_CHARS = 500
_WHY_CHARS = 400
_SHORT_EVIDENCE_CHARS = 160
_NO_EVIDENCE = "The judge gave no evidence."


@dataclass(frozen=True)
class _Fault:
    key: str
    question: str
    severity: str
    evidence: str
    from_s: float | None = None
    to_s: float | None = None

    def finding(self) -> JsonObject:
        found: JsonObject = {
            "question": self.question,
            "severity": self.severity,
            "evidence": self.evidence,
        }
        if self.from_s is not None:
            found["from_s"] = self.from_s
        if self.to_s is not None:
            found["to_s"] = self.to_s
        return found


@dataclass(frozen=True)
class JudgeWord:
    """What the page takes from a record: the `judge` object, and the faults in one line."""

    decision: str
    block: JsonObject
    faults: str


@dataclass(frozen=True)
class JudgeRead:
    """The word of a record, or why the record could not be used; neither if there is none."""

    word: JudgeWord | None = None
    problem: str | None = None


class _Damaged(Exception):
    """A record that cannot be shown; the message says what is wrong with it."""


@dataclass(frozen=True)
class _Record:
    decision: str
    why: str
    not_judged: str | None
    questions: Sequence[object]
    answers: Mapping[object, object]


def read_judge(file: Path, sha256: object) -> JudgeRead:
    """The record beside `file`, if the judge made one for these very bytes."""
    if not isinstance(file, Path):
        raise ValueError(f"file must be a Path, got {type(file).__name__}")
    path = record_path(file)
    if not path.is_file():
        return JudgeRead()
    try:
        record = _parse(read_json_file(path, "the judge record"), sha256)
    except (OSError, ValueError) as error:
        LOG.warning("the judge record %s cannot be read: %s", path.name, error)
        return JudgeRead(problem=f"the judge record {path.name} cannot be read: {error}")
    except _Damaged as error:
        LOG.warning("the judge record %s is left out: %s", path.name, error)
        return JudgeRead(problem=f"the judge record {path.name} is left out: {error}")
    return JudgeRead(word=_word_of(record))


def _parse(document: object, sha256: object) -> _Record:
    if not isinstance(document, Mapping):
        raise _Damaged("it is not an object")
    if document.get("schema_version") != SCHEMA_VERSION:
        raise _Damaged(f"its schema_version is not {SCHEMA_VERSION}")
    decision = document.get("decision")
    if decision not in DECISIONS:
        raise _Damaged(f"its decision is not one of {', '.join(DECISIONS)}")
    why = document.get("why")
    if not isinstance(why, str) or not why.strip():
        raise _Damaged("it gives no reason for the decision")
    questions, answers = document.get("questions"), document.get("answers")
    if not isinstance(questions, list) or not isinstance(answers, Mapping):
        raise _Damaged("it lacks its questions or answers")
    if is_sha256(sha256) and document.get("sha256") != sha256:
        raise _Damaged("it was made for another file with this name")
    return _Record(str(decision), why, _not_judged(document), questions, answers)


def _not_judged(document: Mapping[object, object]) -> str | None:
    """What the record says went unseen; an older take record has none, so the note stands in."""
    stated = document.get("not_judged")
    if isinstance(stated, str) and stated.strip():
        return stated
    return NOT_JUDGED if document.get("kind") == "video" else None


def _evidence_of(answer: Mapping[object, object]) -> str:
    parts: list[str] = []
    ratio, off = answer.get("observed_ratio"), answer.get("off_by")
    if is_number(ratio) and is_number(off):
        parts.append(drawn_off_text(ratio, off))
    evidence = answer.get("evidence")
    if isinstance(evidence, str) and evidence.strip():
        parts.append(clipped(evidence, _EVIDENCE_CHARS))
    if answer.get("in_first_frame") is True:
        parts.append("the first frame the take was sent shows it too")
    return "; ".join(parts) or _NO_EVIDENCE


def _seconds(answer: Mapping[object, object]) -> tuple[float | None, float | None]:
    """Where in the take the fault lies; a span only when it starts somewhere, as the page needs."""
    start, end = answer.get("from_s"), answer.get("to_s")
    if not is_number(start) or start < 0:
        return None, None
    return float(start), float(end) if is_number(end) and end >= start else None


def _faults_in(record: _Record) -> list[_Fault]:
    """The failed questions in the sheet's order, with the severity the answer was weighed at."""
    found: list[_Fault] = []
    for question in record.questions:
        if not isinstance(question, Mapping):
            continue
        answer = record.answers.get(question.get("id"))
        if not isinstance(answer, Mapping) or answer.get("result") != "fail":
            continue
        severity = answer.get("severity", question.get("severity"))
        if severity not in _WEIGHT:
            continue
        key = str(question.get("key") or question.get("id"))
        ask = str(question.get("ask") or key)
        start, end = _seconds(answer)
        found.append(
            _Fault(
                key,
                clipped(ask, _QUESTION_CHARS),
                str(severity),
                _evidence_of(answer),
                start,
                end,
            )
        )
    return sorted(found, key=lambda fault: _WEIGHT.index(fault.severity))


def _word_of(record: _Record) -> JudgeWord:
    faults = _faults_in(record)
    deciding = [fault for fault in faults if fault.severity in _DECIDING]
    minor = [fault for fault in faults if fault.severity not in _DECIDING]
    block: JsonObject = {"decision": record.decision, "why": clipped(record.why, _WHY_CHARS)}
    if deciding:
        block["failed"] = [fault.finding() for fault in deciding]
    if minor:
        block["minor"] = [fault.finding() for fault in minor]
    if record.not_judged is not None:
        block["not_judged"] = record.not_judged
    line = "; ".join(
        f"{fault.key}: {clipped(fault.evidence, _SHORT_EVIDENCE_CHARS)}" for fault in deciding
    )
    return JudgeWord(record.decision, block, line or str(block["why"]))
