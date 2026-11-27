"""The labels of a judge's answer: each held to its kind, its unit and its quote, then counted.
Labels are advisory: one that does not hold is named and left out of the count, and nothing here
withdraws a finding or fails the gate.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dramakit.package_artifact import Artifact
from dramakit.package_places import parse_path, path_of, script_place
from dramakit.review_data import LabelKind, LabelUnit
from dramakit.review_findings import Withdrawn, unconfirmed
from dramakit.text import clipped

LOG = logging.getLogger(__name__)

FIELDS = ("kind", "value", "path", "quote")
# The list of the script map whose items a label of each unit names.
_LISTS = {LabelUnit.BEAT: "beats", LabelUnit.FACT: "facts"}
_PIECE = "the piece"


@dataclass(frozen=True)
class LabelReport:
    """How many labels of each kind gave each value, and a line for each label left out."""

    counts: Mapping[str, Mapping[str, int]]
    left_out: tuple[str, ...]

    def lines(self) -> list[str]:
        counted = "; ".join(
            f"{kind} " + ", ".join(f"{value} {number}" for value, number in values.items())
            for kind, values in self.counts.items()
        )
        return [*self.left_out, f"labels: {counted}"]


def count_labels(raw: object, kinds: Sequence[LabelKind], artifact: Artifact) -> LabelReport:
    """The labels of `raw`, the `labels` member of an answer, counted by kind and value in the
    order of the review data; each unit takes one label of a kind.
    """
    counts = {kind.name: dict.fromkeys(kind.values, 0) for kind in kinds}
    if not isinstance(raw, list):
        return LabelReport(counts, ("label left out: labels must be a list",))
    by_name = {kind.name: kind for kind in kinds}
    seen: set[tuple[str, str]] = set()
    left_out: list[str] = []
    for item in raw:
        try:
            kind, value, unit = _label(item, by_name, artifact)
            if (kind, unit) in seen:
                raise Withdrawn(f"a second {kind} label of {unit}")
        except Withdrawn as reason:
            left_out.append(f"label left out {_named(item)}: {reason}")
            continue
        seen.add((kind, unit))
        counts[kind][value] += 1
    LOG.info("labels: %d counted, %d left out", len(seen), len(left_out))
    return LabelReport(counts, tuple(left_out))


def _label(
    item: object, kinds: Mapping[str, LabelKind], artifact: Artifact
) -> tuple[str, str, str]:
    """The kind, value and unit of a label that holds; raises `Withdrawn` with the reason."""
    values = [item.get(key) for key in FIELDS] if isinstance(item, Mapping) else []
    if len(values) != len(FIELDS) or not all(
        isinstance(each, str) and each.strip() for each in values
    ):
        raise Withdrawn(f"needs {', '.join(FIELDS)} as non-empty text")
    name, value, path, quote = (str(each) for each in values)
    kind = kinds.get(name)
    if kind is None:
        raise Withdrawn(f"{name!r} is no label kind; the kinds are {', '.join(kinds) or 'none'}")
    if value not in kind.values:
        raise Withdrawn(f"{value!r} is no value of {name}; the values are {', '.join(kind.values)}")
    unit = _unit(kind.unit, path, artifact)
    problem = unconfirmed(quote, path, artifact)
    if problem is not None:
        raise Withdrawn(problem)
    return name, value, unit


def _unit(unit: LabelUnit, path: str, artifact: Artifact) -> str:
    """The unit a path names, in a form two spellings of one unit share."""
    if unit is LabelUnit.PIECE:
        return _PIECE
    if unit is LabelUnit.LINE:
        place = script_place(path)
        if place is None:
            raise Withdrawn(f"path {path!r} is no line of the script file, written FILE:LINE")
        return f"line {place[1]}"
    steps = parse_path(path)
    wanted = _LISTS[unit]
    if steps is None or len(steps) < 2 or steps[0].keys or steps[0].name != "script":
        raise Withdrawn(f"path {path!r} is no item of script.{wanted}")
    if steps[1].name != wanted or len(steps[1].keys) != 1:
        raise Withdrawn(f"path {path!r} is no item of script.{wanted}")
    return artifact.canonical(path_of(steps[:2]))


def _named(item: object) -> str:
    if not isinstance(item, Mapping):
        return "(not a JSON object)"
    return f"{clipped(str(item.get('kind')), 20)} {clipped(str(item.get('path')), 120)}"
