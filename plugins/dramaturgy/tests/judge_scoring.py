"""Scores judge runs on boards with planted defects: hits, false alarms, invented quotes, recall
with a Wilson interval, and Krippendorff's alpha over repeat runs. Pure: it reads gate results."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import permutations

# The normal quantile of a two-sided 95 % interval.
Z_95 = 1.959963984540054
RESULTS = ("holds", "finding", "not_applicable")


class PlantKind(StrEnum):
    DEFECT = "defect"
    # A near miss that reads like a violation and is not one; a kept finding on it is an alarm.
    CONTROL = "control"


@dataclass(frozen=True)
class Plant:
    rule: str
    path: str
    kind: PlantKind


@dataclass(frozen=True)
class Finding:
    """A finding the gate kept: its rule and the path in the package it points at."""

    rule: str
    path: str


@dataclass(frozen=True)
class Run:
    """One judge run as the gate left it. `board` is None for a run on the clean base."""

    board: str | None
    kept: tuple[Finding, ...]
    # Findings the gate withdrew because their quote is not in the package.
    withdrawn: int
    # The judge's result for each rule it answered: holds, finding or not_applicable.
    results: Mapping[str, str]

    def __post_init__(self) -> None:
        if self.withdrawn < 0:
            raise ValueError(f"withdrawn cannot be negative, got {self.withdrawn}")
        odd = sorted(value for value in self.results.values() if value not in RESULTS)
        if odd:
            raise ValueError(f"a result is one of {RESULTS}, got {odd}")


@dataclass(frozen=True)
class Recall:
    rule: str
    hits: int
    n: int
    low: float
    high: float

    @property
    def rate(self) -> float:
        return self.hits / self.n


@dataclass(frozen=True)
class Score:
    recall: Mapping[str, Recall]
    false_alarms: tuple[tuple[str, Finding], ...]
    invented_quotes: int
    alpha: float | None


def same_place(one: str, other: str) -> bool:
    """True when one path is the other or lies inside it: `shots[s05].camera` is in `shots[s05]`."""
    shorter, longer = sorted((one, other), key=len)
    return longer == shorter or (longer.startswith(shorter) and longer[len(shorter)] in ".[")


def on_plant(finding: Finding, plant: Plant) -> bool:
    return finding.rule == plant.rule and same_place(finding.path, plant.path)


def hit(plant: Plant, run: Run) -> bool:
    """A hit: the run kept a finding of the planted rule at the planted path."""
    return any(on_plant(each, plant) for each in run.kept)


def false_alarms(run: Run, plants: Sequence[Plant], clean: Sequence[Run]) -> tuple[Finding, ...]:
    """Kept findings that hit no planted defect and that no run on the clean base kept."""
    defects = [plant for plant in plants if plant.kind is PlantKind.DEFECT]
    seen = [each for base in clean for each in base.kept]
    return tuple(
        finding
        for finding in run.kept
        if not any(on_plant(finding, plant) for plant in defects)
        and not any(
            other.rule == finding.rule and same_place(other.path, finding.path) for other in seen
        )
    )


def wilson(hits: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """The Wilson score interval of a proportion; it stays inside 0 to 1 at any count."""
    if n < 1 or not 0 <= hits <= n:
        raise ValueError(f"a proportion needs 0 <= hits <= n and n >= 1, got {hits} of {n}")
    share, spread = hits / n, z * z / n
    centre = (share + spread / 2) / (1 + spread)
    half = z * math.sqrt(share * (1 - share) / n + spread / (4 * n)) / (1 + spread)
    return max(0.0, centre - half), min(1.0, centre + half)


def recall_by_rule(boards: Mapping[str, Sequence[Plant]], runs: Iterable[Run]) -> dict[str, Recall]:
    """Per rule: the planted defects its runs hit, out of every defect run on a board."""
    hits: Counter[str] = Counter()
    trials: Counter[str] = Counter()
    for run in runs:
        if run.board is None:
            continue
        for plant in boards[run.board]:
            if plant.kind is PlantKind.DEFECT:
                trials[plant.rule] += 1
                hits[plant.rule] += hit(plant, run)
    return {
        rule: Recall(rule, hits[rule], n, *wilson(hits[rule], n))
        for rule, n in sorted(trials.items())
    }


def krippendorff_alpha(units: Sequence[Sequence[str | None]]) -> float | None:
    """Nominal alpha over units, each the values its coders gave, None where one gave none.
    None when the pairable values hold a single category, where alpha is undefined."""
    coincidence: defaultdict[tuple[str, str], float] = defaultdict(float)
    for unit in units:
        values = [value for value in unit if value is not None]
        if len(values) < 2:
            continue
        for first, second in permutations(values, 2):
            coincidence[first, second] += 1 / (len(values) - 1)
    totals: defaultdict[str, float] = defaultdict(float)
    for (first, _), weight in coincidence.items():
        totals[first] += weight
    n = sum(totals.values())
    expected = sum(totals[c] * totals[k] for c in totals for k in totals if c != k)
    if expected == 0:
        return None
    observed = sum(weight for (c, k), weight in coincidence.items() if c != k)
    return 1 - (n - 1) * observed / expected


def alpha_over_runs(runs: Sequence[Run], rule: str | None = None) -> float | None:
    """Alpha of the repeat runs: a unit is a rule on a board (or the clean base), the coders are
    the runs of that board in order; with `rule`, only that rule's units."""
    by_board: dict[str | None, list[Run]] = {}
    for run in runs:
        by_board.setdefault(run.board, []).append(run)
    units = []
    for board_runs in by_board.values():
        rules = sorted({name for run in board_runs for name in run.results})
        for name in rules:
            if rule is None or name == rule:
                units.append([run.results.get(name) for run in board_runs])
    return krippendorff_alpha(units)


def score(boards: Mapping[str, Sequence[Plant]], runs: Sequence[Run]) -> Score:
    """What one round gives: recall per rule, false alarms by board, invented quotes, alpha."""
    clean = [run for run in runs if run.board is None]
    alarms = tuple(
        (run.board, finding)
        for run in runs
        if run.board is not None
        for finding in false_alarms(run, boards[run.board], clean)
    )
    return Score(
        recall=recall_by_rule(boards, runs),
        false_alarms=alarms,
        invented_quotes=sum(run.withdrawn for run in runs),
        alpha=alpha_over_runs(runs),
    )
