"""The user's waivers, dismissals, resolutions and kept findings, written into the tail."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from dramakit.decisions import DecisionKey, decision_of_entry, dropped_note, reopened_note
from dramakit.findings import Resolution, Severity, Status, Waiver, WaiverBy
from dramakit.package_artifact import Artifact
from dramakit.quoted_text import quoted_digest
from dramakit.review_findings import Withdrawn, canonical_item, out_of_date, read_draft
from dramakit.review_report import report_text
from dramakit.review_tail import Entry, entry_of
from dramakit.rules import REVIEWER, Override, Rule, RuleRegistry

LOG = logging.getLogger(__name__)

WAIVE, DISMISS, KEEP, RESOLVE = "waive", "dismiss", "keep", "resolve"
KINDS = (WAIVE, DISMISS, KEEP, RESOLVE)
DISMISSED = Status.CONTRADICTED.value


class Role(StrEnum):
    """Who is deciding: the skill that writes a part, or the review round that judged it."""

    WRITER = "writer"
    REVIEWER = "reviewer"


class Refused(Exception):
    """A decision that cannot be written; the message is the reason the command prints."""


@dataclass(frozen=True)
class DecideContext:
    """What decisions are checked against: the registry, the artifact a kept finding must quote,
    the findings of a run of `dramakit check`, and the day a waiver is stamped with. The role,
    when known, words the hints of a refusal for whoever is deciding.
    """

    registry: RuleRegistry
    artifact: Artifact
    live: Sequence[Entry]
    today: date
    role: Role | None = None


@dataclass(frozen=True)
class Decided:
    """The outcome of a file of decisions: all written, or none and the reasons."""

    findings: tuple[object, ...]
    lines: tuple[str, ...]
    refused: int
    written: int

    def text(self) -> str:
        summary = (
            f"decide: {self.refused} refused, nothing written"
            if self.refused
            else f"decide: {self.written} written"
        )
        return report_text([*self.lines, summary])


def decide_all(
    decisions: Sequence[object], tail: Sequence[object], context: DecideContext
) -> Decided:
    """Applies the decisions one after another to a copy of the tail findings. One refusal
    refuses the file: nothing is written and each refusal is reported. What is written has
    the path of each current entry in the canonical form, the ids of the items it names.
    """
    decider = _Decider([dict(e) if isinstance(e, dict) else e for e in tail], context)
    lines: list[str] = []
    refusals: list[str] = []
    for decision in decisions:
        try:
            lines.extend(decider.apply(decision))
        except Refused as refusal:
            refusals.append(f"refused {refusal}")
    if refusals:
        LOG.warning("%d of %d decisions refused; nothing is written", len(refusals), len(decisions))
        return Decided(tuple(tail), tuple(refusals), len(refusals), 0)
    LOG.info("%d decisions written", len(decisions))
    findings = tuple(canonical_item(item, context.artifact) for item in decider.findings)
    return Decided(findings, tuple(lines), 0, len(decisions))


class _Decider:
    """Applies decisions one at a time to the findings of a package."""

    def __init__(self, findings: list[object], context: DecideContext) -> None:
        self.findings = findings
        self.context = context
        self._canon = context.artifact.canonical

    def apply(self, decision: object) -> list[str]:
        """Applies one decision and says what was done; raises `Refused` with the reason."""
        if not isinstance(decision, Mapping):
            raise Refused("a decision must be a JSON object")
        rule_id, path, kind = decision.get("rule"), decision.get("path"), decision.get("decision")
        where = f"{rule_id} {path}"
        rule = self._rule(rule_id)
        if rule is None:
            raise Refused(f"{where}: needs a rule of the registry")
        if not isinstance(path, str) or not path.strip():
            raise Refused(f"{where}: needs a path")
        if kind == DISMISS:
            return self._dismiss(rule, path)
        if kind == WAIVE:
            return self._waive(rule, path, decision)
        if kind == KEEP:
            return self._keep(rule, path, decision)
        if kind == RESOLVE:
            return self._resolve(rule, path, decision)
        raise Refused(f"{where}: decision must be one of {', '.join(KINDS)}")

    def _rule(self, rule_id: object) -> Rule | None:
        if not isinstance(rule_id, str):
            return None
        try:
            return self.context.registry.get(rule_id)
        except ValueError:
            return None

    def _is_at(self, entry: Mapping[str, object], rule: Rule, path: str) -> bool:
        """Whether the entry is of this rule at this place; a position and the id of the item
        there are the same place.
        """
        where = entry.get("path")
        if entry.get("rule") != rule.id or not isinstance(where, str):
            return False
        return self._canon(where) == self._canon(path)

    def _label_of(self, entry: Mapping[str, object]) -> str:
        """What a recorded entry is, for a line of output: the decision it carries, or a finding."""
        decision = decision_of_entry(entry, self._canon)
        return "finding" if decision is None else decision.label

    def _entries_at(self, rule: Rule, path: str) -> list[Entry]:
        return [
            entry
            for item in self.findings
            if (entry := entry_of(item)) is not None and self._is_at(entry, rule, path)
        ]

    def _dismiss(self, rule: Rule, path: str) -> list[str]:
        where = f"{rule.id} {path}"
        if rule.check != REVIEWER:
            raise Refused(f"{where}: only a judged finding can be dismissed; a script is right")
        if not self._entries_at(rule, path):
            raise Refused(f"{where}: no such finding in tail.findings")
        notes = self._drop_out_of_date(rule, path)
        entries = self._entries_at(rule, path)
        if entries:
            # Dismissing twice changes nothing, so the first entry is taken when all are dismissed.
            entry = next((each for each in entries if each.get("status") != DISMISSED), entries[0])
            self._require_not_resolved(where, entry)
            entry["status"] = DISMISSED
        return [f"dismissed {where}", *notes]

    def _resolve(self, rule: Rule, path: str, decision: Mapping[str, object]) -> list[str]:
        """Marks a judged finding as fixed elsewhere: its quote still holds, but what it names was
        repaired. Only a package that changed since the round that judged it can say so.
        """
        where = f"{rule.id} {path}"
        if rule.check != REVIEWER:
            raise Refused(
                f"{where}: only a judged finding can be resolved; a script stops finding what "
                "was fixed"
            )
        note = decision.get("note")
        if not isinstance(note, str) or not note.strip():
            raise Refused(f"{where}: a resolution needs a note that says what changed and where")
        if not self._entries_at(rule, path):
            raise Refused(f"{where}: no such finding in tail.findings")
        notes = self._drop_out_of_date(rule, path)
        entries = self._entries_at(rule, path)
        if entries:
            entry = next((each for each in entries if not _settled(each)), None)
            if entry is None:
                raise Refused(f"{where}: the finding is already settled")
            notes.extend(self._require_changed(where, entry))
            entry["resolution"] = Resolution(note.strip(), self.context.today.isoformat()).as_dict()
        return [f"resolved {where}", *notes]

    def _require_changed(self, where: str, entry: Mapping[str, object]) -> list[str]:
        """Refuses a package that is what the round judged; an entry recorded before the digest
        existed cannot be compared, so the change is taken on the note's word and the line says so.
        """
        judged = entry.get("judged_sha256")
        if judged is None:
            LOG.warning("%s records no digest of the judged package; no change checked", where)
            return [
                "note: no digest of the judged package is recorded for this finding, so that the "
                "package changed since the round was not checked"
            ]
        if judged == self.context.artifact.digest:
            raise Refused(
                f"{where}: the package is unchanged since the round that judged the finding; "
                "apply the Fix first, or dismiss it if the judge misread"
            )
        return []

    @staticmethod
    def _require_not_resolved(where: str, entry: Mapping[str, object]) -> None:
        if "resolution" in entry:
            raise Refused(f"{where}: the finding is already resolved")

    def _drop_out_of_date(self, rule: Rule, path: str) -> list[str]:
        """Takes out the entries at this place whose quoted text is gone from the artifact: no
        decision on them could be found again, and a stale quote keeps PKG-011 failing.
        """
        kept: list[object] = []
        notes: list[str] = []
        for item in self.findings:
            entry = entry_of(item)
            if (
                entry is not None
                and self._is_at(entry, rule, path)
                and out_of_date(entry, self.context.artifact)
            ):
                notes.append(f"note: {dropped_note(rule.id, path, self._label_of(entry))}")
            else:
                kept.append(item)
        self.findings[:] = kept
        return notes

    def _waive(self, rule: Rule, path: str, decision: Mapping[str, object]) -> list[str]:
        waiver = self._waiver(rule, path, decision)
        if rule.check == REVIEWER:
            return [self._waive_judged(rule, path, waiver)]
        return self._waive_scripted(rule, path, waiver)

    def _waiver(self, rule: Rule, path: str, decision: Mapping[str, object]) -> Waiver:
        where = f"{rule.id} {path}"
        if rule.override is not Override.WITH_REASON:
            raise Refused(f"{where}: the override of {rule.id} is {rule.override.value}")
        reason = decision.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise Refused(f"{where}: a waiver needs the reason in the user's words")
        by = decision.get("by", WaiverBy.AGENT.value)
        if not isinstance(by, str) or by not in {member.value for member in WaiverBy}:
            raise Refused(f"{where}: by must be user or agent, got {by!r}")
        return Waiver(reason.strip(), self.context.today.isoformat(), WaiverBy(by))

    @staticmethod
    def _require_covered(where: str, waiver: Waiver, severity: Severity) -> None:
        if not waiver.covers(severity):
            raise Refused(
                f"{where}: the finding is an error, and only the user waives an error; ask the "
                'user, and write the answer as the reason with "by": "user"'
            )

    def _waive_judged(self, rule: Rule, path: str, waiver: Waiver) -> str:
        where = f"{rule.id} {path}"
        entries = self._entries_at(rule, path)
        if not entries:
            raise Refused(
                f"{where}: no such finding in tail.findings; {_not_held_hint(self.context.role)}"
            )
        undecided = next((each for each in entries if "waiver" not in each), None)
        if undecided is None:
            raise Refused(f"{where}: already waived on {_waived_on(entries[0])}")
        self._require_not_resolved(where, undecided)
        self._require_covered(where, waiver, _severity_of(undecided, rule))
        undecided["waiver"] = waiver.as_dict()
        return f"waived {where} on {waiver.on}"

    def _waive_scripted(self, rule: Rule, path: str, waiver: Waiver) -> list[str]:
        where = f"{rule.id} {path}"
        live = next((each for each in self.context.live if self._is_at(each, rule, path)), None)
        if live is None:
            raise Refused(f"{where}: not a finding of the check output given with --live")
        key = DecisionKey.of_entry(live, self._canon)
        if key is None:
            raise Refused(f"{where}: the finding of the check output quotes nothing to find again")
        self._require_not_waived(rule, path, key)
        self._require_covered(where, waiver, _severity_of(live, rule))
        notes = self._clear_place(rule, path, key)
        # A scripted finding is copied from the check output, never retyped.
        copied: Entry = {name: value for name, value in live.items() if name != "waiver"}
        copied["path"] = key.path
        self.findings.append({**copied, "waiver": waiver.as_dict()})
        return [f"waived {where} on {waiver.on}", *notes]

    def _keep(self, rule: Rule, path: str, decision: Mapping[str, object]) -> list[str]:
        where = f"{rule.id} {path}"
        if rule.check != REVIEWER:
            raise Refused(f"{where}: only a judged finding can be kept; a script's is waived")
        waiver = self._waiver(rule, path, decision)
        try:
            draft = read_draft(decision, [rule.id], self.context.artifact)
        except Withdrawn as reason:
            raise Refused(f"{where}: {reason}") from reason
        kept = draft.finding(rule, self.context.artifact.allowances)
        self._require_covered(where, waiver, kept.severity)
        key = DecisionKey(rule.id, self._canon(path), quoted_digest(draft.quote))
        same = [
            each
            for each in self._entries_at(rule, path)
            if DecisionKey.of_entry(each, self._canon) == key
        ]
        if same:
            self._keep_recorded(same, where, waiver)
            return [f"kept {where} on {waiver.on}"]
        notes = self._clear_place(rule, path, key)
        self.findings.append({**kept.as_dict(), "waiver": waiver.as_dict()})
        return [f"kept {where} on {waiver.on}", *notes]

    def _keep_recorded(self, same: list[Entry], where: str, waiver: Waiver) -> None:
        """Keeps a finding the tail already holds, as it stands there."""
        if any(each.get("status") == DISMISSED for each in same):
            raise Refused(f"{where}: the finding is dismissed, and a dismissed finding is not kept")
        undecided = next((each for each in same if "waiver" not in each), None)
        if undecided is None:
            raise Refused(f"{where}: already waived on {_waived_on(same[0])}")
        undecided["waiver"] = waiver.as_dict()

    def _require_not_waived(self, rule: Rule, path: str, key: DecisionKey) -> None:
        for entry in self._entries_at(rule, path):
            if DecisionKey.of_entry(entry, self._canon) == key and "waiver" in entry:
                raise Refused(f"{rule.id} {path}: already waived on {_waived_on(entry)}")

    def _clear_place(self, rule: Rule, path: str, key: DecisionKey) -> list[str]:
        """Takes out what a new decision for the text of `key` makes moot at this place: decisions
        given for other quoted text, which it says so of, and undecided entries of the same text.
        """
        kept: list[object] = []
        notes: list[str] = []
        for item in self.findings:
            entry = entry_of(item)
            if entry is None or not self._is_at(entry, rule, path):
                kept.append(item)
                continue
            old = decision_of_entry(entry, self._canon)
            if old is not None and old.key != key:
                notes.append(f"note: {reopened_note(rule.id, path, old)}")
            elif old is None and DecisionKey.of_entry(entry, self._canon) == key:
                continue
            else:
                kept.append(item)
        self.findings[:] = kept
        return notes


def _not_held_hint(role: Role | None) -> str:
    """What to do about a judged finding that the tail does not hold, in the words of the role
    that is deciding; with no role given, the way of each.
    """
    if role is Role.WRITER:
        return f"a judged finding that the tail does not hold yet is kept with the decision {KEEP}"
    recorded = "a review round puts its judged findings into the tail with `dramakit review record`"
    if role is Role.REVIEWER:
        return f"{recorded}, so record the round first or give the path the gate printed"
    return f"{recorded}, and the skill that writes the part keeps one with the decision {KEEP}"


def _settled(entry: Mapping[str, object]) -> bool:
    """Whether a decision is already on the entry: a waiver, a dismissal or a resolution."""
    return "waiver" in entry or "resolution" in entry or entry.get("status") == DISMISSED


def _waived_on(entry: Mapping[str, object]) -> object:
    waiver = entry.get("waiver")
    return waiver.get("on") if isinstance(waiver, Mapping) else waiver


def _severity_of(entry: Mapping[str, object], rule: Rule) -> Severity:
    """The severity an entry records; one it does not name reads as the harshest its rule gives."""
    recorded = entry.get("severity")
    if isinstance(recorded, str) and recorded in {member.value for member in Severity}:
        return Severity(recorded)
    return rule.tier.ceiling
