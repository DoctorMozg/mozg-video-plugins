"""The camera words of a shot, in the form the plan checks compare them."""

from __future__ import annotations

from dramakit.package import Shot
from dramakit.plan_text import compared


def size_of(shot: Shot) -> str | None:
    """The camera size of the shot as the checks compare it; None when it names none."""
    return None if shot.camera is None else compared(shot.camera.size)


def movement_of(shot: Shot) -> str | None:
    """The camera movement of the shot as the checks compare it; None when it names none."""
    return None if shot.camera is None else compared(shot.camera.movement)
