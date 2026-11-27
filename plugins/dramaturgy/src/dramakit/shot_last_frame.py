"""How the picture a shot ends on is made, which the export and the request context both tell."""

from __future__ import annotations

from enum import StrEnum

from dramakit.package import Package, Shot


class LastFrameForm(StrEnum):
    """The three ways a shot gets its last picture; the words are those of the plan contract."""

    EDIT = "edit"
    NEXT_SHOT = "next_shot"
    PLATES = "plates"


def last_frame_form(package: Package, shot: Shot) -> LastFrameForm | None:
    """None for a shot that ends on no picture, and for one that names a picture which is neither
    a last frame nor the first frame of another shot.
    """
    name = shot.last_frame
    if name is None:
        return None
    asset = next((each for each in package.assets if each.id == name), None)
    if asset is None:
        return None
    if asset.is_last_frame:
        # The edit starts from the first frame of its own shot, so that picture is named first.
        edits = shot.first_frame is not None and asset.depends_on[:1] == (shot.first_frame,)
        return LastFrameForm.EDIT if edits else LastFrameForm.PLATES
    if asset.is_first_frame and any(
        other.first_frame == name for other in package.shots if other.id != shot.id
    ):
        return LastFrameForm.NEXT_SHOT
    return None
