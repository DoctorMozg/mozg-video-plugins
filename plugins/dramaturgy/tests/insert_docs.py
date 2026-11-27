"""What the insert tests share: edits that make shots of the example package inserts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

Json = dict[str, Any]


def insert_of(anchor: str, at_s: float = 0, **more: object) -> dict[str, object]:
    """The changes that make a shot of the example an insert `at_s` after the start of `anchor`,
    joined by a cut as an insert must be.
    """
    return {"insert_over": anchor, "at_s": at_s, "transition": "cut", **more}


def synced_of(anchor: str = "s02", at_s: float = 1, **more: object) -> dict[str, object]:
    """The changes that make an insert a close-up made against the sound of its anchor: a take of
    2 s of which the first 1.5 s play, written without sound of its own.
    """
    shown: dict[str, object] = {
        "base_sync": True,
        "take_s": 2,
        "planned_s": 1.5,
        "in_s": 0,
        "out_s": 1.5,
        "audio_content": "none",
    }
    return insert_of(anchor, at_s, **{**shown, **more})


def _added(old: Sequence[Json], inserts: Sequence[Mapping[str, object]]) -> list[Json]:
    """The shots with each insert listed right after its anchor and the inserts already over it,
    and the orders counted again from 1 in that list. An insert is a copy of the first shot that
    is not continued from anywhere, with its own id (`i1`, `i2`, ...), 2 s long unless the
    changes say more. One whose anchor is not in the list goes last.
    """
    first = {
        key: value for key, value in old[0].items() if key not in ("continuity_from", "transition")
    }
    shots = [dict(shot) for shot in old]
    for number, changes in enumerate(inserts, 1):
        insert = {**first, "id": f"i{number}", "planned_s": 2, **changes}
        near = [
            place
            for place, shot in enumerate(shots)
            if insert["insert_over"] in (shot["id"], shot.get("insert_over"))
        ]
        shots.insert(near[-1] + 1 if near else len(shots), insert)
    return [{**shot, "order": place} for place, shot in enumerate(shots, 1)]


def with_inserts(*inserts: Mapping[str, object]) -> dict[str, object]:
    """The edit that puts the inserts after the shots of the example."""
    return {"shots": lambda old: _added(old, inserts)}


def covered(edits: Mapping[str, object], *inserts: Mapping[str, object]) -> dict[str, object]:
    """The plan edit `edits` (which swaps the shots for its own) with the inserts after them."""
    shots = edits["shots"]
    assert isinstance(shots, list)
    return {**edits, "shots": _added(shots, inserts)}
