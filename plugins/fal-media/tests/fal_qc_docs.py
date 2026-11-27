"""Judge records laid beside a file and verdict rows of the journal, for the QC of that file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from fal_ledger_docs import ENDPOINT, SHA
from falkit.journal_rows import Head, Row
from falkit.judge_record import record_path
from falkit.judge_supersede import superseded_path
from falkit.report_json import to_json

Json = dict[str, object]
HEAD = Head("toolu_1", ENDPOINT)


@dataclass(frozen=True)
class Fault:
    """A failed question of a judge record: its key, weight and journal tag, and what was seen."""

    key: str
    severity: str | None = "critical"
    tag: str = "artefact"
    evidence: str = "frame 3: the cup floats"
    answer_severity: str | None = None
    timed: bool = False
    scan: bool = False
    from_s: object = None
    to_s: object = None
    result: str = "fail"


def record_of(
    decision: str, *faults: Fault, sha256: str = SHA, passed: tuple[str, ...] = ()
) -> Json:
    """A `.judge.json` as `falkit judge record` writes it, cut to what the QC reads."""
    questions: list[Json] = []
    answers: Json = {}
    for number, fault in enumerate(faults, start=1):
        question: Json = {"id": f"Q{number}", "key": fault.key, "severity": fault.severity}
        question["tag"] = fault.tag
        if fault.timed:
            question["timed"] = True
        if fault.scan:
            question["scan_event"] = {"kind": fault.key}
        questions.append(question)
        answer: Json = {"result": fault.result, "evidence": fault.evidence}
        for name, value in (
            ("severity", fault.answer_severity),
            ("from_s", fault.from_s),
            ("to_s", fault.to_s),
        ):
            if value is not None:
                answer[name] = value
        answers[f"Q{number}"] = answer
    # A key that ends in `?` went unverified; any other in `passed` passed.
    for number, key in enumerate(passed, start=len(faults) + 1):
        questions.append({"id": f"Q{number}", "key": key, "severity": "critical", "tag": "other"})
        answers[f"Q{number}"] = {"result": "unverified" if key.endswith("?") else "pass"}
    return {
        "schema_version": 1,
        "sha256": sha256,
        "decision": decision,
        "why": "what the judge decided",
        "questions": questions,
        "answers": answers,
    }


def lay(file: Path, document: Json, superseded: int | None = None, at: float | None = None) -> Path:
    """Writes a record beside the file, or a superseded one; `at` sets the time it was written."""
    path = record_path(file) if superseded is None else superseded_path(file, superseded)
    path.write_text(to_json(document), encoding="utf-8")
    if at is not None:
        os.utime(path, (at, at))
    return path


def verdict(t: float, by: str, said: str = "pass", sha256: str = SHA, **more: object) -> Row:
    """A verdict row of the journal at second `t` about the file with these bytes."""
    return Row("verdict", t, HEAD, {"by": by, "verdict": said, "file_sha256": sha256, **more})
