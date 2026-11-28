"""What can be known about a plan before any call is made: what the schema alone cannot say."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

from falkit.estimate import Estimator
from falkit.estimate_h3 import REFERENCE_AUDIO
from falkit.estimate_relip import speakers
from falkit.inputs import check_input
from falkit.inputs_values import shown
from falkit.keep_out import named_in
from falkit.models import Models, UnknownEndpointError, UnpricedError
from falkit.plan_avatar_motion import avatar_motion_notes
from falkit.plan_copies import copied_out_notes, copied_shows_notes
from falkit.plan_defaults import resolve_plan
from falkit.plan_expect import expect_problems
from falkit.plan_fills import fill_problems
from falkit.plan_fixes import fix_problems
from falkit.plan_h3_voice import h3_voice_notes
from falkit.plan_input import REF_PREFIX, episode_scope, marked_id_room, planned_input
from falkit.plan_library import library_problems
from falkit.plan_loader import ParsedPlan
from falkit.plan_media import MediaChecker, public_notes
from falkit.plan_model import Plan, Step
from falkit.plan_motion_control import MotionControlChecks
from falkit.plan_music_chunks import chunk_line_problems
from falkit.plan_order import order_problems
from falkit.plan_provenance import authorship_note
from falkit.plan_redraws import (
    cover_problems,
    motion_problems,
    redraw_cap_notes,
    redraw_problems,
)
from falkit.plan_schema import PlanSchemas
from falkit.plan_set_plates import set_plate_problems
from falkit.redefined_pictures import redefined_picture_problems
from falkit.schemas_index import SchemaDataError
from falkit.text import quoted

LOG = logging.getLogger(__name__)

_DENIED = "the guard denies a call it cannot price"
_LITERALS_SHOWN = 3


@dataclass(frozen=True)
class Review:
    """What checking a plan file found: the plan to run, its problems, and what was left out."""

    plan: Plan | None
    problems: tuple[str, ...]
    notes: tuple[str, ...] = ()
    # What is wrong with the input of a request, by id; `problems` lists each with the id before it.
    input_problems: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # The problems that stop every request, not just the one whose input they are about.
    plan_problems: tuple[str, ...] = ()

    @property
    def requests(self) -> int:
        return 0 if self.plan is None else len(self.plan.steps)

    @property
    def plan_id(self) -> str | None:
        return None if self.plan is None else self.plan.plan_id


class PlanChecker:
    """Finds every problem of a plan: order, endpoints, prices, links, promises, inputs, media."""

    def __init__(
        self, models: Models, estimator: Estimator, schemas: PlanSchemas, media: MediaChecker
    ) -> None:
        self._models = models
        self._estimator = estimator
        self._schemas = schemas
        self._media = media
        self._motion = MotionControlChecks(models, media)

    def check(self, parsed: ParsedPlan) -> Review:
        """The faults against the contract, or when there are none, the review of the plan."""
        if not isinstance(parsed, ParsedPlan):
            raise ValueError(f"parsed must be a ParsedPlan, got {quoted(parsed)}")
        if parsed.plan is None:
            return Review(None, parsed.problems, plan_problems=parsed.problems)
        return self.review(parsed.plan)

    def review(self, plan: Plan) -> Review:
        """The plan with the defaults its endpoints take, and every problem it has."""
        resolved = resolve_plan(plan, self._schemas)
        ready = resolved.plan
        found: list[str] = []
        stopping: list[str] = []

        def stop(*problems: str) -> None:
            """Notes problems of the plan as a whole, which keep every request from running."""
            found.extend(problems)
            stopping.extend(problems)

        stop(
            *order_problems(ready),
            *fix_problems(ready),
            *fill_problems(ready),
            *redraw_problems(ready),
            *motion_problems(ready),
            *cover_problems(ready),
            *library_problems(ready),
        )
        input_problems: dict[str, tuple[str, ...]] = {}
        for step in ready.steps:
            wrong = self._endpoint_problem(step)
            if wrong is not None:
                stop(wrong)
                continue
            stop(
                *self._price_problems(step),
                *self._marker_problems(ready, step),
                *self._link_problems(step),
                *expect_problems(step, step.input),
                *self._silence_problems(step),
            )
            own = (
                *self._input_problems(step),
                *chunk_line_problems(self._models, step),
                *self._audio_reference_problems(ready, step),
                *self._literal_problems(step),
                *self._keep_out_problems(step),
                *redefined_picture_problems(step),
                *set_plate_problems(ready, step),
                *self._media.problems(ready, step),
                *self._motion.problems(ready, step),
            )
            if own:
                input_problems[step.id] = own
                found += [f"{step.id}: {problem}" for problem in own]
        stop(*self._repeats(ready))
        # A person's file without their consent may go up through any request, so none runs.
        stop(*self._media.consent_problems(ready))
        LOG.info(
            "plan %s checked: %d request(s), %d problem(s)",
            ready.plan_id,
            len(ready.steps),
            len(found),
        )
        authors = authorship_note(
            [
                (step.id, step.prompt_source)
                for step in ready.steps
                if step.kind in ("image", "video")
            ]
        )
        notes = (
            *resolved.notes,
            *public_notes(ready),
            *authors,
            *copied_shows_notes(ready),
            *copied_out_notes(ready),
            *self._motion.notes(ready),
            *self._motion.pose_notes(ready),
            *h3_voice_notes(self._models, ready),
            *avatar_motion_notes(ready),
            *redraw_cap_notes(ready),
        )
        return Review(ready, tuple(found), notes, input_problems, tuple(stopping))

    def _endpoint_problem(self, step: Step) -> str | None:
        try:
            model = self._models.model_for(step.endpoint)
        except UnknownEndpointError as error:
            return f"{step.id}: {error}; {_DENIED}"
        if model.kind != step.kind:
            return (
                f"{step.id}: the endpoint {step.endpoint} makes {model.kind}, "
                f"but the kind of the request is {step.kind}"
            )
        return None

    def _silence_problems(self, step: Step) -> list[str]:
        """A request that expects no sound from a model that always gives some."""
        if step.expect.has_audio is not False:
            return []
        stated = self._models.model_for(step.endpoint).optional_fact("output_sound")
        if stated is None or stated.text() != "always":
            return []
        return [
            f"{step.id}: expect/has_audio is false, but {step.endpoint} always returns sound, so "
            "fetch would refuse every take; set it to true, or leave it out"
        ]

    def _price_problems(self, step: Step) -> list[str]:
        try:
            self._estimator.estimate(step.endpoint, step.input)
        except UnpricedError as error:
            return [f"{step.id}: {error}; {_DENIED}"]
        return []

    def _marker_problems(self, plan: Plan, step: Step) -> list[str]:
        slot = self._schemas.marker_slot(step.endpoint)
        if slot is None:
            return []
        found: list[str] = []
        if slot.field in step.input:
            # A seed of the author's would leave every take of the request with one marker.
            why = "" if slot.seeds is None else ", as the endpoint has no end_user_id to mark it by"
            found.append(
                f"{step.id}: input/{slot.field} is set, but falkit sets it "
                f"from the id and the take of the request{why}"
            )
        room = marked_id_room(episode_scope(plan.plan_id))
        if len(step.id) > room:
            found.append(
                f"{step.id}: the id is longer than {room} characters, "
                "which leaves no room for the take in the marker"
            )
        return found

    @staticmethod
    def _link_problems(step: Step) -> list[str]:
        if step.links.shot_id is not None and step.kind != "video":
            return [
                f"{step.id}: links.shot_id is set, but only a video request makes a take of a shot"
            ]
        return []

    @staticmethod
    def _literal_problems(step: Step) -> tuple[str, ...]:
        """A prompt keeps word for word each sentence its context lists: the shot's requirements."""
        if step.context is None:
            return ()
        prompt = step.input.get("prompt")
        lost = step.context.lost_from(prompt if isinstance(prompt, str) else None)
        if not lost:
            return ()
        LOG.warning("%s: the prompt lost %d literal(s) of its context", step.id, len(lost))
        shown = ", ".join(quoted(each) for each in lost[:_LITERALS_SHOWN])
        more = len(lost) - _LITERALS_SHOWN
        tail = f" and {more} more" if more > 0 else ""
        return (
            f"input/prompt no longer holds {shown}{tail} of context.prompt_literals; the prompt "
            "must keep each of them word for word, so put it back or export the request again",
        )

    @staticmethod
    def _keep_out_problems(step: Step) -> tuple[str, ...]:
        """A prompt that names a thing the plan keeps out draws it, even to say it is absent."""
        prompt = step.input.get("prompt")
        named = named_in(prompt, step.keep_out) if isinstance(prompt, str) else ()
        if not named:
            return ()
        LOG.warning("%s: the prompt names %d kept-out thing(s)", step.id, len(named))
        things = ", ".join(each.what for each in named)
        instead = " ".join(each.instead for each in named)
        return (
            f"input/prompt names {things}, which keep_out says must not appear; export the "
            f"request again, or word the prompt as what is there instead: {instead}",
        )

    @staticmethod
    def _audio_reference_problems(plan: Plan, step: Step) -> tuple[str, ...]:
        """An audio reference lends a person their voice: the `voice` of one the request shows
        speaking, or another line of the plan spoken in that voice."""
        listed = step.input.get(REFERENCE_AUDIO)
        if not isinstance(listed, list):
            return ()
        voices = {person.voice for person in speakers(step) if person.voice is not None}
        spoken_in = {_speech_voice(plan, each) for each in voices} - {None}
        stray = [
            (index, value)
            for index, value in enumerate(listed)
            if not isinstance(value, str)
            or (value not in voices and _speech_voice(plan, value) not in spoken_in)
        ]
        if stray:
            LOG.warning("%s: %d audio reference(s) are no speaker's voice", step.id, len(stray))
        return tuple(
            f"input/{REFERENCE_AUDIO}[{index}] holds {shown(value)}, which is the voice of no "
            "person the request shows speaking; an audio reference carries only the `voice` of "
            "a person in shows.people with speaks true, or another line of the plan spoken in it"
            for index, value in stray
        )

    def _input_problems(self, step: Step) -> tuple[str, ...]:
        """What the pinned schema of the endpoint says against the input, as planned."""
        try:
            schema = self._schemas.schema(step.endpoint)
        except SchemaDataError as error:
            # Fail closed: an input nobody can check is not one to send.
            return (f"{error}; the input cannot be checked",)
        return tuple(str(problem) for problem in check_input(schema, step.input))

    def _repeats(self, plan: Plan) -> list[str]:
        """Requests the ledger could not tell apart; a marked one differs by its marker."""
        first: dict[tuple[str, str], str] = {}
        found: list[str] = []
        for step in plan.steps:
            if self._schemas.marker_slot(step.endpoint) is not None:
                continue
            key = (step.endpoint, planned_input(step).sha256)
            earlier = first.setdefault(key, step.id)
            if earlier != step.id:
                found.append(
                    f"{step.id}: the endpoint and input are those of {earlier}, so the ledger "
                    "could not tell the two requests apart; change one of the inputs"
                )
        return found


def _speech_voice(plan: Plan, value: object) -> str | None:
    """The voice a speech request of the plan speaks in, where `value` is `@ref:` to one."""
    if not isinstance(value, str) or not value.startswith(REF_PREFIX):
        return None
    target = plan.step(value.removeprefix(REF_PREFIX))
    if target is None or target.kind != "speech":
        return None
    voice = target.input.get("voice")
    return voice if isinstance(voice, str) else None
