"""Frames of shot s02 of harbour-morning that start from the place plate before the person, which
is the order that brings a close frame out wide; what the tests of the close frames share.
"""

from __future__ import annotations

from export_docs import MARA, MARA_PLATE, Json, adding
from face_view_docs import combined, turned, with_views
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET

PLACE = "@ref:harbour-plate"
FISHERMAN = "@ref:fisherman-ref"
MARA_SHEET = "@ref:mara-ref"
PROP_SHEET = "@ref:boat-sheet"
FRONT_VIEW = "@file:media/plates/fisherman-ref-front.png"

PLACE_FIRST = ["harbour-plate", "fisherman-ref"]
# The fisherman faces the camera, so the front view of his face goes with his sheet.
FRONT_VIEW_OF_THE_FISHERMAN: Json = combined(with_views("front"), turned("camera", "front"))
BOAT_SHEET: Json = {
    "id": "boat-sheet",
    "kind": "prop sheet",
    "subject_id": "boat",
    "brief": "The small blue boat, side view.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}
NOBODY_IN_SHOT: Json = {"shots[1].characters": [], "shots[1].staging.subjects": []}
# Mara stands beside the fisherman in shot s02 and has a plate of her own.
BOTH_PEOPLE: Json = combined(
    adding("characters", MARA),
    adding("assets", MARA_PLATE),
    {
        "shots[1].characters": ["fisherman", "mara"],
        "shots[1].staging.subjects": lambda old: [
            *old,
            {"id": "mara", "screen": "right", "facing": "left"},
        ],
    },
)


def sized(size: str | None, shot: int = 1) -> Json:
    """Edits that give a shot a camera size, or none; shot s02 unless another is named."""
    return {f"shots[{shot}].camera.size": size}


def opens_on(*sources: str) -> Json:
    """Shot s02 opens on a first frame that starts from the sources in the order named."""
    first = {**FRAME_ASSET, "depends_on": list(sources)}
    return {"assets": lambda old: [*old, first], "shots[1].first_frame": "frame-1"}


def ends_on(*sources: str, opened_from: tuple[str, ...] = ("fisherman-ref",)) -> Json:
    """Shot s02 ends on a last frame that starts from the sources in the order named, and opens on
    a first frame that starts from `opened_from`.
    """
    first = {**FRAME_ASSET, "depends_on": list(opened_from)}
    last = {**LAST_FRAME_ASSET, "depends_on": list(sources)}
    return {
        "assets": lambda old: [*old, first, last],
        "shots[1].first_frame": "frame-1",
        "shots[1].last_frame": "frame-2",
    }
