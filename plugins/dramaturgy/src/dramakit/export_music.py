"""The music of a package: one request for each music cue the plan has to compose."""

from __future__ import annotations

import logging

from dramakit.export_context import PlanContext
from dramakit.export_index import Indexed
from dramakit.export_media_prompts import compose_music_prompt
from dramakit.export_model import needed
from dramakit.export_requests import DEFAULT_PRIORITY, Request, RequestKind, priority_of
from dramakit.export_text import tidy_number
from dramakit.package import AudioCue
from dramakit.package_terms import CueKind, Origin, Provision
from dramakit.plan_cues import blocked_by
from dramakit.profiles_media import MusicProfile
from dramakit.text import counted

LOG = logging.getLogger(__name__)

_MS_PER_SECOND = 1000


def build_music(ctx: PlanContext) -> tuple[Request, ...]:
    """The music requests in the order of the package; every cue without one says why."""
    wanted = []
    for cue in ctx.index.cues:
        if cue.part.kind is CueKind.MUSIC and cue.part.source is Provision.GENERATE:
            wanted.append(cue)
        # A generated bed is a request of its own, and the sound exporter answers for it.
        elif cue.part.bed is None or cue.part.source is not Provision.GENERATE:
            ctx.tally.leave_out(cue.path, _why_not(ctx, cue.part))
    if not wanted:
        return ()
    profile = needed(
        ctx.tally,
        "brief.music_profile",
        lambda: ctx.subject.music,
        f"the plan cannot compose {counted(len(wanted), 'music cue')}",
    )
    if profile is None:
        return ()
    made = [_request(ctx, cue, profile) for cue in wanted]
    requests = tuple(request for request in made if request is not None)
    LOG.info("%d of %d music cues have a request", len(requests), len(wanted))
    return requests


def _why_not(ctx: PlanContext, cue: AudioCue) -> str:
    if cue.kind is CueKind.SILENCE:
        return "a silence cue asks the mix for quiet, and there is nothing to make"
    if cue.source in (Provision.USER, Provision.LIBRARY):
        return f"the sound comes from the {cue.source.value}, so no request is made"
    if cue.kind is CueKind.MUSIC or cue.bed is not None:
        return "the cue names no source, so no request is made"
    shot = None if cue.shot_id is None else ctx.package.shot(cue.shot_id)
    if shot is not None and shot.origin is Origin.GENERATED:
        blocked = blocked_by(shot)
        if blocked is not None:
            return f"shot {shot.id} {blocked}, so nothing makes the sound"
        return f"the video request of shot {shot.id} makes the sound with the picture"
    return "no generated shot carries the sound, and the plan makes none on its own"


def _request(ctx: PlanContext, cue: Indexed[AudioCue], profile: MusicProfile) -> Request | None:
    part = cue.part
    if not ctx.ids.claim(part.id, cue.path):
        return None
    length = ctx.index.cue_length_s(part)
    if length is None:
        ctx.tally.problem(
            cue.path, "a music cue to compose needs a range_s or a shot_id for its length"
        )
        return None
    if not profile.length_s.contains(length):
        ctx.tally.problem(
            cue.path,
            f"the cue runs {length:g} s, and {profile.name} composes {profile.length_s} s",
        )
        return None
    prompt = compose_music_prompt(part.intent, ctx.brief.tone, part.intensity, profile.prompt_parts)
    if not prompt:
        ctx.tally.problem(
            cue.path, "a music cue to compose needs an intent, a tone or an intensity"
        )
        return None
    length_ms = round(length * _MS_PER_SECOND)
    shot = None if part.shot_id is None else ctx.package.shot(part.shot_id)
    return Request(
        id=part.id,
        kind=RequestKind.MUSIC,
        endpoint=profile.endpoint,
        input={"prompt": prompt, "music_length_ms": length_ms, "force_instrumental": True},
        origin=cue.path,
        expect={"duration_s": tidy_number(length_ms / _MS_PER_SECOND), "has_audio": True},
        links={"cue_id": part.id},
        priority=DEFAULT_PRIORITY if shot is None else priority_of(shot.criticality),
    )
