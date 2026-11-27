"""The three ways shot s02 of harbour-morning ends on a picture, for the tests of the export."""

from __future__ import annotations

from export_docs import Json
from face_view_docs import combined
from frame_docs import LAST_FRAME_ASSET, ON_BOTH_FRAMES, ON_FRAME

H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}
# Shot s03 opens on this frame, which shot s02 can end on; a shot on a frame continues from none.
NEXT_FRAME_ASSET: Json = {
    "id": "frame-3",
    "kind": "first frame",
    "brief": "The fisherman beside the small blue boat at the foot of the pier, rope over his arm.",
    "depends_on": ["fisherman-ref"],
    "source": "generate",
}
OPENS_THE_NEXT_SHOT: Json = {
    "assets": lambda old: [*old, {**NEXT_FRAME_ASSET}],
    "shots[2].first_frame": "frame-3",
    "shots[2].transition": "cut",
    "shots[2].continuity_from": None,
}
# A last frame drawn from the plates, like a first frame, and not as an edit of the first frame.
PLATES_LAST_FRAME: Json = {**LAST_FRAME_ASSET, "depends_on": ["harbour-plate", "fisherman-ref"]}

# Shot s02 opens on frame-1 and ends on an edit of it, frame-2.
ENDS_ON_AN_EDIT: Json = ON_BOTH_FRAMES
# Shot s02 ends on the first frame of shot s03.
ENDS_ON_THE_NEXT_FRAME: Json = combined(
    ON_FRAME, OPENS_THE_NEXT_SHOT, {"shots[1].last_frame": "frame-3"}
)
# Shot s02 ends on frame-2, which starts from the plates.
ENDS_ON_PLATES: Json = combined(
    ON_FRAME,
    {"assets": lambda old: [*old, {**PLATES_LAST_FRAME}], "shots[1].last_frame": "frame-2"},
)
