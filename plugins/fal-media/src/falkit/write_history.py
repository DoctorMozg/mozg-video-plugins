"""What the earlier tries of a request's chain drew and what the judge found in each."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.failure_registry import shipped_registry
from falkit.judge_chain import chain_members
from falkit.judge_record import record_path
from falkit.judge_redraw_prompt import asks_for_writing
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus
from falkit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Finding:
    question: str
    tag: str
    evidence: str | None
    fix: str | None

    def as_document(self) -> dict[str, object]:
        return {
            "question": self.question,
            "tag": self.tag,
            "evidence": self.evidence,
            "fix": self.fix,
        }


@dataclass(frozen=True)
class Try:
    """One request of the chain that stands before the one being written, with its judged takes."""

    step: str
    prompt: str | None
    findings: tuple[Finding, ...]
    corrections: tuple[str, ...]

    def as_document(self) -> dict[str, object]:
        return {
            "step": self.step,
            "prompt": self.prompt,
            "findings": [each.as_document() for each in self.findings],
            "registry_corrections": list(self.corrections),
        }


def _record_findings(path: Path) -> tuple[Finding, ...]:
    if not path.exists():
        return ()
    try:
        document = read_json_file(path, "the record")
    except StrictJsonError as error:
        raise Refusal(
            f"{path.name} cannot be read, so the chain's history is unknown: {error}"
        ) from error
    if not isinstance(document, dict):
        return ()
    tags = {
        str(each.get("id")): str(each.get("tag"))
        for each in document.get("questions") or []
        if isinstance(each, dict)
    }
    answers = document.get("answers")
    found: list[Finding] = []
    for question, body in (answers if isinstance(answers, dict) else {}).items():
        if not isinstance(body, dict) or body.get("result") != "fail":
            continue
        evidence, fix = body.get("evidence"), body.get("fix")
        found.append(
            Finding(
                question,
                tags.get(question, "unknown"),
                evidence if isinstance(evidence, str) else None,
                fix if isinstance(fix, str) else None,
            )
        )
    return tuple(found)


def _corrections(findings: tuple[Finding, ...], writing: bool) -> tuple[str, ...]:
    records = shipped_registry().records
    found: list[str] = []
    for each in findings:
        record = records.get(each.tag)
        if record is None:
            continue
        text = (
            record.writing_correction
            if writing and record.writing_correction
            else record.correction
        )
        if text is not None:
            found.append(text)
    return tuple(dict.fromkeys(found))


def history_of(status: PlanStatus, step: Step) -> tuple[Try, ...]:
    """The requests of the chain before `step`, oldest first, each with the findings recorded
    beside its takes; a request that was never judged has none."""
    writing = asks_for_writing(step)
    found: list[Try] = []
    for member in chain_members(status.plan, step):
        if member.index >= step.index:
            continue
        item = status.status_of(member.id)
        findings: list[Finding] = []
        for take in () if item is None else item.takes:
            for record in take.entry.files:
                name = record.get("path")
                if isinstance(name, str) and name.strip():
                    findings += _record_findings(record_path(Path(name)))
        prompt = member.input.get("prompt")
        unique = tuple(dict.fromkeys(findings))
        found.append(
            Try(
                member.id,
                prompt if isinstance(prompt, str) else None,
                unique,
                _corrections(unique, writing),
            )
        )
    LOG.debug("%s: %d earlier request(s) in its chain", step.id, len(found))
    return tuple(found)
