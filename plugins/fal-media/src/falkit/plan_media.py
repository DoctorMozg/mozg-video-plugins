"""The local media of a plan, checked before anything is cut or uploaded."""

from __future__ import annotations

import math
from pathlib import Path

from falkit.config import MAX_DOWNLOAD_BYTES, UPLOAD_MAX_BYTES
from falkit.fetch_process import ProcessRunner
from falkit.inputs_refs import field_of, takes_url
from falkit.inputs_values import shown
from falkit.media_forms import (
    PART_PREFIX,
    SLICE_PREFIX,
    FileForm,
    FrameForm,
    PartForm,
    SliceForm,
    TailForm,
    seconds_text,
)
from falkit.media_kinds import (
    PICTURE,
    SOUND,
    VIDEO,
    MediaKind,
    kind_of_field,
)
from falkit.media_links import NO_FOLDER, local_path
from falkit.media_look import Look, look_at, named
from falkit.media_slice import slice_problem
from falkit.models import Models, UnknownEndpointError
from falkit.plan_input import MediaUse, media_in
from falkit.plan_model import Plan, Step
from falkit.series_consent import ConsentError, ConsentStop
from falkit.text import quoted

PUBLIC_NOTICE = (
    "this plan uploads local media (@file:, @tail:, @slice: and @part:) to fal; anyone who has "
    "the address of an upload can download it, and fal documents no expiry for a prepared upload"
)
VOICE_NOTICE = (
    "this plan sends a slice of a local sound (@slice:) or a part of a sound that fal made "
    "(@part:) to fal's storage, public to anyone who has the address; a sung or spoken one "
    "carries the voice of whoever made it, and a generated voice may be a cloned one; consent "
    "to upload is given by default"
)
# The kinds of request whose output has a sound track to cut a part from.
_SOUND_KINDS = frozenset({"video", "speech", "music", "sound"})
# The one field that pins a soundtrack; the least a clip may last there is a fact of the model.
TARGET_AUDIO_FIELD = "target_audio_url"


