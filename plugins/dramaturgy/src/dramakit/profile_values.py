"""The values a profile row holds beyond a number, a flag or a band, and the readers of them."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import ClassVar, TypeVar

from dramakit.jsondata import as_choice, as_object, as_text, as_whole
from dramakit.validate import require_text, require_whole

# fal names an endpoint by its path: an owner, then the model and the task, such as a/b/c.
_ENDPOINT = re.compile(r"[a-z0-9][a-z0-9_.-]*(?:/[a-z0-9][a-z0-9_.-]*)+")
ASPECT_RATIO = re.compile(r"[1-9][0-9]*:[1-9][0-9]*")
VIDEO_TIER = re.compile(r"[1-9][0-9]*p")
IMAGE_TIER = re.compile(r"[1-9][0-9]*K")
# An input field of a fal endpoint is a lower case word with underscores, such as image_urls.
_INPUT_FIELD = re.compile(r"[a-z][a-z0-9_]*")
_SPELLED_TIER = re.compile(r"[1-9][0-9]*[pP]")
REFERENCE_KINDS = ("image", "video", "audio")
# The tasks the exporter sends: a first frame goes to image-to-video, any reference to the other.
REQUEST_TASKS = ("text_to_video", "image_to_video", "reference_to_video")
_TOKEN_SLOTS = ("{kind}", "{n}")
_TIER_SLOT = "{short}"
# The inputs the exporter writes itself, which a profile cannot also fix.
_WRITTEN_INPUTS = ("prompt", "resolution", "duration")

E = TypeVar("E", bound=StrEnum)
F = TypeVar("F", bound="TaskFields")
T = TypeVar("T")
Reader = Callable[[object, str], T]


class VideoPart(StrEnum):
    """The sentences of a video prompt; a profile names those it takes, in the order it wants."""

    CONTINUATION = "continuation"
    STYLE = "style"
    LOCATION = "location"
    CHARACTERS = "characters"
    PROPS = "props"
    SCALE = "scale"
    STAGING = "staging"
    CAST = "cast"
    START_STATE = "start_state"
    ACTION = "action"
    CAMERA = "camera"
    AUDIO = "audio"
    # Said only of a shot whose face sings against the song, so a profile whose requests take no
    # song leaves it out.
    SINGING = "singing"
    END_STATE = "end_state"


# The full prompt has `characters` for the same people, so a profile need not name these in it.
FRAME_ONLY_PARTS = frozenset({VideoPart.CAST})


class ImagePart(StrEnum):
    INPUTS = "inputs"
    BRIEF = "brief"
    SCALE = "scale"
    FRAMING = "framing"
    BACKDROP = "backdrop"
    IDENTITY = "identity"
    STYLE = "style"
    LIGHT = "light"


class MusicPart(StrEnum):
    INTENT = "intent"
    TONE = "tone"
    INTENSITY = "intensity"


def require_endpoint(value: object, what: str) -> str:
    if not isinstance(value, str) or not _ENDPOINT.fullmatch(value):
        raise ValueError(f"{what} must be an endpoint path such as owner/model/task, got {value!r}")
    return value


@dataclass(frozen=True)
class VideoEndpoints:
    """The three tasks of a video model, each an endpoint of its own."""

    text_to_video: str
    image_to_video: str
    reference_to_video: str

    def __post_init__(self) -> None:
        for task in REQUEST_TASKS:
            require_endpoint(getattr(self, task), f"the {task} endpoint")

    def of(self, task: str) -> str:
        if task not in REQUEST_TASKS:
            raise ValueError(f"there is no task {task!r}; the tasks are {list(REQUEST_TASKS)}")
        endpoint: str = getattr(self, task)
        return endpoint


@dataclass(frozen=True)
class ImageEndpoints:
    """Making a picture from the prompt alone, and from the prompt with pictures to start from."""

    generate: str
    edit: str

    def __post_init__(self) -> None:
        require_endpoint(self.generate, "the generate endpoint")
        require_endpoint(self.edit, "the edit endpoint")


@dataclass(frozen=True)
class ReferenceCounts:
    """How many references of each kind one request takes, and how many files all together."""

    images: int
    videos: int
    audios: int
    files: int

    def __post_init__(self) -> None:
        for kind in ("images", "videos", "audios", "files"):
            require_whole(getattr(self, kind), f"the most {kind} one request takes", 1)


class DurationForm(StrEnum):
    """How a request writes the length of a clip: as text such as "4", or as a number."""

    TEXT = "text"
    NUMBER = "number"


def require_input_field(value: object, what: str) -> str:
    if not isinstance(value, str) or not _INPUT_FIELD.fullmatch(value):
        raise ValueError(f"{what} must be an input field name such as image_urls, got {value!r}")
    return value


def _require_slots(template: object, slots: tuple[str, ...], what: str) -> str:
    """A spelling written with slots such as {n}: each slot once, and no other braces."""
    if not isinstance(template, str):
        raise ValueError(f"{what} must be text with the slots {list(slots)}, got {template!r}")
    rest = template
    for slot in slots:
        if rest.count(slot) != 1:
            raise ValueError(f"{what} must hold the slot {slot} once, got {template!r}")
        rest = rest.replace(slot, "")
    if "{" in rest or "}" in rest:
        raise ValueError(f"{what} holds braces outside the slots {list(slots)}: {template!r}")
    return template


@dataclass(frozen=True)
class ReferenceFields:
    """The input field that holds the references of each kind; each kind has a list of its own."""

    image: str
    video: str
    audio: str

    def __post_init__(self) -> None:
        names = [
            require_input_field(getattr(self, kind), f"the {kind} reference field")
            for kind in REFERENCE_KINDS
        ]
        if len(set(names)) != len(names):
            raise ValueError(f"the reference fields must differ from each other, got {names}")

    def of(self, kind: str) -> str:
        if kind not in REFERENCE_KINDS:
            raise ValueError(
                f"there is no reference kind {kind!r}; the kinds are {list(REFERENCE_KINDS)}"
            )
        return str(getattr(self, kind))


@dataclass(frozen=True)
class TaskFields:
    """The input field that takes one kind of input on each endpoint a plan sends; None for none."""

    text_to_video: str | None
    image_to_video: str | None
    reference_to_video: str | None
    # What the field is called in a refusal, such as the aspect field of text_to_video.
    noun: ClassVar[str] = "input field"

    def __post_init__(self) -> None:
        for task in REQUEST_TASKS:
            if getattr(self, task) is not None:
                require_input_field(getattr(self, task), f"the {self.noun} of {task}")

    def of(self, task: str) -> str | None:
        if task not in REQUEST_TASKS:
            raise ValueError(f"there is no task {task!r}; the tasks are {list(REQUEST_TASKS)}")
        field: str | None = getattr(self, task)
        return field

    def tasks(self) -> tuple[str, ...]:
        """The tasks whose endpoint has the field."""
        return tuple(task for task in REQUEST_TASKS if getattr(self, task) is not None)


@dataclass(frozen=True)
class AspectFields(TaskFields):
    """The input field that takes the aspect ratio on each endpoint a plan sends."""

    noun: ClassVar[str] = "aspect field"


@dataclass(frozen=True)
class TargetAudioFields(TaskFields):
    """The input field that takes the sound a clip is made against, where one does: a slice of the
    song, a voice line or the sound under an insert.
    """

    noun: ClassVar[str] = "target audio field"


@dataclass(frozen=True)
class RequestShape:
    """How a video request is written: reference fields, spellings and fixed inputs."""

    references: ReferenceFields
    # A spelling with the slots {kind} and {n}, such as @{kind}{n} for @Image1.
    token: str
    duration: DurationForm
    # A spelling with the slot {short} for the short side, such as {short}p for 720p.
    tier: str
    aspects: AspectFields
    # None for a generator whose endpoints have no switch for the sound.
    audio_flag: str | None
    fixed: Mapping[str, str]
    # An endpoint that takes the song to follow has a field for it; the rest take none.
    target_audio: TargetAudioFields = TargetAudioFields(None, None, None)
    # The input of image-to-video that takes the picture the clip opens on; None for no such task.
    first_frame: str | None = None
    # The input of image-to-video that takes the picture the clip ends on; it needs a first frame.
    last_frame: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.references, ReferenceFields):
            raise ValueError("the references of a request shape must be ReferenceFields")
        if not isinstance(self.aspects, AspectFields):
            raise ValueError("the aspects of a request shape must be AspectFields")
        if not isinstance(self.target_audio, TargetAudioFields):
            raise ValueError("the target audio of a request shape must be TargetAudioFields")
        try:
            object.__setattr__(self, "duration", DurationForm(self.duration))
        except ValueError:
            raise ValueError(
                f"the duration form must be one of {[form.value for form in DurationForm]}, "
                f"got {self.duration!r}"
            ) from None
        _require_slots(self.token, _TOKEN_SLOTS, "the reference token")
        _require_slots(self.tier, (_TIER_SLOT,), "the tier spelling")
        if not _SPELLED_TIER.fullmatch(self.tier.replace(_TIER_SLOT, "720")):
            raise ValueError(f"the tier spelling must make a tier such as 720p, got {self.tier!r}")
        if self.audio_flag is not None:
            require_input_field(self.audio_flag, "the audio flag")
        if self.first_frame is not None:
            require_input_field(self.first_frame, "the first frame field")
        self._require_last_frame()
        fixed = dict(self.fixed)
        for name, value in fixed.items():
            require_input_field(name, "a fixed input")
            require_text(value, f"the fixed input {name}")
        self._require_free_names(fixed)
        object.__setattr__(self, "fixed", MappingProxyType(fixed))

    def _require_last_frame(self) -> None:
        if self.last_frame is None:
            return
        require_input_field(self.last_frame, "the last frame field")
        if self.first_frame is None:
            raise ValueError("a last frame field needs a first frame field")
        if self.last_frame == self.first_frame:
            raise ValueError(
                f"the last frame and the first frame share the field {self.last_frame}"
            )

    def _require_free_names(self, fixed: Mapping[str, str]) -> None:
        """No input is written twice: a fixed input has a name no other part of the request has."""
        written = [
            *_WRITTEN_INPUTS,
            *(self.references.of(kind) for kind in REFERENCE_KINDS),
            *(name for task in REQUEST_TASKS if (name := self.aspects.of(task)) is not None),
            *(name for task in REQUEST_TASKS if (name := self.target_audio.of(task)) is not None),
            *([self.audio_flag] if self.audio_flag is not None else []),
            *([self.first_frame] if self.first_frame is not None else []),
            *([self.last_frame] if self.last_frame is not None else []),
        ]
        clashing = sorted(set(fixed) & set(written))
        if clashing:
            raise ValueError(f"the fixed inputs {clashing} are also written by the exporter")

    def token_of(self, kind: str, number: int) -> str:
        """The token that names the `number`th reference of a kind, such as @Image1 or Image 1."""
        require_text(kind, "the kind of a reference")
        require_whole(number, "the number of a reference", 1)
        return self.token.replace("{kind}", kind).replace("{n}", str(number))

    def spelled_tier(self, tier: str) -> str:
        """The tier as the endpoint writes it, from the tier of a plan such as 768p."""
        if not VIDEO_TIER.fullmatch(tier):
            raise ValueError(f"the tier {tier!r} is not written like 720p")
        return self.tier.replace(_TIER_SLOT, tier[:-1])

    def spelled_duration(self, seconds: int) -> str | int:
        """The length of a clip in whole seconds, as text or as a number."""
        require_whole(seconds, "the length of a clip", 1)
        return str(seconds) if self.duration is DurationForm.TEXT else seconds


def _built(what: str, make: Callable[[], T]) -> T:
    """Builds a value; what its own checks refuse is reported with the place of the row."""
    try:
        return make()
    except ValueError as error:
        raise ValueError(f"{what}: {error}") from None


def read_video_endpoints(value: object, what: str) -> VideoEndpoints:
    obj = as_object(value, what, ("text_to_video", "image_to_video", "reference_to_video"))
    return _built(
        what,
        lambda: VideoEndpoints(
            text_to_video=as_text(obj["text_to_video"], f"{what}.text_to_video"),
            image_to_video=as_text(obj["image_to_video"], f"{what}.image_to_video"),
            reference_to_video=as_text(obj["reference_to_video"], f"{what}.reference_to_video"),
        ),
    )


def read_image_endpoints(value: object, what: str) -> ImageEndpoints:
    obj = as_object(value, what, ("generate", "edit"))
    return _built(
        what,
        lambda: ImageEndpoints(
            generate=as_text(obj["generate"], f"{what}.generate"),
            edit=as_text(obj["edit"], f"{what}.edit"),
        ),
    )


def read_reference_counts(value: object, what: str) -> ReferenceCounts:
    obj = as_object(value, what, ("images", "videos", "audios", "files"))
    return _built(
        what,
        lambda: ReferenceCounts(
            images=as_whole(obj["images"], f"{what}.images"),
            videos=as_whole(obj["videos"], f"{what}.videos"),
            audios=as_whole(obj["audios"], f"{what}.audios"),
            files=as_whole(obj["files"], f"{what}.files"),
        ),
    )


def _task_fields(kind: type[F], obj: dict[str, object], what: str) -> F:
    """The input field of each task, from an object that names every task; null is no field."""
    return kind(
        **{
            task: None if obj[task] is None else as_text(obj[task], f"{what}.{task}")
            for task in REQUEST_TASKS
        }
    )


def read_request_shape(value: object, what: str) -> RequestShape:
    obj = as_object(
        value,
        what,
        (
            "references",
            "token",
            "duration",
            "tier",
            "aspects",
            "audio_flag",
            "fixed",
            "target_audio",
            "first_frame",
            "last_frame",
        ),
    )
    references = as_object(obj["references"], f"{what}.references", REFERENCE_KINDS)
    aspects = as_object(obj["aspects"], f"{what}.aspects", REQUEST_TASKS)
    targets = as_object(obj["target_audio"], f"{what}.target_audio", REQUEST_TASKS)
    fixed = obj["fixed"]
    fixed_inputs = as_object(fixed, f"{what}.fixed", (), fixed if isinstance(fixed, dict) else ())
    flag = obj["audio_flag"]
    frame, last = obj["first_frame"], obj["last_frame"]
    return _built(
        what,
        lambda: RequestShape(
            references=ReferenceFields(
                **{
                    kind: as_text(references[kind], f"{what}.references.{kind}")
                    for kind in REFERENCE_KINDS
                }
            ),
            token=as_text(obj["token"], f"{what}.token"),
            duration=as_choice(obj["duration"], f"{what}.duration", DurationForm),
            tier=as_text(obj["tier"], f"{what}.tier"),
            aspects=_task_fields(AspectFields, aspects, f"{what}.aspects"),
            audio_flag=None if flag is None else as_text(flag, f"{what}.audio_flag"),
            target_audio=_task_fields(TargetAudioFields, targets, f"{what}.target_audio"),
            first_frame=None if frame is None else as_text(frame, f"{what}.first_frame"),
            last_frame=None if last is None else as_text(last, f"{what}.last_frame"),
            fixed={
                name: as_text(item, f"{what}.fixed.{name}") for name, item in fixed_inputs.items()
            },
        ),
    )


def require_words(
    values: object, pattern: re.Pattern[str], example: str, what: str
) -> tuple[str, ...]:
    """The values of a list row: at least one, each written like `example`, none twice."""
    if not isinstance(values, (tuple, list)) or not values:
        raise ValueError(f"{what} must name at least one value")
    for word in values:
        if not isinstance(word, str) or not pattern.fullmatch(word):
            raise ValueError(f"{what} holds {word!r}, which is not written like {example}")
    if len(set(values)) != len(values):
        raise ValueError(f"{what} names a value twice: {list(values)}")
    return tuple(values)


def require_word(value: object, pattern: re.Pattern[str], example: str, what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"{what} is {value!r}, which is not written like {example}")
    return value


def require_ordered_subset(
    parts: tuple[E, ...], whole: tuple[E, ...], what: str, whole_what: str
) -> None:
    """The parts all stand in the whole, in the order the whole has them."""
    ahead = iter(whole)
    for part in parts:
        if part not in whole:
            raise ValueError(f"{what} holds {part.value!r}, which {whole_what} does not name")
        if part not in ahead:
            raise ValueError(
                f"{what} holds {part.value!r} out of the order of {whole_what}: "
                f"{[each.value for each in whole]}"
            )


def require_parts(values: object, kind: type[E], what: str) -> tuple[E, ...]:
    """The prompt parts of a profile, in order: at least one, each of the kind, none twice."""
    if not isinstance(values, (tuple, list)) or not values:
        raise ValueError(f"{what} must name at least one part")
    for part in values:
        if not isinstance(part, kind):
            raise ValueError(f"{what} holds {part!r}, which is no {kind.__name__} word")
    if len(set(values)) != len(values):
        raise ValueError(f"{what} names a part twice: {[part.value for part in values]}")
    return tuple(values)
