"""Whether a shot is held so tight that its picture shows part of a person or none of their face."""

from __future__ import annotations

from collections.abc import Collection, Sequence

from dramakit.export_first_frame import opens_on_a_picture
from dramakit.package import Shot
from dramakit.package_terms import Face
from dramakit.place_view import PlaceSize, PlaceView
from dramakit.shot_picture import Pictured
from dramakit.text import spelling_key


def is_tight(shot: Shot, close_sizes: Collection[str], people: Sequence[Pictured]) -> bool:
    """A close size, an insert, or a picture whose people all have their faces cut off by the
    frame: what such a frame shows is a part of a figure, so its inputs must show no more.
    """
    camera = shot.camera
    close = {spelling_key(word) for word in close_sizes}
    if camera is not None and camera.size is not None and spelling_key(camera.size) in close:
        return True
    if shot.is_insert:
        return True
    return bool(people) and all(each.face is Face.OUT_OF_FRAME for each in people)


def leaves_set_unseen(shot: Shot, tight: bool, view: PlaceView | None) -> bool:
    """Whether a tight take is sent no picture of its set: only a close view of the place fits a
    tight frame, and a first frame drawn over the plate stands in for one.
    """
    close = view is not None and view.size is PlaceSize.CLOSE
    return tight and not opens_on_a_picture(shot) and not close
