"""Face views of the harbour fisherman, and shots that turn him: what the face view tests share."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from export_docs import Json, adding

SHEET = "fisherman-ref"
# The shot s02 of the harbour package opens on a frame; shot s03 takes references.
OPENING_SHOT = 1
REFERENCE_SHOT = 2


def view_file(view: str, sheet: str = SHEET) -> str:
    return f"media/plates/{sheet}-{view}.png"


def view_marker(view: str, *, sheet: str = SHEET) -> str:
    return f"@file:{view_file(view, sheet)}"


def face_view(view: str, *, of: str = "fisherman", sheet: str = SHEET) -> Json:
    """The asset `faces crop` adds for one view of a sheet."""
    return {
        "id": f"{sheet}-{view}",
        "kind": "face view",
        "subject_id": of,
        "depends_on": [sheet],
        "source": "user",
        "file": view_file(view, sheet),
        "generated": True,
        "view": view,
    }


def with_views(*views: str) -> Json:
    return adding("assets", *(face_view(view) for view in views))


def turned(facing: str, turn: str | None = None, *, shot: int = OPENING_SHOT) -> Json:
    """Edits that stage the fisherman of a shot facing a side, turned as the turn says."""
    where = f"shots[{shot}].staging.subjects[0]"
    edits: Json = {f"{where}.facing": facing}
    if turn is not None:
        edits[f"{where}.turn"] = turn
    return edits


def combined(*parts: Json) -> Json:
    """Edits that make all the parts; parts that add to one section add one after the other."""
    merged: Json = {}
    for part in parts:
        for path, value in part.items():
            before = merged.get(path)
            merged[path] = _after(before, value) if callable(before) and callable(value) else value
    return merged


def _after(first: Callable[[Any], Any], second: Callable[[Any], Any]) -> Callable[[Any], Any]:
    return lambda old: second(first(old))
