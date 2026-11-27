"""Edits for the tests of joined shots: the second and third shot of the example."""

from __future__ import annotations

from ledger_docs import Edits, Json, level, restaged, staging, tracked

# The door as the second shot ends and as the third starts, which a join compares.
CLOSED = {"shots[1].end_state": "The door is closed."}
NOT_CLOSED = {"shots[2].start_state": "The door is not closed."}
NO_STATES = {"shots[1].end_state": None, "shots[2].start_state": None}


def joined(before: Json | None, after: Json | None) -> Edits:
    """The second and third shot of the example, the third continuing the second, staged so."""
    return restaged(None, before, after, None)


def same_side(before: tuple[Json, ...], after: tuple[Json, ...]) -> Edits:
    return joined(staging("a", *before), staging("a", *after))


def levels(before: int | None, after: int | None) -> Edits:
    return tracked(
        None,
        [level("boat", "condition", before)] if before is not None else None,
        [level("boat", "condition", after)] if after is not None else None,
        None,
    )
