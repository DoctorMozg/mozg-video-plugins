"""A finding of a check or a reviewer, in the shape the package stores."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from dramakit.validate import require_date, require_text


class Severity(StrEnum):
    """Declared from the mildest to the harshest, which is what `rank` counts."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"

    @property
    def rank(self) -> int:
        return tuple(Severity).index(self)


class Status(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    CONTRADICTED = "contradicted"


class FixKind(StrEnum):
    # Two classes of fix, as in the validator of an earlier pipeline:
    # a machine can apply one, a writer the other.
    MECHANICAL = "mechanical"
    CREATIVE = "creative"


class WaiverBy(StrEnum):
    USER = "user"
    AGENT = "agent"


@dataclass(frozen=True)
class Waiver:
    """The decision on record to go on despite an error, with the day it was taken and by whom."""

    reason: str
    on: str
    # A waiver written before `by` existed names nobody, and the careful reading of that is agent.
    by: WaiverBy = WaiverBy.AGENT

    def __post_init__(self) -> None:
        require_text(self.reason, "the reason of a waiver")
        require_date(self.on, "the day of a waiver")
        if not isinstance(self.by, WaiverBy):
            raise ValueError(
                f"the decider of a waiver must be WaiverBy.USER or WaiverBy.AGENT, got {self.by!r}"
            )

    def covers(self, severity: Severity) -> bool:
        """Whether this waiver may stand for a finding of `severity`: only the user waives an
        error, while an agent may waive a warning or an info with its reason on record.
        """
        if not isinstance(severity, Severity):
            raise ValueError(f"the severity a waiver covers must be a Severity, got {severity!r}")
        return severity is not Severity.ERROR or self.by is WaiverBy.USER

    def as_dict(self) -> dict[str, str]:
        found = {"reason": self.reason, "on": self.on}
        # The default stays unwritten, so that the waiver of an older package is written as it was.
        if self.by is not WaiverBy.AGENT:
            found["by"] = self.by.value
        return found


@dataclass(frozen=True)
class Resolution:
    """The record that a judged finding was fixed elsewhere: what changed and where, and the day."""

    note: str
    on: str

    def __post_init__(self) -> None:
        require_text(self.note, "the note of a resolution")
        require_date(self.on, "the day of a resolution")

    def as_dict(self) -> dict[str, str]:
        return {"note": self.note, "on": self.on}


@dataclass(frozen=True)
class Issue:
    """A fault a check found, before the rule it breaks gives it a tier, a severity and an owner."""

    path: str
    message: str
    quote: str
    fix_kind: FixKind | None = None
    suggested_fix: str | None = None
    # A check that finds faults of unequal weight under one rule caps the milder ones here.
    at_most: Severity | None = None

    def __post_init__(self) -> None:
        require_text(self.path, "the path of an issue")
        require_text(self.message, "the message of an issue")
        require_text(self.quote, "the quote of an issue")
        if (self.fix_kind is None) != (self.suggested_fix is None):
            raise ValueError("an issue gives a fix kind and a suggested fix together, or neither")
        if self.suggested_fix is not None:
            require_text(self.suggested_fix, "the suggested fix of an issue")
        if self.at_most is not None and not isinstance(self.at_most, Severity):
            raise ValueError(f"the cap of an issue must be a Severity, got {self.at_most!r}")


@dataclass(frozen=True)
class Finding:
    """What is wrong, where, and the field and condition that were checked to say so."""

    rule: str
    tier: str
    severity: Severity
    message: str
    quote: str
    skill: str | None = None
    path: str | None = None
    fix_kind: FixKind | None = None
    suggested_fix: str | None = None
    status: Status = Status.UNVERIFIED
    refs: tuple[str, ...] = ()
    waiver: Waiver | None = None

    def __post_init__(self) -> None:
        require_text(self.rule, "the rule of a finding")
        require_text(self.tier, "the tier of a finding")
        require_text(self.message, "the message of a finding")
        require_text(self.quote, "the quote of a finding")
        if self.skill is not None:
            require_text(self.skill, "the skill of a finding")
        if self.path is not None:
            require_text(self.path, "the path of a finding")
        if self.suggested_fix is not None:
            require_text(self.suggested_fix, "the suggested fix of a finding")
        refs = tuple(self.refs)
        for ref in refs:
            require_text(ref, "a reference of a finding")
        object.__setattr__(self, "refs", refs)

    @property
    def standing(self) -> bool:
        """A finding stands unless a waiver is on record or it was shown to be false."""
        return self.waiver is None and self.status is not Status.CONTRADICTED

    @property
    def blocking(self) -> bool:
        """An error stops the package gate while it stands."""
        return self.severity is Severity.ERROR and self.standing

    def as_dict(self) -> dict[str, object]:
        """The `finding` object of the production package; unset optional fields are left out."""
        found: dict[str, object] = {
            "rule": self.rule,
            "tier": self.tier,
            "severity": self.severity.value,
            "message": self.message,
            "quote": self.quote,
            "status": self.status.value,
        }
        optional: dict[str, object | None] = {
            "skill": self.skill,
            "path": self.path,
            "fix_kind": self.fix_kind.value if self.fix_kind else None,
            "suggested_fix": self.suggested_fix,
            "refs": list(self.refs) or None,
            "waiver": self.waiver.as_dict() if self.waiver else None,
        }
        found.update({key: value for key, value in optional.items() if value is not None})
        return found
