"""Audio cues and overlays as the package stores them, to add to or swap into an example."""

from __future__ import annotations

from typing import Any

Json = dict[str, Any]
Edits = dict[str, object]


def cue_doc(
    cue_id: str,
    kind: str = "sfx",
    *,
    shot: str | None = None,
    within: Json | None = None,
    source: str | None = "generate",
    intent: str | None = "a gull cries",
    file: str | None = None,
) -> Json:
    """One audio cue; a field given as None stays out of the record."""
    fields = {
        "id": cue_id,
        "kind": kind,
        "shot_id": shot,
        "range_s": within,
        "intent": intent,
        "source": source,
        "file": file,
    }
    return {name: value for name, value in fields.items() if value is not None}


def overlay_doc(
    overlay_id: str,
    *,
    shot: str | None = None,
    within: Json | None = None,
    kind: str = "on_screen_text",
    text: str = "Week 1",
) -> Json:
    """One overlay; a field given as None stays out of the record."""
    fields = {"id": overlay_id, "kind": kind, "text": text, "shot_id": shot, "range_s": within}
    return {name: value for name, value in fields.items() if value is not None}


def adding(section: str, *records: Json) -> Edits:
    """The edit that appends records to a list of the example, whatever it holds."""
    return {section: lambda old: [*old, *records]}


def only(section: str, *records: Json) -> Edits:
    """The edit that swaps a list of the example for these records."""
    return {section: list(records)}
