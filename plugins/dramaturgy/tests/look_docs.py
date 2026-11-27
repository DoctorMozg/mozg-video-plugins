"""Looks for the tests: the fisherman of the harbour example in two outfits, as edits."""

from __future__ import annotations

from typing import Any

Json = dict[str, Any]
Edits = dict[str, object]

DRY: Json = {"id": "fisherman-dry", "outfit": "grey wool jumper, dark trousers"}
TOWN: Json = {"id": "fisherman-town", "outfit": "dark wool suit", "hair": "combed back, no cap"}


def looks_of(*looks: Json, character: int = 0) -> Edits:
    """The edit that gives a character these looks; copies, so that a later edit leaves them be."""
    return {f"characters[{character}].looks": lambda _: [dict(each) for each in looks]}


# The fisherman owns two looks and no shot wears either yet.
LOOKS: Edits = looks_of(DRY, TOWN)

# The second shot of the harbour example words the anchor coat, which any look it names replaces.
CLOTHES_LEFT_OUT: Edits = {"shots[1].action": "A fisherman coils a wet rope on the pier."}


def look_plate(look: Json = TOWN, **changes: object) -> Json:
    """The asset that shows a look, made from the plate of the fisherman; `changes` replace."""
    plate: Json = {
        "id": f"{look['id']}-ref",
        "kind": "character reference",
        "subject_id": look["id"],
        "brief": f"The fisherman in a new outfit, full figure: {look['outfit']}.",
        "depends_on": ["fisherman-ref"],
        "source": "generate",
    }
    return plate | changes


def with_plate(look: Json = TOWN, **changes: object) -> Edits:
    """The edit that lists a look plate after the assets of the example."""
    return {"assets": lambda old: [*old, look_plate(look, **changes)]}
