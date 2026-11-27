"""What the face-source tests share: edits that make shot s02 of the harbour package a face source,
and shots that perform against sound.
"""

from __future__ import annotations

from document_edits import Json
from face_view_docs import OPENING_SHOT, combined
from frame_docs import ON_FRAME

Edits = Json

# The frame is drawn from the plate of the fisherman, who is the only character of the package
# a shot can stage; the opening shot shows him medium, at screen left, facing right.
FACE_SOURCE: Edits = ON_FRAME
NO_SOURCE = "no generated shot opens on a first frame that shows a character with a face reference"
NO_PERFORMER = "no first frame of a synced or lip-sync shot shows a face with a reference"


def sized(size: str | None, *, shot: int = OPENING_SHOT) -> Edits:
    return {f"shots[{shot}].camera.size": size}


def started(text: str | None, *, shot: int = OPENING_SHOT) -> Edits:
    return {f"shots[{shot}].start_state": text}


def lip_synced(*shots: int) -> Edits:
    return {f"shots[{shot}].audio_content": "speech_lipsync" for shot in shots}


def synced(*shots: int) -> Edits:
    return {f"shots[{shot}].song_sync": True for shot in shots}


def framed(
    shot: int,
    *,
    size: str,
    angle: str = "eye level",
    facing: str = "camera",
    turn: str | None = None,
) -> Edits:
    """Edits that frame a shot as a lone fisherman at this size and angle, staged as told."""
    where = f"shots[{shot}]"
    fisherman: Json = {"id": "fisherman", "screen": "center", "facing": facing}
    if turn is not None:
        fisherman["turn"] = turn
    staging: Json = {"camera_side": "a", "subjects": [fisherman]}
    return {
        f"{where}.camera.size": size,
        f"{where}.camera.angle": angle,
        f"{where}.staging": staging,
    }


def on_frame_with(*parts: Edits) -> Edits:
    return combined(FACE_SOURCE, *parts)
