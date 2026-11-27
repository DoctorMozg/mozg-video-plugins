"""What a rework changed, layer by layer: the stages of the package against its snapshot."""

from __future__ import annotations

import difflib
import json
from collections.abc import Mapping, Sequence
from typing import TypeGuard

from dramakit.stages import STAGES

_SHOWN = 80
_SCRIPT_LINES = 40

Layers = dict[str, list[str]]


def layer_changes(before: Mapping[str, object], after: Mapping[str, object]) -> Layers:
    """The changes of each stage's parts, keyed by stage name; an untouched stage holds none."""
    return {
        stage.name: [
            line
            for part in stage.parts
            for line in _changes(part.path, _at(before, part.path), _at(after, part.path))
        ]
        for stage in STAGES
    }


def script_lines(before: str | None, after: str | None) -> list[str]:
    """A unified diff of the script file, cut short with a count of what is left out."""
    lines = list(
        difflib.unified_diff(
            (before or "").splitlines(),
            (after or "").splitlines(),
            "before",
            "after",
            lineterm="",
            n=0,
        )
    )
    if len(lines) > _SCRIPT_LINES:
        lines = [*lines[:_SCRIPT_LINES], f"... {len(lines) - _SCRIPT_LINES} more diff lines"]
    return lines


def _at(document: Mapping[str, object], path: str) -> object:
    held: object = document
    for name in path.split("."):
        if not isinstance(held, Mapping) or name not in held:
            return None
        held = held[name]
    return held


def _shown(value: object) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= _SHOWN else text[: _SHOWN - 3] + "..."


def _changes(path: str, old: object, new: object) -> list[str]:
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        return [
            line
            for key in [*old, *(k for k in new if k not in old)]
            for line in _changes(f"{path}.{key}", old.get(key), new.get(key))
        ]
    if _by_id(old) and _by_id(new):
        return _changes_by_id(path, old, new)
    if old is None:
        return [f"{path}: added {_shown(new)}"]
    if new is None:
        return [f"{path}: removed (was {_shown(old)})"]
    return [f"{path}: {_shown(old)} -> {_shown(new)}"]


def _by_id(value: object) -> TypeGuard[list[dict[str, object]]]:
    return (
        isinstance(value, list)
        and all(isinstance(each, dict) and isinstance(each.get("id"), str) for each in value)
        and len({each["id"] for each in value}) == len(value)
    )


def _changes_by_id(
    path: str, old: Sequence[dict[str, object]], new: Sequence[dict[str, object]]
) -> list[str]:
    before = {each["id"]: each for each in old}
    after = {each["id"]: each for each in new}
    lines = [f"{path}[{name}]: removed" for name in before if name not in after]
    for name, item in after.items():
        if name not in before:
            lines.append(f"{path}[{name}]: added")
        else:
            lines.extend(_changes(f"{path}[{name}]", before[name], item))
    if [e["id"] for e in old if e["id"] in after] != [e["id"] for e in new if e["id"] in before]:
        lines.append(f"{path}: order changed")
    return lines
