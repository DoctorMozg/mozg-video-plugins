"""The warning on a lip-sync avatar take whose `shows.motion` asks for an action."""

from __future__ import annotations

import logging

from falkit.plan_model import Plan, Step

LOG = logging.getLogger(__name__)

# Endpoints that animate one still to a voice: a talking head, with no staging of their own.
AVATAR_ENDPOINTS = frozenset({"fal-ai/kling-video/ai-avatar/v2/pro"})
# One production (2026-11-28) copied an H3 take's motion; all three avatar takes got a redo.
NOTE = (
    "the endpoint animates the still to the voice, a talking head that keeps the still's framing, "
    "so it cannot stage what shows.motion asks (action or end_state); the judge's action and "
    "end-state questions are asked from those fields and fail such a take (one production, three "
    "takes, 2026-11-28). Word them as what the avatar does from the still, or leave them out"
)


def _asks_an_action(step: Step) -> bool:
    motion = None if step.shows is None else step.shows.motion
    return motion is not None and (motion.action is not None or motion.end_state is not None)


def avatar_motion_notes(plan: Plan) -> tuple[str, ...]:
    """A note for each avatar take whose `shows.motion` names an action or an end state;
    a warning, never a refusal."""
    notes = tuple(
        f"{step.id}: {NOTE}"
        for step in plan.steps
        if step.endpoint in AVATAR_ENDPOINTS and _asks_an_action(step)
    )
    if notes:
        LOG.info("%d avatar take(s) with an action in shows.motion", len(notes))
    return notes
