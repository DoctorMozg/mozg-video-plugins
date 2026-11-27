"""What a plan tells the physical judge beyond the prompt: where each face's eyes go, and the
blockouts of the set, which the judge holds a picture's furniture against.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.blockout_scene import ISO_VIEW, blockout_file
from dramakit.export_context import ExportContext
from dramakit.export_eyeline import Gaze
from dramakit.export_model import JsonObject

LOG = logging.getLogger(__name__)

# The fields of a person that come before `eyes` in the contract's order.
_BEFORE_EYES = ("name", "height_cm", "wears", "face")


def mark_eyes(shows: JsonObject, gazes: Sequence[Gaze]) -> None:
    """Gives each person of `shows` whom a gaze names the `eyes` of that gaze."""
    eyes = {each.name: each.eyes.value for each in gazes}
    people = shows.get("people")
    if not isinstance(people, list):
        return
    for index, person in enumerate(people):
        if isinstance(person, dict) and (found := eyes.get(str(person.get("name")))) is not None:
            people[index] = _with_eyes(person, found)


def _with_eyes(person: JsonObject, eyes: str) -> JsonObject:
    marked: JsonObject = {}
    placed = False
    for key, value in person.items():
        if not placed and key not in _BEFORE_EYES:
            marked["eyes"] = eyes
            placed = True
        marked[key] = value
    if not placed:
        marked["eyes"] = eyes
    return marked


def mark_blockouts(
    ctx: ExportContext, shows: JsonObject, place_id: str | None, view_id: str | None
) -> None:
    """Names under `shows.place` the blockouts drawn of the place: from above, and from the plan
    camera of the view `view_id`; a blockout not drawn yet is left out, as is a run with no folder.
    """
    place = shows.get("place")
    folder = ctx.folders.package
    if not isinstance(place, dict) or place_id is None or folder is None:
        return
    found: JsonObject = {}
    camera = _plan_camera(ctx, view_id)
    for key, view in (("iso", ISO_VIEW), ("camera", camera)):
        relative = None if view is None else blockout_file(place_id, view)
        if relative is not None and (folder / relative).is_file():
            found[key] = ctx.folders.file_marker(relative)
    if found:
        LOG.debug("the judge of %s holds the set against %s", place_id, ", ".join(found))
        place["blockouts"] = found


def _plan_camera(ctx: ExportContext, view_id: str | None) -> str | None:
    asset = next((each for each in ctx.package.assets if each.id == view_id), None)
    return None if asset is None or asset.place_view is None else asset.place_view.plan_camera
