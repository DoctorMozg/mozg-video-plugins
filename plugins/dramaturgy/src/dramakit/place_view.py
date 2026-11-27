"""A view of a place: the side, size and angle a picture of the place is drawn from."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from dramakit.fields import Fields
from dramakit.package_terms import CameraSide


class PlaceSize(StrEnum):
    """How far from the place the view stands."""

    WIDE = "wide"
    MEDIUM = "medium"
    CLOSE = "close"


class PlaceAngle(StrEnum):
    """From which height the view looks."""

    EYE = "eye"
    HIGH = "high"
    LOW = "low"


_ANGLE_WORDS = {
    PlaceAngle.EYE: "at eye level",
    PlaceAngle.HIGH: "from a high angle",
    PlaceAngle.LOW: "from a low angle",
}


# What is near and what is far for each size, so that a generator that is given the base plate
# as a picture still moves the camera. The words are UNTESTED.
_SIZE_WORDS = {
    PlaceSize.WIDE: (
        "The camera is far back with the whole place in view: {faces} fills the middle of the "
        "picture, the ground nearest the camera lies in the foreground and the far end of the "
        "place closes the background."
    ),
    PlaceSize.MEDIUM: (
        "The camera is at a middle distance: {faces} fills the middle of the picture, the "
        "nearest fittings frame it in the foreground and the rest of the place falls away "
        "behind it."
    ),
    PlaceSize.CLOSE: (
        "The camera is near: {faces} fills the middle of the picture, close enough to read its "
        "surface, and the rest of the place is only a glimpse behind it."
    ),
}


@dataclass(frozen=True, kw_only=True)
class PlaceView:
    """Shots staged on `side` of the scene's line of action, at `size` and `angle`, match it."""

    side: CameraSide
    size: PlaceSize
    angle: PlaceAngle
    # The words for what the view looks toward.
    faces: str
    # How this view is lit when that differs from the place, such as daylight on an apron outside
    # a lit cabin; it replaces the place's lighting and light sources wherever the view is shown.
    light: str | None = None
    # The camera of the place's floor plan whose blockout this view is drawn over.
    plan_camera: str | None = None

    def camera(self) -> str:
        """Where the camera stands and what is near and far, for the prompt of its plate."""
        stands = (
            f"The camera stands on side {self.side.value} of the line of action, "
            f"{self.size.value}, {_ANGLE_WORDS[self.angle]}, looking toward {self.faces}."
        )
        return f"{stands} {_SIZE_WORDS[self.size].format(faces=self.faces)}"

    def setting_words(self) -> str:
        """What a take staged from this view says of its place: only what the view shows."""
        return f"{self.faces}, {self.size.value} view {_ANGLE_WORDS[self.angle]}"

    def swapped_sides(self) -> str | None:
        """The line that turns the left and right of a description made from side a; none on a."""
        if self.side is CameraSide.A:
            return None
        return (
            "Left and right in the description below are as seen from side a; from this side "
            "they swap."
        )

    def as_json(self) -> dict[str, str]:
        shown = {
            "side": self.side.value,
            "size": self.size.value,
            "angle": self.angle.value,
            "faces": self.faces,
        }
        if self.light is not None:
            shown["light"] = self.light
        if self.plan_camera is not None:
            shown["plan_camera"] = self.plan_camera
        return shown


def read_place_view(fields: Fields) -> PlaceView:
    return PlaceView(
        side=fields.choice("side", CameraSide),
        size=fields.choice("size", PlaceSize),
        angle=fields.choice("angle", PlaceAngle),
        faces=fields.text("faces"),
        light=fields.maybe_text("light"),
        plan_camera=fields.maybe_text("plan_camera"),
    )
