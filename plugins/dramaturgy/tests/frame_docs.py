"""What the frame tests share: first and last frame assets for harbour-morning and shots on them."""

from __future__ import annotations

FRAME_ASSET = {
    "id": "frame-1",
    "kind": "first frame",
    "brief": "The fisherman at the end of the pier, hands on the rope, dawn light on the water.",
    "depends_on": ["fisherman-ref"],
    "source": "generate",
}
WITH_FRAME = {"assets": lambda old: [*old, {**FRAME_ASSET}]}
# Shot s02 of harbour-morning opens on the frame.
ON_FRAME = {**WITH_FRAME, "shots[1].first_frame": "frame-1"}
# A last frame is an edit of the first frame, so it starts from that frame.
LAST_FRAME_ASSET = {
    "id": "frame-2",
    "kind": "last frame",
    "brief": "The fisherman has made the rope fast to the bollard, the boat held at the pier.",
    "depends_on": ["frame-1"],
    "source": "generate",
}
WITH_LAST_FRAME = {"assets": lambda old: [*old, {**FRAME_ASSET}, {**LAST_FRAME_ASSET}]}
# Shot s02 opens on the first frame and ends on the last.
ON_BOTH_FRAMES = {
    **WITH_LAST_FRAME,
    "shots[1].first_frame": "frame-1",
    "shots[1].last_frame": "frame-2",
}
