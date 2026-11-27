"""What the owner wants out of the pictures, applied to the requests of a plan: every prompt loses
the clauses that name a kept-out thing and says what is there, and the request carries the entries
for the checks after it.
"""

from __future__ import annotations

import logging
from dataclasses import replace

from dramakit.export_context import PlanContext
from dramakit.export_model import JsonObject
from dramakit.export_requests import Request
from dramakit.keep_out import KeepOut, merged, named_in, scrub
from dramakit.package import Package, Shot

LOG = logging.getLogger(__name__)


def apply_keep_out(ctx: PlanContext, requests: list[Request]) -> list[Request]:
    """The requests with the prompt of each cleared of what its place, scene and shot keep out."""
    return [_cleared(ctx, request) for request in requests]


def _cleared(ctx: PlanContext, request: Request) -> Request:
    entries = _entries_of(ctx.package, request)
    if not entries:
        return request
    prompt = request.input.get("prompt")
    changed = request.input
    if isinstance(prompt, str) and named_in(prompt, entries):
        cleared = scrub(prompt, entries)
        names = ", ".join(each.what for each in named_in(prompt, entries))
        ctx.tally.note(
            request.origin,
            f"the prompt of {request.id} named {names}, which is kept out, so the clauses that "
            "name it are cut and the sentence of what is there is said instead",
        )
        changed = {**request.input, "prompt": cleared}
    return replace(request, input=changed, shows=_shown(request.shows, entries), keep_out=entries)


def _shown(shows: JsonObject, entries: tuple[KeepOut, ...]) -> JsonObject:
    """The words of the place in `shows` without what it keeps out, so no judge looks for it."""
    place = shows.get("place")
    if not isinstance(place, dict):
        return shows
    words: JsonObject = {}
    for key, value in place.items():
        if not isinstance(value, str):
            words[key] = value
            continue
        left = scrub(value, entries, say_instead=False)
        if left:
            words[key] = left
    return {**shows, "place": words}


def _entries_of(package: Package, request: Request) -> tuple[KeepOut, ...]:
    shot_id = request.links.get("shot_id")
    if shot_id is not None:
        shot = package.shot(shot_id)
        return () if shot is None else _of_shots(package, [shot])
    asset = next(
        (each for each in package.assets if each.id == request.links.get("asset_id")), None
    )
    if asset is None:
        return ()
    if asset.is_frame:
        opened = [each for each in package.shots if asset.id in (each.first_frame, each.last_frame)]
        return _of_shots(package, opened)
    place = package.location(asset.subject_id or "")
    return () if place is None else place.keep_out


def _of_shots(package: Package, shots: list[Shot]) -> tuple[KeepOut, ...]:
    layers: list[tuple[KeepOut, ...]] = []
    for shot in shots:
        scene = package.scene(shot.scene_id)
        place = None if scene is None else package.location(scene.location_id or "")
        layers.append(() if place is None else place.keep_out)
        layers.append(() if scene is None else scene.keep_out)
        layers.append(shot.keep_out)
    return merged(*layers)
