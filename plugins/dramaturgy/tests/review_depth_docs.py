"""The depth table of the review skill and the plan the command prints, read into plain values."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from skill_docs import SKILLS_DIR

EVALUATORS = SKILLS_DIR / "drama-review" / "references" / "evaluators.md"
HEADING = "## Depth by runtime"

# The columns of the table that give the passes, with the modes of the brief each one speaks for.
MODE_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "Generated and mixed": ("generated", "mixed"),
    "Footage": ("footage",),
}
NO_AUDITION = "none"

_CLASS = re.compile(r"(\d+) s")
_NAME = re.compile(r"`([a-z-]+)`")
_PLAN_LINES = (
    ("class", re.compile(r"class (\d+) s \(brief\.runtime_s ([\d.]+)\)")),
    ("pass", re.compile(r"pass ([a-z-]+): \d+ rules?: (\S+)")),
    (
        "idle",
        re.compile(r"idle ([A-Z]{3}-\d{3}) \(([a-z-]+)\): (.+), so not_applicable with no judge"),
    ),
    ("rules", re.compile(r"all rules: (\S*)")),
    ("runs", re.compile(r"judge runs: (\d+)")),
    ("audition", re.compile(r"audition: (.+)")),
)

Lines = dict[str, list[tuple[str, ...]]]


@dataclass(frozen=True)
class Row:
    """A row of the table: a runtime class, its passes for each mode and its audition."""

    seconds: int
    passes: Mapping[str, tuple[str, ...]]
    audition: str


@dataclass(frozen=True)
class Plan:
    """What `dramakit review plan` printed, line by line."""

    seconds: int
    runtime_s: float
    passes: tuple[str, ...]
    rules: tuple[str, ...]
    judge_runs: int
    audition: str | None


def depth_rows(text: str) -> tuple[Row, ...]:
    """The rows of the first table under 'Depth by runtime'; the shape it must have is checked."""
    lines = text.splitlines()
    if HEADING not in lines:
        raise ValueError(f"the text has no heading {HEADING!r}")
    section = lines[lines.index(HEADING) + 1 :]
    end = next((number for number, line in enumerate(section) if line.startswith("## ")), None)
    table = [line for line in section[:end] if line.startswith("|")]
    if len(table) < 3:
        raise ValueError(f"the section {HEADING!r} holds no table with a row")
    head, _, *rows = ([cell.strip() for cell in line.strip("|").split("|")] for line in table)
    expected = ["Runtime class", *MODE_COLUMNS, "Audition"]
    if head != expected:
        raise ValueError(f"the table has the columns {head}, not {expected}")
    return tuple(_row(cells) for cells in rows)


def _row(cells: list[str]) -> Row:
    seconds = _CLASS.fullmatch(cells[0])
    if seconds is None:
        raise ValueError(f"{cells[0]!r} is not a runtime class such as '30 s'")
    passes: dict[str, tuple[str, ...]] = {}
    for modes, cell in zip(MODE_COLUMNS.values(), cells[1:-1], strict=True):
        for mode in modes:
            passes[mode] = tuple(_NAME.findall(cell))
    return Row(int(seconds.group(1)), passes, cells[-1])


def read_plan(text: str) -> Plan:
    """The plan from the text of `dramakit review plan`; a line of an unknown kind raises."""
    found = _classified(text)
    seconds, runtime = _only(found, "class")
    (rules,) = _only(found, "rules")
    (runs,) = _only(found, "runs")
    audition = found["audition"][0][0] if found["audition"] else None
    return Plan(
        int(seconds),
        float(runtime),
        tuple(name for name, _ in found["pass"]),
        tuple(rules.split(",")) if rules else (),
        int(runs),
        audition,
    )


def _classified(text: str) -> Lines:
    found: Lines = {kind: [] for kind, _ in _PLAN_LINES}
    for line in text.splitlines():
        for kind, pattern in _PLAN_LINES:
            if match := pattern.fullmatch(line):
                found[kind].append(match.groups())
                break
        else:
            raise ValueError(f"the plan has a line of an unknown kind: {line!r}")
    return found


def _only(found: Lines, kind: str) -> tuple[str, ...]:
    if len(found[kind]) != 1:
        raise ValueError(f"the plan has {len(found[kind])} lines of the kind {kind!r}, not one")
    return found[kind][0]
