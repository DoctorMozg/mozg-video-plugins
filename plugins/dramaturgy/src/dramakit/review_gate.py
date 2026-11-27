"""The gate between the answer of a judge and the package: what is kept, what is withdrawn."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from dramakit.decisions import (
    Canon,
    Decision,
    DecisionBook,
    DecisionKey,
    held_for,
    not_the_users_note,
    reopened_note,
    with_decision,
)
from dramakit.findings import Severity
from dramakit.package_artifact import Artifact
from dramakit.review_answer import Answer, evidenced
from dramakit.review_data import ReviewData
from dramakit.review_findings import Withdrawn, read_draft, read_note
from dramakit.review_labels import count_labels
from dramakit.review_report import report_text
from dramakit.review_rubric import RubricError, Verdict, score_rubric
from dramakit.review_tail import Entry
from dramakit.rules import Rule
from dramakit.text import clipped

LOG = logging.getLogger(__name__)

RESULTS = ("holds", "finding", "not_applicable")
CLAIM = "finding"
VERDICTS = tuple(each.value for each in Verdict)


@dataclass(frozen=True)
class GateBasis:
    """What an answer is held against: the rules of the pass, what the judge could read, the
    decisions already on record and the cut-offs of the rubric.
    """

    rules: tuple[Rule, ...]
    artifact: Artifact
    decisions: DecisionBook
    review: ReviewData


@dataclass(frozen=True)
class GateResult:
    """What the gate made of an answer. `lines` hold one report per finding, claim and note, and
    `labels` the count of the labels with a line for each label left out; labels never fail it.
    """

    accepted: tuple[Entry, ...]
    lines: tuple[str, ...]
    rubric: str | None
    labels: tuple[str, ...]
    problems: tuple[str, ...]
    verdict: str | None
    unjudged: tuple[str, ...]
    withdrawn: int

    @property
    def passed(self) -> bool:
        """Whether nothing was withdrawn, left unjudged or found wrong with the answer."""
        return not (self.withdrawn or self.unjudged or self.problems)

    def text(self) -> str:
        lines = [*self.lines]
        if self.rubric is not None:
            lines.append(self.rubric)
        lines.extend(self.labels)
        lines.extend(f"problem: {problem}" for problem in self.problems)
        unjudged = ",".join(self.unjudged) or "none"
        lines.append(f"verdict: {self.verdict or 'none given'}; unjudged: {unjudged}")
        lines.append(
            f"gate: {len(self.accepted)} kept, {self.withdrawn} withdrawn, "
            f"{len(self.unjudged)} unjudged"
        )
        return report_text(lines)


def run_gate(basis: GateBasis, answer: Answer) -> GateResult:
    """Keeps the findings whose rule, quote and place can be confirmed in the artifact and
    reports the rest, the rules left unjudged and whatever is wrong with the answer.
    """
    wanted = tuple(rule.id for rule in basis.rules)
    judged, problems = _coverage(answer.checked, wanted)
    accepted, lines = _confirm(answer.findings, basis)
    lines.extend(_lost_claims(answer.checked, accepted))
    note_lines, lost_notes, notes_problem = _notes(answer.no_rule, basis.artifact)
    lines.extend(note_lines)
    problems.extend(filter(None, [notes_problem, _verdict_problem(answer.verdict)]))
    rubric = None
    if answer.has_rubric:
        try:
            rubric = score_rubric(answer.rubric, basis.review.rubric).line()
        except RubricError as error:
            problems.append(str(error))
    labels: tuple[str, ...] = ()
    if answer.has_labels:
        labels = tuple(count_labels(answer.labels, basis.review.labels, basis.artifact).lines())
    unjudged = tuple(rule for rule in wanted if rule not in judged)
    withdrawn = len(answer.findings) - len(accepted) + lost_notes
    LOG.info(
        "gate: %d kept, %d withdrawn, %d unjudged, %d problems",
        len(accepted),
        withdrawn,
        len(unjudged),
        len(problems),
    )
    verdict = None if answer.verdict is None else clipped(str(answer.verdict), 40)
    return GateResult(
        tuple(accepted), tuple(lines), rubric, labels, tuple(problems), verdict, unjudged, withdrawn
    )


def _label(rule: object, path: object) -> str:
    return f"{clipped(str(rule), 40)} {clipped(str(path), 120)}"


def _coverage(checked: Sequence[object], wanted: Sequence[str]) -> tuple[set[str], list[str]]:
    """The rules the judge reported on properly, and what is wrong with the other entries."""
    judged: set[str] = set()
    problems: list[str] = []
    for entry in checked:
        row = entry if isinstance(entry, Mapping) else {}
        rule = row.get("rule")
        if not isinstance(rule, str) or rule not in wanted or rule in judged:
            problems.append(
                f"checked lists {clipped(str(rule), 40)}, "
                "which is not a rule of this pass or comes twice"
            )
        elif row.get("result") not in RESULTS or not evidenced(row):
            problems.append(f"checked entry of {rule} needs a result and a line of evidence")
        else:
            judged.add(rule)
    return judged, problems


def _confirm(items: Sequence[object], basis: GateBasis) -> tuple[list[Entry], list[str]]:
    """The findings that check out, in the shape the package stores, and a line for each item."""
    rules = {rule.id: rule for rule in basis.rules}
    canon = basis.artifact.canonical
    accepted: list[Entry] = []
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, Mapping):
            lines.append("withdrawn: a finding that is not a JSON object")
            continue
        label = _label(item.get("rule"), item.get("path"))
        try:
            draft = read_draft(item, tuple(rules), basis.artifact, basis.review.least_excerpts)
            place = (draft.rule, canon(draft.path))
            if place in seen:
                raise Withdrawn("second finding of the same rule at the same place")
        except Withdrawn as reason:
            lines.append(f"withdrawn {label}: {reason}")
            continue
        seen.add(place)
        finding = draft.finding(rules[draft.rule], basis.artifact.allowances)
        carry = _carry(finding.as_dict(), finding.severity, basis.decisions, canon)
        accepted.append(carry.entry)
        lines.append(f"kept {label}{' (earlier decision carried)' if carry.carried else ''}")
        if carry.note is not None:
            lines.append(f"note: {carry.note}")
    return accepted, lines


class Carry(NamedTuple):
    """A finding after the decisions on record were looked up for it."""

    entry: Entry
    carried: bool = False
    # Why a decision at this place does not carry: given for other text, or a waiver not the user's.
    note: str | None = None


def _carry(entry: Entry, severity: Severity, book: DecisionBook, canon: Canon) -> Carry:
    """The entry with the decision on record for its rule, place and quoted text."""
    key = DecisionKey.of_entry(entry, canon)
    if key is None:
        return Carry(entry)
    standing = book.standing(key)
    if standing is not None:
        return _carry_standing(entry, severity, standing)
    lapsed = book.reopened(key)
    if lapsed is None:
        return Carry(entry)
    LOG.info("%s at %s: the %s no longer applies", key.rule, key.path, lapsed.label)
    return Carry(entry, note=reopened_note(key.rule, key.path, lapsed))


def _carry_standing(entry: Entry, severity: Severity, standing: Decision) -> Carry:
    """The entry with what of the decision holds for its severity: an error keeps no waiver that
    is not the user's, and says so.
    """
    held = held_for(standing, severity)
    if standing.waiver is None or held is standing:
        key = standing.key
        LOG.info("%s at %s: the %s carries over", key.rule, key.path, standing.label)
        return Carry(with_decision(entry, standing), carried=True)
    note = not_the_users_note(standing.key.rule, standing.key.path, standing.waiver)
    if held is None:
        return Carry(entry, note=note)
    return Carry(with_decision(entry, held), carried=True, note=note)


def _lost_claims(checked: Sequence[object], accepted: Sequence[Entry]) -> list[str]:
    """A note for each rule answered as a finding of which no finding survived."""
    claimed = {
        row["rule"]
        for row in checked
        if isinstance(row, Mapping)
        and row.get("result") == CLAIM
        and isinstance(row.get("rule"), str)
    }
    kept = {entry["rule"] for entry in accepted}
    return [
        f"note: {rule} answered {CLAIM} and no finding of it survived"
        for rule in sorted(claimed - kept)
    ]


def _notes(raw: object, artifact: Artifact) -> tuple[list[str], int, str | None]:
    """The report of each plain defect that no rule names, how many could not be confirmed, and
    the problem when `no_rule` is no list.
    """
    if not isinstance(raw, list):
        return [], 0, "no_rule must be a list"
    lines: list[str] = []
    lost = 0
    for item in raw:
        if not isinstance(item, Mapping):
            lines.append("withdrawn no rule: not a JSON object")
            lost += 1
            continue
        try:
            note = read_note(item, artifact)
        except Withdrawn as reason:
            lines.append(f"withdrawn no rule {clipped(str(item.get('path')), 120)}: {reason}")
            lost += 1
        else:
            lines.append(f"no rule {clipped(note.path, 120)}: {clipped(note.message)}")
    return lines, lost, None


def _verdict_problem(verdict: object) -> str | None:
    if verdict is None or verdict in VERDICTS:
        return None
    return f"verdict {clipped(repr(verdict), 60)} is not one of {', '.join(VERDICTS)}"
