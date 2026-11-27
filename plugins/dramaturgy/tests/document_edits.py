"""Edits to a decoded package document by path, for a test that needs one field to be wrong."""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

Json = dict[str, Any]

_PATH = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*|\[[0-9]+\])*")
_STEP = re.compile(r"(?P<key>[A-Za-z_]\w*)|\[(?P<index>[0-9]+)\]")


def edited(document: Json, edits: Mapping[str, object]) -> Json:
    """A deep copy of `document` with each path (`shots[0].camera.size`) set to its value.
    A callable value is applied to the old one, a new field is created and `None` unsets one.
    """
    copy = deepcopy(document)
    for path, value in edits.items():
        _apply(copy, path, value)
    return copy


def _steps(path: str) -> list[str | int]:
    if _PATH.fullmatch(path) is None:
        raise ValueError(f"{path!r} is not a path such as shots[0].camera.size")
    return [
        step["key"] if step["key"] is not None else int(step["index"])
        for step in _STEP.finditer(path)
    ]


def _apply(document: Json, path: str, value: object) -> None:
    *parents, last = _steps(path)
    node: Any = document
    try:
        for step in parents:
            node = node[step]
        node[last] = value(_old(node, last)) if callable(value) else value
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"cannot edit {path!r}: {error!r}") from error


def _old(node: list[Any] | Json, step: str | int) -> object:
    """The value at `step`, or None where a dict has no such key yet."""
    if isinstance(node, list):
        return node[int(step)]
    return node.get(str(step))
