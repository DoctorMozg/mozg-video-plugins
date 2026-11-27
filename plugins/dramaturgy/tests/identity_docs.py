"""An identity master for the fisherman of the harbour example, as edits."""

from __future__ import annotations

from look_docs import TOWN, Edits, Json, look_plate

MASTER_FILE = "assets/fisherman.png"
# The photo the user gives; a master drawn from it is `generated_master`.
PHOTO_MASTER: Json = {
    "id": "fisherman-master",
    "kind": "identity master",
    "subject_id": "fisherman",
    "source": "user",
    "file": MASTER_FILE,
}
GENERATED_MASTER: Json = {
    "id": "fisherman-master",
    "kind": "identity master",
    "subject_id": "fisherman",
    "source": "generate",
    "brief": "The fisherman, head and shoulders, plain grey ground.",
}
GARMENT: Json = {
    "id": "suit-crop",
    "kind": "garment",
    "subject_id": TOWN["id"],
    "source": "user",
    "file": "assets/suit.png",
}


def with_assets(*assets: Json) -> Edits:
    """The edit that lists these assets after those of the example."""
    return {"assets": lambda old: [*old, *assets]}


def town_from_master(master: Json = PHOTO_MASTER, *start: Json) -> Edits:
    """The master, the starts given and the town look drawn from them, worn in s02."""
    plate = look_plate(TOWN, depends_on=[master["id"], *(each["id"] for each in start)])
    return {**with_assets(master, *start, plate), "shots[1].looks": [TOWN["id"]]}
