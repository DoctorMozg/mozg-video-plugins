"""The evidence behind a number: what was looked at, on whom, and the day it was last checked."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from dramakit.freshness import Freshness, classify
from dramakit.validate import require_text, require_whole


class EvidenceKind(StrEnum):
    # The design names three kinds; vendor and definition keep documentation and arithmetic
    # out of "community".
    MEASURED = "measured"
    COMMUNITY = "community"
    VENDOR = "vendor"
    THEORY = "theory"
    DEFINITION = "definition"


@dataclass(frozen=True)
class Evidence:
    """One source behind a rule or a rate: what was looked at, on whom, and when it was checked."""

    kind: EvidenceKind
    source: str
    population: str
    n: int | None
    verified_on: date | None
    note: str | None = None

    def __post_init__(self) -> None:
        require_text(self.source, "the source of an evidence entry")
        require_text(self.population, "the population of an evidence entry")
        if self.n is not None:
            require_whole(self.n, "the sample size of an evidence entry", least=1)
        if self.kind is EvidenceKind.MEASURED and self.n is None:
            raise ValueError("a measured evidence entry must give its sample size n")
        if self.verified_on is not None and type(self.verified_on) is not date:
            raise ValueError(f"verified_on must be a date or None, got {self.verified_on!r}")
        if self.note is not None:
            require_text(self.note, "the note of an evidence entry")

    def freshness(self, today: date) -> Freshness:
        return classify(self.verified_on, today)

    def as_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "kind": self.kind.value,
            "source": self.source,
            "population": self.population,
            "n": self.n,
            "verified_on": None if self.verified_on is None else self.verified_on.isoformat(),
        }
        if self.note is not None:
            data["note"] = self.note
        return data


@dataclass(frozen=True)
class Binds:
    """What a rule's or a rate's numbers were measured on; unset means it holds for any."""

    model: str | None = None
    language: str | None = None
    voice: str | None = None

    def __post_init__(self) -> None:
        for label, value in (
            ("model", self.model),
            ("language", self.language),
            ("voice", self.voice),
        ):
            if value is not None:
                require_text(value, f"the {label} of a binding")

    def as_dict(self) -> dict[str, str]:
        pairs = (("model", self.model), ("language", self.language), ("voice", self.voice))
        return {key: value for key, value in pairs if value is not None}
