"""Decisions that stay decided: a waiver or a dismissal, found by place and quoted text."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from dramakit.findings import Severity, Status, Waiver, WaiverBy
from dramakit.package import RecordedFinding
from dramakit.quoted_text import quoted_digest

LOG = logging.getLogger(__name__)

# Gives the canonical form of a path, as `Artifact.canonical` does for the package a reviewer reads.
Canon = Callable[[str], str]


@dataclass(frozen=True)
class DecisionKey:
    """What a decision was given for: a rule, a place and the sha256 of the text quoted there.
    The place is the canonical path, so that a position and the id of the item there are one.
    """

    rule: str
    path: str
    digest: str

    @classmethod
    def of(cls, rule: object, path: object, quote: object, canon: Canon) -> DecisionKey | None:
        """The key of a finding, or None where it names no place or quotes nothing: a decision
        given for that would hold for any text.
        """
        if not (isinstance(rule, str) and isinstance(path, str) and isinstance(quote, str)):
            return None
        if not (rule.strip() and path.strip() and quote.strip()):
            return None
        return cls(rule, canon(path), quoted_digest(quote))

    @classmethod
    def of_entry(cls, entry: Mapping[str, object], canon: Canon) -> DecisionKey | None:
        """The key of a raw entry of `tail.findings` or of the JSON of a finding."""
        return cls.of(entry.get("rule"), entry.get("path"), entry.get("quote"), canon)


@dataclass(frozen=True)
class Decision:
    """A waiver, a dismissal or both, on record for the finding of one key."""

    key: DecisionKey
    waiver: Waiver | None
    dismissed: bool

    def __post_init__(self) -> None:
        if self.waiver is None and not self.dismissed:
            raise ValueError(f"a decision on {self.key.rule} {self.key.path} decides nothing")

    @property
    def label(self) -> str:
        """The decision in words for a line of output, such as 'waiver of 2026-10-24'."""
        parts = [] if self.waiver is None else [f"waiver of {self.waiver.on}"]
        return " and ".join([*parts, *(["dismissal"] if self.dismissed else [])])


def decision_of_entry(entry: Mapping[str, object], canon: Canon) -> Decision | None:
    """The decision a raw entry of `tail.findings` carries, or None: an entry with no waiver and
    no dismissal, or one that names no place or quotes nothing, holds none that can be found again.
    """
    waiver = _waiver_of(entry.get("waiver"))
    dismissed = entry.get("status") == Status.CONTRADICTED.value
    key = DecisionKey.of_entry(entry, canon)
    if key is None or (waiver is None and not dismissed):
        return None
    return Decision(key, waiver, dismissed)


def decision_of_recorded(entry: RecordedFinding, canon: Canon) -> Decision | None:
    """The same for a typed entry of the package."""
    dismissed = entry.status is Status.CONTRADICTED
    key = DecisionKey.of(entry.rule, entry.path, entry.quote, canon)
    if key is None or (entry.waiver is None and not dismissed):
        return None
    return Decision(key, entry.waiver, dismissed)


def with_decision(entry: Mapping[str, object], decision: Decision) -> dict[str, object]:
    """A copy of a raw entry that carries the decision: its waiver, and a dismissal as the
    status `contradicted`.
    """
    carried = dict(entry)
    if decision.waiver is not None:
        carried["waiver"] = decision.waiver.as_dict()
    if decision.dismissed:
        carried["status"] = Status.CONTRADICTED.value
    return carried


def held_for(decision: Decision, severity: Severity) -> Decision | None:
    """What of a decision still holds for a finding of `severity`: a waiver that is not the
    user's does not hold for an error, while a dismissal does. None when nothing holds.
    """
    if decision.waiver is None or decision.waiver.covers(severity):
        return decision
    LOG.info(
        "%s at %s: the waiver of %s is not the user's, so the error stands",
        decision.key.rule,
        decision.key.path,
        decision.waiver.on,
    )
    return Decision(decision.key, None, dismissed=True) if decision.dismissed else None


def not_the_users_note(rule: str, path: str, waiver: Waiver) -> str:
    """Why an error stands although a waiver is on record for it: an agent gave the waiver, or it
    names nobody, as one written before `by` existed does, which reads the same.
    """
    return (
        f"the waiver of {waiver.on} for {rule} at {path} is not the user's, and only the user "
        "waives an error, so the finding stands"
    )


def reopened_note(rule: str, path: str, lapsed: Decision) -> str:
    """Why a finding is open again although a decision is on record for its place."""
    return (
        f"the {lapsed.label} for {rule} at {path} was given for other quoted text, "
        "so the finding is open again"
    )


def dropped_note(rule: str, path: str, what: str) -> str:
    """Why an entry of the tail goes: `what` it is, such as a waiver, was given for text that the
    artifact no longer holds.
    """
    return (
        f"the {what} for {rule} at {path} is dropped: the quoted text is no longer in the artifact"
    )


def _waiver_of(raw: object) -> Waiver | None:
    if not isinstance(raw, Mapping):
        return None
    try:
        return Waiver(str(raw.get("reason")), str(raw.get("on")), _decider_of(raw.get("by")))
    except ValueError as error:
        LOG.warning("a waiver on record is no waiver: %s", error)
        return None


def _decider_of(raw: object) -> WaiverBy:
    """Who a recorded waiver names; none named is an agent, as the package loader reads it."""
    if raw is None:
        return WaiverBy.AGENT
    if isinstance(raw, str) and raw in {member.value for member in WaiverBy}:
        return WaiverBy(raw)
    raise ValueError(f"the decider of a waiver must be user or agent, got {raw!r}")


class DecisionBook:
    """The decisions on record, found by what they were given for. The first one on record for a
    key is the one that counts.
    """

    def __init__(self, decisions: Iterable[Decision]) -> None:
        self._by_key: dict[DecisionKey, Decision] = {}
        self._at_place: dict[tuple[str, str], list[Decision]] = {}
        for decision in decisions:
            if decision.key in self._by_key:
                continue
            self._by_key[decision.key] = decision
            place = (decision.key.rule, decision.key.path)
            self._at_place.setdefault(place, []).append(decision)

    def standing(self, key: DecisionKey) -> Decision | None:
        """The decision given for exactly this rule, place and quoted text."""
        return self._by_key.get(key)

    def reopened(self, key: DecisionKey) -> Decision | None:
        """A decision given at this place for other quoted text: it no longer covers the finding."""
        return next(
            (each for each in self._at_place.get((key.rule, key.path), []) if each.key != key),
            None,
        )
