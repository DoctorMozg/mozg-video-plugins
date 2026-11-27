"""What a plan can say about a motion control request before it is paid for: the reference video
against the limit of its orientation, an element bound with the wrong orientation, and sound."""

from __future__ import annotations

import logging

from falkit.models import Models, UnknownEndpointError
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan, Step

LOG = logging.getLogger(__name__)

PRICING = "motion_control"
_LIMIT_PREFIX = "reference_max_seconds."
_ELEMENT_ORIENTATION = "video"


class MotionControlChecks:
    """Finds the faults of the requests whose endpoint is priced as motion control."""

    def __init__(self, models: Models, media: MediaChecker) -> None:
        self._models = models
        self._media = media

    def problems(self, plan: Plan, step: Step) -> tuple[str, ...]:
        """Each fault, with its place in the input; none for a request of another endpoint."""
        if not self._is_motion(step):
            return ()
        found = [*self._reference(plan, step), *self._elements(step)]
        if found:
            LOG.warning("%s: %d motion control problem(s)", step.id, len(found))
        return tuple(found)

    def notes(self, plan: Plan) -> tuple[str, ...]:
        """A notice for each request that keeps the sound of its reference video."""
        return tuple(
            f"{step.id}: keep_original_sound is not false, so the take keeps the sound of the "
            "reference video; set it to false unless the user holds the rights to any music in it"
            for step in plan.steps
            if self._is_motion(step) and step.input.get("keep_original_sound") is not False
        )

    def pose_notes(self, plan: Plan) -> tuple[str, ...]:
        """A notice for each request that takes the orientation of the reference video."""
        return tuple(
            f"{step.id}: the take opens on the first pose of the reference video, not the pose of "
            "the still, and the face may drift from the still; it is no continuation of a still "
            "in another pose, so cut into it or pick a reference whose first pose matches "
            "(measured once with character_orientation video; UNTESTED for elements and "
            "character_orientation image)"
            for step in plan.steps
            if self._is_motion(step) and step.input.get("character_orientation") == "video"
        )

    def _is_motion(self, step: Step) -> bool:
        try:
            return self._models.model_for(step.endpoint).pricing == PRICING
        except UnknownEndpointError:
            return False

    def _reference(self, plan: Plan, step: Step) -> list[str]:
        orientation, video = step.input.get("character_orientation"), step.input.get("video_url")
        if not isinstance(orientation, str) or not isinstance(video, str):
            return []
        model = self._models.model_for(step.endpoint)
        limit = model.optional_fact(f"{_LIMIT_PREFIX}{orientation}")
        seconds = self._media.local_seconds(plan, video)
        if limit is None or seconds is None or seconds <= limit.number():
            return []
        return [
            f"input/video_url lasts {seconds:g} s, and orientation {orientation} takes at most "
            f"{limit.number():g} s; cut the reference, or use the orientation with the longer limit"
        ]

    @staticmethod
    def _elements(step: Step) -> list[str]:
        orientation = step.input.get("character_orientation")
        if step.input.get("elements") is None or orientation in (None, _ELEMENT_ORIENTATION):
            return []
        return [
            f"input/elements is set with character_orientation {orientation}, and the endpoint "
            f"binds an element only with the orientation {_ELEMENT_ORIENTATION}"
        ]
