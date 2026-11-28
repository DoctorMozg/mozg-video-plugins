"""The warning on a speaking H3 take whose voice is passed as target audio."""

from __future__ import annotations

import logging

from falkit.estimate_relip import speakers
from falkit.models import Models, UnknownEndpointError
from falkit.plan_model import Plan, Step

LOG = logging.getLogger(__name__)

H3_PRICING = "h3"
VOICE_FIELD = "target_audio_url"
# One production (2026-11-28) laid the voice on frame-exact, with the mouths running free.
NOTE = (
    "the voice in target_audio_url is a soundtrack only: it is laid on frame-exact, but the lips "
    "are not driven by it (one production, three takes, 2026-11-28; UNTESTED beyond that). For "
    "lips that follow the voice, make the take with Kling AI Avatar v2 Pro "
    "(fal-ai/kling-video/ai-avatar/v2/pro) from the approved still plus the voice, or relip the "
    "take (fal-ai/sync-lipsync/v2/pro)"
)


def _is_h3(models: Models, step: Step) -> bool:
    try:
        return models.model_for(step.endpoint).pricing == H3_PRICING
    except UnknownEndpointError:
        return False


def _voiced(step: Step) -> bool:
    voice = step.input.get(VOICE_FIELD)
    return isinstance(voice, str) and voice in {person.voice for person in speakers(step)}


def h3_voice_notes(models: Models, plan: Plan) -> tuple[str, ...]:
    """A note for each H3 or H3 Max take of a speaking person whose voice goes in as target audio;
    a warning, never a refusal."""
    notes = tuple(
        f"{step.id}: {NOTE}" for step in plan.steps if _is_h3(models, step) and _voiced(step)
    )
    if notes:
        LOG.info("%d speaking H3 take(s) with a voice as target audio", len(notes))
    return notes
