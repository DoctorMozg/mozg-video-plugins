"""The generated ambience beds of a package: one sound request for each, as long as the bed
plays under its location."""

from __future__ import annotations

import logging
import math
from itertools import groupby
from typing import Final

from dramakit.export_context import PlanContext
from dramakit.export_index import Indexed
from dramakit.export_model import needed
from dramakit.export_requests import DEFAULT_PRIORITY, Request, RequestKind
from dramakit.export_text import capitalised, comma_list, optional_sentence
from dramakit.families import SoundDefaults
from dramakit.package import AudioCue, Location
from dramakit.package_terms import Provision
from dramakit.profiles_media import SoundProfile
from dramakit.shot_list import main_line
from dramakit.text import counted
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# A bed lies under dialogue and the score, so it asks for neither; UNTESTED on a generated bed.
CLOSING: Final = "No voices, no music."


def build_sound(ctx: PlanContext) -> tuple[Request, ...]:
    """One sound request for each bed whose source is generate, in the order of the package."""
    beds = [
        cue
        for cue in ctx.index.cues
        if cue.part.bed is not None and cue.part.source is Provision.GENERATE
    ]
    if not beds:
        return ()
    profile = ctx.subject.catalog.profiles.sound
    if profile is None:
        ctx.tally.problem(
            f"{beds[0].path}.source",
            f"the plugin ships no sound profile, so the plan cannot make "
            f"{counted(len(beds), 'ambience bed')}",
        )
        return ()
    made = [_request(ctx, cue, profile) for cue in beds]
    requests = tuple(request for request in made if request is not None)
    LOG.info("%d of %d generated beds have a sound request", len(requests), len(beds))
    return requests


def _request(ctx: PlanContext, cue: Indexed[AudioCue], profile: SoundProfile) -> Request | None:
    part = cue.part
    if not ctx.ids.claim(part.id, cue.path):
        return None
    if part.shot_id is not None or part.range_s is not None:
        ctx.tally.problem(
            f"{cue.path}.bed",
            "a bed plays under every scene of its location, so it takes no shot_id or range_s",
        )
        return None
    place = ctx.package.location(str(part.bed))
    seconds = None if place is None else _bed_seconds(ctx, cue, place.id)
    if place is None or seconds is None:
        ctx.tally.problem(
            f"{cue.path}.bed", f"no scene is at {part.bed}, so the bed has nowhere to play"
        )
        return None
    if not profile.length_s.contains(seconds):
        ctx.tally.problem(
            f"{cue.path}.source",
            f"the bed of {place.id} plays {seconds} s, and {profile.name} makes "
            f"{profile.length_s} s in one call; supply it as a file, with source user or library",
        )
        return None
    return Request(
        id=part.id,
        kind=RequestKind.SOUND,
        endpoint=profile.endpoint,
        input={"prompt": bed_prompt(place, part.intent), "seconds_total": seconds},
        origin=cue.path,
        expect={"duration_s": seconds, "has_audio": True},
        links={"cue_id": part.id},
        priority=DEFAULT_PRIORITY,
    )


def bed_prompt(place: Location, intent: str | None) -> str:
    """The place and its hour, what is heard there, and the closing that keeps voices out."""
    named = comma_list((place.name, place.time_of_day))
    said = [*optional_sentence(named), *optional_sentence(intent)]
    return " ".join([*(capitalised(each) for each in said), CLOSING])


def _bed_seconds(ctx: PlanContext, cue: Indexed[AudioCue], location_id: str) -> int | None:
    """The whole seconds of sound the bed needs: each run of its location's shots on the cut, with
    the lead before a run entered from elsewhere and the tail after one left for elsewhere; None
    when the location has no shot on the cut.
    """
    where = {scene.id: scene.location_id for scene in ctx.package.scenes}
    runs = [
        (place, sum(each.shot.planned_s for each in shots))
        for place, shots in groupby(
            main_line(ctx.package), key=lambda each: where.get(each.shot.scene_id)
        )
    ]
    if not any(place == location_id for place, _ in runs):
        return None
    sound = _defaults(ctx, f"{cue.path}.bed")
    lead = 0.0 if sound is None else sound.bed_lead_s
    tail = 0.0 if sound is None else sound.bed_tail_s
    total = 0.0
    for index, (place, length) in enumerate(runs):
        if place != location_id:
            continue
        # The lead and tail per run are an assumption about the conform, UNTESTED on a cut.
        total += length + (lead if index > 0 else 0) + (tail if index < len(runs) - 1 else 0)
    LOG.debug("%s: the bed of %s plays %.3f s", cue.path, location_id, total)
    return math.ceil(total - EPSILON)


def _defaults(ctx: PlanContext, path: str) -> SoundDefaults | None:
    params = needed(
        ctx.tally,
        path,
        lambda: ctx.subject.params,
        "how far the bed runs past a cut is not known",
    )
    return None if params is None else params.sound
