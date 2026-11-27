"""The cut-pair judge's word at each joint of the takes the cut stands on, as the page shows it."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.estimate_render import JsonObject
from falkit.judge_pair_record import PAIR_DECISIONS, PAIR_SCHEMA_VERSION, SIDES, pair_record_path
from falkit.judge_pairs import TakePair, pairs_of
from falkit.plan_model import Plan
from falkit.strict_json import read_json_file
from falkit.text import clipped, quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

_SEVERITIES = ("critical", "major", "minor")
_ANSWERS = ("pass", "fail", "unverified")
_QUESTION_CHARS = 300
_EVIDENCE_CHARS = 500
_WHY_CHARS = 400
_NO_EVIDENCE = "The judge gave no evidence."


@dataclass(frozen=True)
class StandingTake:
    """A take the cut stands on: its file and bytes, with the page's link to it and its shot."""

    step: str
    path: Path
    sha256: str
    link: str | None = None
    shot: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path):
            raise ValueError(f"path must be a Path, got {quoted(self.path)}")
        if not is_sha256(self.sha256):
            raise ValueError(f"sha256 must be a sha256 digest, got {quoted(self.sha256)}")

    def side(self, at_s: float) -> JsonObject:
        found: JsonObject = {"step": self.step}
        if self.shot is not None:
            found["shot"] = self.shot
        if self.link is not None:
            found["file"] = self.link
        found["at_s"] = at_s
        return found


@dataclass(frozen=True)
class PairsFound:
    """The judged joints in the order of the film, and why a record beside a take was left out."""

    pairs: tuple[JsonObject, ...]
    problems: tuple[str, ...]


class _Damaged(Exception):
    """A pair record that cannot be shown; the message says what is wrong with it."""


def judged_pairs(plan: Plan, standing: Mapping[str, StandingTake]) -> PairsFound | None:
    """Each joint whose two standing takes have a pair record made for them; None for a plan
    without joints, so the page leaves the Pairs view out."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    found = pairs_of(plan)
    if not found:
        return None
    pairs: list[JsonObject] = []
    problems: list[str] = []
    for pair in found:
        earlier = standing.get(pair.earlier.current.id)
        later = standing.get(pair.later.current.id)
        if earlier is None or later is None:
            continue
        block = _judged(pair, earlier, later, problems)
        if block is not None:
            pairs.append(block)
    LOG.info("%d of %d joint(s) judged for the page", len(pairs), len(found))
    return PairsFound(tuple(pairs), tuple(problems))


def _judged(
    pair: TakePair, earlier: StandingTake, later: StandingTake, problems: list[str]
) -> JsonObject | None:
    """The record of these two takes, beside the later or the earlier; one for other takes is
    history, and the judge status names the joint as missing."""
    for take in (later, earlier):
        path = pair_record_path(take.path, pair.id)
        if not path.is_file():
            continue
        try:
            document = read_json_file(path, "the pair record")
        except (OSError, ValueError) as error:
            LOG.warning("the pair record %s cannot be read: %s", path.name, error)
            problems.append(f"the pair record {path.name} cannot be read: {error}")
            continue
        try:
            if not isinstance(document, Mapping):
                raise _Damaged("it is not an object")
            if _made_for(document, earlier, later):
                return _block(pair, earlier, later, document)
        except _Damaged as error:
            LOG.warning("the pair record %s is left out: %s", path.name, error)
            problems.append(f"the pair record {path.name} is left out: {error}")
    return None


def _made_for(document: Mapping[str, object], earlier: StandingTake, later: StandingTake) -> bool:
    return all(
        isinstance(side, Mapping) and side.get("sha256") == take.sha256
        for side, take in ((document.get("earlier"), earlier), (document.get("later"), later))
    )


def _block(
    pair: TakePair, earlier: StandingTake, later: StandingTake, document: Mapping[str, object]
) -> JsonObject:
    if document.get("schema_version") != PAIR_SCHEMA_VERSION:
        raise _Damaged(f"its schema_version is not {PAIR_SCHEMA_VERSION}")
    decision, fault_to, why = (
        document.get("decision"),
        document.get("fault_to"),
        document.get("why"),
    )
    if decision not in PAIR_DECISIONS:
        raise _Damaged(f"its decision is not one of {', '.join(PAIR_DECISIONS)}")
    if fault_to not in SIDES:
        raise _Damaged(f"its fault_to is not one of {', '.join(SIDES)}")
    if not isinstance(why, str) or not why.strip():
        raise _Damaged("it gives no reason for the decision")
    questions, answers = document.get("questions"), document.get("answers")
    if not isinstance(questions, list) or not isinstance(answers, Mapping):
        raise _Damaged("it lacks its questions or answers")
    block: JsonObject = {
        "join": pair.id,
        "kind": pair.kind,
        "earlier": earlier.side(pair.earlier.at_s),
        "later": later.side(pair.later.at_s),
        "questions": _questions(questions, answers),
        "decision": decision,
        "why": clipped(why, _WHY_CHARS),
    }
    if decision != "pass":
        block["faulted"] = fault_to
    return block


def _questions(questions: Sequence[object], answers: Mapping[object, object]) -> list[JsonObject]:
    """Every question in the order asked, at the severity its answer was weighed at."""
    found: list[JsonObject] = []
    for question in questions:
        if not isinstance(question, Mapping):
            raise _Damaged(f"a question is not an object: {quoted(question)}")
        name = question.get("id")
        answer = answers.get(name)
        if not isinstance(answer, Mapping):
            raise _Damaged(f"question {quoted(name)} has no answer")
        result = answer.get("result")
        severity = answer.get("severity", question.get("severity"))
        if result not in _ANSWERS or severity not in _SEVERITIES:
            raise _Damaged(f"question {quoted(name)} has no result or severity the page knows")
        ask = question.get("ask")
        row: JsonObject = {
            "question": clipped(
                ask if isinstance(ask, str) and ask.strip() else str(name), _QUESTION_CHARS
            ),
            "severity": severity,
            "answer": result,
        }
        evidence = answer.get("evidence")
        if isinstance(evidence, str) and evidence.strip():
            row["evidence"] = clipped(evidence, _EVIDENCE_CHARS)
        elif result == "fail":
            row["evidence"] = _NO_EVIDENCE
        found.append(row)
    return found
