"""Shapes shared by the guard scanners and the decision step."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from dvrkit.api_classes import ApiClass

Rule = Literal[
    "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12", "G13", "G14"
]
Decision = Literal["deny", "ask"]
ClassOf = Callable[[str], ApiClass | None]


class ScanError(ValueError):
    """The text cannot be analysed; the guard treats that as a denial (rule G14)."""


@dataclass(frozen=True)
class Finding:
    rule: Rule
    decision: Decision
    message: str
    line: int | None = None


@dataclass(frozen=True)
class ScanResult:
    """What a scanner saw; `writes` and `unknown` feed the backup gate."""

    findings: tuple[Finding, ...] = ()
    writes: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    relevant: bool = False

    @property
    def decision(self) -> Decision | None:
        """Deny beats ask; None means nothing was found."""
        if any(finding.decision == "deny" for finding in self.findings):
            return "deny"
        return "ask" if self.findings else None
