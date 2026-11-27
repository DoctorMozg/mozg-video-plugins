"""The gift-box set that a lamp kept coming back into, as edits of the harbour example: the place
is lit from above, its words say the lamp is out of frame, and the owner wants no lamp.
"""

from __future__ import annotations

from document_edits import Json
from frame_docs import FRAME_ASSET

BOX_SPEC = (
    "giant lidless gift box about eight metres wide with tall red satin-lined walls and a huge "
    "gold satin bow at its back, on a glossy black studio floor"
)
BOX_LIGHT = "one hard white light from directly above like a jewellery case, its lamp out of frame"
ABOVE = "Above the box there is only empty black darkness."
LAMP_OUT: Json = {"what": "lamp", "instead": ABOVE}

GIFT_BOX: Json = {
    "locations[0].spec": BOX_SPEC,
    "locations[0].lighting": f"{BOX_LIGHT}, black darkness around",
    "locations[0].light": [{"source": "one hard white light from directly above", "side": "above"}],
    "assets[0].brief": f"Gift box set, seen from camera side a: {BOX_SPEC}, night, {BOX_LIGHT}.",
}
KEPT_OUT: Json = {**GIFT_BOX, "locations[0].keep_out": [LAMP_OUT]}

FRAME_WITH_LAMP: Json = {
    **FRAME_ASSET,
    "brief": (
        "The opening frame of a take in the gift box set, framed from the chest up: the "
        "fisherman standing alone inside the giant lidless gift box, facing the camera. One hard "
        "white light from directly above, its lamp out of frame, lights the faces and hair, "
        "black darkness around the box."
    ),
}
FRAME_ON_S02: Json = {
    "assets": lambda old: [*old, {**FRAME_WITH_LAMP}],
    "shots[1].first_frame": "frame-1",
}