def public_notes(plan: Plan) -> tuple[str, ...]:
    """The notices that uploads are public: for local media, and for a sliced or cut sound."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    uses = [use for step in plan.steps for use in media_in(step.input)]
    if not uses:
        return ()
    # A slice or part that breaks the grammar is still meant as one, and may be mended and sent.
    if any(use.text.startswith((SLICE_PREFIX, PART_PREFIX)) for use in uses):
        return (PUBLIC_NOTICE, VOICE_NOTICE)
    return (PUBLIC_NOTICE,)


def _up(seconds: float) -> float:
    """Rounded up to the millisecond, so a padded sound is never a hair short."""
    return math.ceil(round(seconds * 1000, 6)) / 1000


def _padded(form: SliceForm | PartForm, least: float) -> str:
    """The same line with the sound around it, as long as the model needs, and where it starts."""
    pad = _up((least - form.length) / 2)
    start = max(0.0, form.start - pad)
    end = _up(max(form.end + pad, start + least))
    source = form.source if isinstance(form, PartForm) else form.path
    prefix = PART_PREFIX if isinstance(form, PartForm) else SLICE_PREFIX
    return (
        f"pad it with the sound around the line, as {prefix}{source}:{seconds_text(start)}:"
        f"{seconds_text(end)}, and cut the take's window from {seconds_text(form.start - start)} s "
        "in, where the line falls"
    )


class MediaChecker:
    """Finds what is wrong with the `@file:`, `@tail:`, `@slice:`, `@part:` and `@frame:` strings.

    A file named by several requests is looked at once per checker; the runner is injected, and
    the consent stop counts from the working folder unless one is given.
    """

    def __init__(
        self, models: Models, runner: ProcessRunner, consent: ConsentStop | None = None
    ) -> None:
        self._models = models
        self._runner = runner
        self._consent = ConsentStop.here() if consent is None else consent
        # The size a file may have depends on the form that names it, so it is part of the key.
        self._looked: dict[tuple[Path, int], Look] = {}

    def problems(self, plan: Plan, step: Step) -> tuple[str, ...]:
        """Each fault of the local media in the input of a step, with its place; none when sound."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
        if not isinstance(step, Step):
            raise ValueError(f"step must be a Step, got {quoted(step)}")
        found: list[str] = []
        for use in media_in(step.input):
            field = field_of(use.path)
            # A form in a field that takes no URL is told by the input check, once.
            if not takes_url(field):
                continue
            reason = self._reason(plan, step, use, field)
            if reason is not None:
                found.append(f"{use.path} {reason}")
        return tuple(found)

    def local_seconds(self, plan: Plan, text: str) -> float | None:
        """The seconds ffprobe measures for the file a `@file:` string names; None for any other
        text, or when the file cannot be looked at (the media check says why)."""
        for use in media_in({"text": text}):
            if not isinstance(use.form, FileForm):
                return None
            path = local_path(use.form, plan.folder)
            if path is None:
                return None
            found = self._look_at(path, UPLOAD_MAX_BYTES).found
            return None if found is None else found.probe.duration_s
        return None

    def consent_problems(self, plan: Plan) -> tuple[str, ...]:
        """Each local file of the plan that a series bible lists as a person's, without consent."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
        found: list[str] = []
        for step in plan.steps:
            for use in media_in(step.input):
                if not isinstance(use.form, FileForm | SliceForm):
                    continue
                path = local_path(use.form, plan.folder)
                problem = None if path is None else self._consent_problem(path)
                if problem is not None:
                    found.append(f"{step.id}: {use.path} holds {shown(use.text)}, but {problem}")
        return tuple(found)

    def _consent_problem(self, path: Path) -> str | None:
        try:
            return self._consent.problem(path)
        except ConsentError as error:
            # Whether the file is a person's cannot be told, so it is held like one.
            return str(error)

    def _reason(self, plan: Plan, step: Step, use: MediaUse, field: str) -> str | None:
        if use.problem is not None:
            return use.problem
        wanted = kind_of_field(field)
        if isinstance(use.form, TailForm):
            fault = self._tail_fault(plan, step, use.form, field, wanted)
        elif isinstance(use.form, FileForm):
            fault = self._file_fault(plan.folder, use.form, field, wanted)
        elif isinstance(use.form, SliceForm):
            fault = self._slice_fault(plan, step, use.form, field, wanted)
        elif isinstance(use.form, PartForm):
            fault = self._part_fault(plan, step, use.form, field, wanted)
        elif isinstance(use.form, FrameForm):
            fault = self._frame_fault(plan, step, use.form, field)
        else:
            return None
        return None if fault is None else f"holds {shown(use.text)}, but {fault}"

    def _tail_fault(
        self, plan: Plan, step: Step, form: TailForm, field: str, wanted: MediaKind | None
    ) -> str | None:
        if wanted not in (None, VIDEO):
            return f"a tail is a video, and {field} takes a {wanted}"
        source = plan.step(form.source)
        # A request that is missing or comes later is told by the order check.
        if source is None or source.index >= step.index:
            return None
        if source.kind != "video":
            return f"{form.source} makes {source.kind}, and only a video has an end to cut"
        window = self._window(step.endpoint)
        if window is not None and not window[0] <= form.seconds <= window[1]:
            return (
                f"a video reference of {step.endpoint} lasts {window[0]:g} to {window[1]:g} s, "
                f"and this tail asks for {form.seconds:g} s"
            )
        return None

    @staticmethod
    def _frame_fault(plan: Plan, step: Step, form: FrameForm, field: str) -> str | None:
        wanted = kind_of_field(field)
        if wanted not in (None, PICTURE):
            return f"a frame is a picture, and {field} takes a {wanted}"
        source = plan.step(form.source)
        # A request that is missing or comes later is told by the order check.
        if source is None or source.index >= step.index:
            return None
        if source.kind != "video":
            return f"{form.source} makes {source.kind}, and only a video has a frame to cut"
        return None

    def _window(self, endpoint: str) -> tuple[float, float] | None:
        """The seconds one video reference may last at the endpoint; None where none is known."""
        least = self._number_of(endpoint, "video_reference_min_seconds")
        most = self._number_of(endpoint, "video_reference_seconds")
        return None if least is None or most is None else (least, most)

    def _number_of(self, endpoint: str, fact: str) -> float | None:
        """A number the model of an endpoint states; None where the model or the fact is unknown."""
        try:
            stated = self._models.model_for(endpoint).optional_fact(fact)
        except UnknownEndpointError:
            return None
        return None if stated is None else stated.number()

    def _file_fault(
        self, folder: Path | None, form: FileForm, field: str, wanted: MediaKind | None
    ) -> str | None:
        path = local_path(form, folder)
        if path is None:
            return NO_FOLDER
        look = self._look_at(path, UPLOAD_MAX_BYTES)
        if look.problem is not None:
            return look.problem
        if wanted is not None and look.kind != wanted:
            return f"{named(path)} is a {look.kind}, and {field} takes a {wanted}"
        return None

    def _slice_fault(
        self, plan: Plan, step: Step, form: SliceForm, field: str, wanted: MediaKind | None
    ) -> str | None:
        if wanted not in (None, SOUND):
            return f"a slice is a sound, and {field} takes a {wanted}"
        path = local_path(form, plan.folder)
        if path is None:
            return NO_FOLDER
        # Only the cut goes up, so the song may be as large as a download.
        look = self._look_at(path, MAX_DOWNLOAD_BYTES)
        if look.found is None:
            return look.problem or f"{named(path)} could not be looked at"
        fault = slice_problem(named(path), look.found, form.end)
        return fault or self._too_short(step, form, field)

    def _part_fault(
        self, plan: Plan, step: Step, form: PartForm, field: str, wanted: MediaKind | None
    ) -> str | None:
        if wanted not in (None, SOUND):
            return f"a part is a sound, and {field} takes a {wanted}"
        source = plan.step(form.source)
        # A request that is missing or comes later is told by the order check.
        if source is None or source.index >= step.index:
            return None
        if source.kind not in _SOUND_KINDS:
            return (
                f"{form.source} makes {source.kind}, "
                "and only a video, speech, music or sound has a sound to cut"
            )
        if source.input.get("generate_audio") is False:
            return f"{form.source} sets generate_audio to false, so its video has no sound to cut"
        return self._too_short(step, form, field)

    def _too_short(self, step: Step, form: SliceForm | PartForm, field: str) -> str | None:
        least = self._number_of(step.endpoint, "target_audio_min_seconds")
        if field != TARGET_AUDIO_FIELD or least is None or form.length >= least:
            return None
        noun = "part" if isinstance(form, PartForm) else "slice"
        return (
            f"{step.endpoint} takes a {field} of at least {least:g} s, "
            f"and this {noun} lasts {seconds_text(form.length)} s; {_padded(form, least)}"
        )

    def _look_at(self, path: Path, limit: int) -> Look:
        if (path, limit) not in self._looked:
            self._looked[path, limit] = look_at(path, limit, self._runner)
        return self._looked[path, limit]
