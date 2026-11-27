"""A row of a data file: one statement and the evidence that it rests on."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from dramakit.evidence import Evidence
from dramakit.text import one_line
from dramakit.validate import require_text


@dataclass(frozen=True)
class Fact:
    """What a row says, in one line, with at least one source behind it."""

    what: str
    evidence: tuple[Evidence, ...]

    def __post_init__(self) -> None:
        require_text(self.what, "what a data row says")
        if one_line(self.what) != self.what:
            raise ValueError("what a data row says must be a single clean line")
        object.__setattr__(self, "evidence", tuple(self.evidence))
        if not self.evidence:
            raise ValueError(f"the row {self.what!r} needs at least one evidence entry")


@dataclass(frozen=True)
class FactTable:
    """The rows of a data file by id, read-only; the ids are what a rule names in `rests_on`."""

    facts: Mapping[str, Fact]

    def __post_init__(self) -> None:
        object.__setattr__(self, "facts", MappingProxyType(dict(self.facts)))

    def get(self, row_id: str) -> Fact:
        try:
            return self.facts[row_id]
        except KeyError:
            raise ValueError(
                f"there is no row {row_id!r}; the ids are {list(self.facts)}"
            ) from None

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        for row_id, fact in self.facts.items():
            yield row_id, fact.evidence
