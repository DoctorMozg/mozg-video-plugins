"""Holds rules against the data they rest on: each reference exists and no evidence is copied."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Protocol

from dramakit.evidence import Evidence
from dramakit.rules import REFERENCE_KINDS, RuleRegistry

LOG = logging.getLogger(__name__)

Row = tuple[str, tuple[Evidence, ...]]


class DataRows(Protocol):
    """A data file that names its rows and keeps the evidence behind each one."""

    def rows(self) -> Iterator[Row]: ...


@dataclass(frozen=True)
class DataIndex:
    """The evidence of every row of the data files, by reference such as `rate:tempo.eleven_v3`."""

    evidence: Mapping[str, tuple[Evidence, ...]]

    @classmethod
    def of(cls, sources: Mapping[str, DataRows]) -> DataIndex:
        """Indexes the rows of each source under its kind; a kind a rule cannot name is refused."""
        evidence: dict[str, tuple[Evidence, ...]] = {}
        for kind, source in sources.items():
            if kind not in REFERENCE_KINDS:
                raise ValueError(
                    f"{kind!r} is not a kind of data a rule can rest on; "
                    f"the kinds are {list(REFERENCE_KINDS)}"
                )
            for name, entries in source.rows():
                evidence[f"{kind}:{name}"] = entries
        return cls(evidence)

    def owners(self) -> dict[Evidence, str]:
        """The reference of the row that holds each entry; an entry held twice keeps the first."""
        owners: dict[Evidence, str] = {}
        for reference, entries in self.evidence.items():
            for entry in entries:
                owners.setdefault(entry, reference)
        return owners


def reference_problems(registry: RuleRegistry, index: DataIndex) -> list[str]:
    """What is wrong with the way rules use the data: a missing row or a copy of its evidence."""
    owners = index.owners()
    problems: list[str] = []
    for rule in registry.rules:
        problems.extend(
            f"{rule.id} rests on {reference!r}, which no data file holds"
            for reference in rule.rests_on
            if reference not in index.evidence
        )
        for number, entry in enumerate(rule.evidence, start=1):
            if (owner := owners.get(entry)) is not None:
                problems.append(
                    f"{rule.id} repeats the evidence of {owner} in its entry {number}; "
                    f"name {owner} in rests_on and drop the copy"
                )
    if problems:
        LOG.warning("%d problem(s) in what the rules rest on", len(problems))
    return problems
