"""The exact input of a plan step: references and local media resolved, marker set."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Final, Literal

from falkit.billable_request import MAX_MARKER_CHARS, SEED_MARKER, TEXT_MARKER
from falkit.media_forms import (
    FILE_PREFIX,
    FRAME_PREFIX,
    PART_PREFIX,
    SLICE_PREFIX,
    TAIL_PREFIX,
    FormError,
    FrameForm,
    MediaForm,
    PartForm,
    TailForm,
    read_form,
    starts_a_form,
)
from falkit.plan_model import Defaults, Step
from falkit.request_hash import input_sha256
from falkit.text import quoted
from falkit.validate import require_text, require_whole

REF_PREFIX = "@ref:"
# What a plan writes in place of media; the guard refuses a call that still holds one.
FORM_MARKS = (REF_PREFIX, TAIL_PREFIX, FILE_PREFIX, SLICE_PREFIX, PART_PREFIX, FRAME_PREFIX)
# The one field of a Seedance input that stays in fal's request history, to find an orphan by.
MARKER_FIELD: Final = TEXT_MARKER
# Where an endpoint without `end_user_id` (H3, nano-banana) takes the marker, as a number.
SEED_FIELD: Final = SEED_MARKER
MarkerField = Literal["end_user_id", "seed"]
# The guard cuts a marker at MAX_MARKER_CHARS, so the id leaves room for "-a" and two digits.
MAX_MARKED_ID_CHARS = MAX_MARKER_CHARS - len("-a99")
# The characters of the hash that tells the episodes of a series apart in one marker.
_SCOPE_CHARS = 6
_MARKER = re.compile(r"(.+)-a([1-9][0-9]*)")
# Every pinned endpoint that takes a seed takes these, signed 32-bit or unsigned alike.
SEED_LOW: Final = 0
SEED_HIGH: Final = 2**31 - 1
# Fewer seeds than this, and two takes of one request could get the same one.
MIN_SEEDS: Final = 2**16


# `@ref:ID#N` is picture N (counted from 1) of a call that made several.
_NUMBERED = re.compile(r"([^#]+)#([1-9][0-9]*)")


def split_ref(text: str) -> tuple[str, int | None]:
    """The request and the picture number of the text after `@ref:`; a number that reads as
    none stays in the request, which the id check then refuses."""
    found = _NUMBERED.fullmatch(text)
    return (found.group(1), int(found.group(2))) if found else (text, None)


def ref_key(request: str, image: int | None) -> str:
    """The key of the link `@ref:` gives: the request, and `#N` from the second picture on."""
    return request if image in (None, 1) else f"{request}#{image}"


@dataclass(frozen=True)
class Reference:
    """An `@ref:` string of an input, with where it sits and the request after the mark."""

    path: str
    target: str
    image: int | None = None

    @property
    def key(self) -> str:
        return ref_key(self.target, self.image)

    @property
    def text(self) -> str:
        """The string as written, `@ref:` and the number included."""
        return f"{REF_PREFIX}{self.target}" + ("" if self.image is None else f"#{self.image}")

    @classmethod
    def of(cls, path: str, text: str) -> Reference:
        """The reference a string makes, where `text` is what follows `@ref:`."""
        return cls(path, *split_ref(text))


@dataclass(frozen=True)
class MediaUse:
    """A local media string of an input: where it sits, and the form or why it is none."""

    path: str
    text: str
    form: MediaForm | None
    problem: str | None = None


@dataclass(frozen=True)
class PlanForm:
    """A string of an input that starts with a plan mark: where it sits, and what it says."""

    path: str
    text: str


@dataclass(frozen=True)
class PlannedInput:
    """What a step must submit, and what it still waits for."""

    values: Mapping[str, object]
    # The requests whose output has no link yet.
    unresolved: tuple[str, ...] = ()
    # The local forms, as written, that have no recorded upload yet.
    unrecorded: tuple[str, ...] = ()

    @property
    def sha256(self) -> str:
        return input_sha256(self.values)


def marker_text(step_id: str, attempt: int) -> str:
    """Opaque on purpose: the step id and the take, nothing about the project or the person."""
    require_text(step_id, "step_id")
    require_whole(attempt, "attempt", 1)
    marker = f"{step_id}-a{attempt}"
    if len(marker) > MAX_MARKER_CHARS:
        raise ValueError(
            f"the marker for {quoted(step_id)} take {attempt} would be {len(marker)} characters, "
            f"and the guard keeps {MAX_MARKER_CHARS}"
        )
    return marker


@dataclass(frozen=True)
class SeedRange:
    """The seeds an endpoint accepts that a marker may use: from `low` to `high`, both included."""

    low: int = SEED_LOW
    high: int = SEED_HIGH

    def __post_init__(self) -> None:
        for name, value in (("low", self.low), ("high", self.high)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{name} must be a whole number, got {quoted(value)}")
        if self.low < 0 or self.size < MIN_SEEDS:
            raise ValueError(
                f"a seed range from {self.low} to {self.high} cannot tell the takes apart: it "
                f"needs {MIN_SEEDS} seeds from 0 up"
            )

    @property
    def size(self) -> int:
        return self.high - self.low + 1


def marker_seed(step_id: str, attempt: int, seeds: SeedRange) -> int:
    """The seed that marks a take; it cannot be read back, so whoever matches recomputes it."""
    if not isinstance(seeds, SeedRange):
        raise ValueError(f"seeds must be a SeedRange, got {quoted(seeds)}")
    digest = hashlib.sha256(marker_text(step_id, attempt).encode("utf-8")).digest()
    return seeds.low + int.from_bytes(digest[:8], "big") % seeds.size


@dataclass(frozen=True)
class MarkerSlot:
    """Where an endpoint takes a take's marker: `end_user_id` as text, or `seed` as a number."""

    field: MarkerField
    seeds: SeedRange | None = None
    # Set for an episode of a series: episodes repeat their request ids in one ledger, so the
    # marker carries a hash of the plan that tells their takes apart.
    scope: str | None = None

    def __post_init__(self) -> None:
        if self.field not in (MARKER_FIELD, SEED_FIELD):
            raise ValueError(
                f"field must be {MARKER_FIELD} or {SEED_FIELD}, got {quoted(self.field)}"
            )
        if (self.field == SEED_FIELD) != isinstance(self.seeds, SeedRange):
            raise ValueError("a seed slot needs its SeedRange, and a text slot takes none")

    def scoped(self, scope: str | None) -> MarkerSlot:
        return replace(self, scope=scope)

    def value(self, step_id: str, attempt: int) -> str | int:
        """The marker of this take as the input carries it."""
        owner = step_id if self.scope is None else f"{step_id}.{self.scope}"
        if self.seeds is None:
            return marker_text(owner, attempt)
        return marker_seed(owner, attempt, self.seeds)

    def named(self, marker: str | None) -> tuple[str, int] | None:
        """The request and take a text marker names; None for one this slot's plan did not write."""
        found = parse_marker(marker)
        if found is None or self.scope is None:
            return found
        step_id, attempt = found
        mine = step_id.removesuffix(f".{self.scope}")
        return None if mine == step_id else (mine, attempt)


TEXT_SLOT: Final = MarkerSlot(MARKER_FIELD)


def episode_scope(plan_id: str) -> str:
    """A short hash of the plan's id; opaque like the marker, which names no film."""
    return hashlib.sha256(plan_id.encode("utf-8")).hexdigest()[:_SCOPE_CHARS]


def marked_id_room(scope: str | None) -> int:
    """How long a request id may be and still leave room in a marker for the take and the scope."""
    return MAX_MARKED_ID_CHARS if scope is None else MAX_MARKED_ID_CHARS - len(scope) - 1


def parse_marker(text: str | None) -> tuple[str, int] | None:
    """The step id and attempt a marker names, read from the right; None for any other text."""
    found = _MARKER.fullmatch(text or "")
    return None if found is None else (found.group(1), int(found.group(2)))


def _map_strings(value: object, path: str, change: Callable[[str, str], object]) -> object:
    if isinstance(value, str):
        return change(path, value)
    if isinstance(value, list):
        return [_map_strings(item, f"{path}[{index}]", change) for index, item in enumerate(value)]
    if isinstance(value, Mapping):
        return {key: _map_strings(item, f"{path}/{key}", change) for key, item in value.items()}
    return value


def _mapped(
    values: Mapping[str, object], change: Callable[[str, str], object]
) -> dict[str, object]:
    return {key: _map_strings(item, f"input/{key}", change) for key, item in values.items()}


def references_in(request_input: Mapping[str, object]) -> tuple[Reference, ...]:
    """Every string of the input that starts with `@ref:`, at any depth, in document order."""
    found: list[Reference] = []

    def note(path: str, text: str) -> str:
        if text.startswith(REF_PREFIX):
            found.append(Reference.of(path, text.removeprefix(REF_PREFIX)))
        return text

    _mapped(request_input, note)
    return tuple(found)


def forms_in(request_input: Mapping[str, object]) -> tuple[PlanForm, ...]:
    """Every string of the input that starts with a plan mark (`@ref:` and the local forms)."""
    found: list[PlanForm] = []

    def note(path: str, text: str) -> str:
        if text.startswith(FORM_MARKS):
            found.append(PlanForm(path, text))
        return text

    _mapped(request_input, note)
    return tuple(found)


def strings_in(request_input: Mapping[str, object]) -> dict[str, str]:
    """Every string of the input by where it sits, at the paths `forms_in` gives."""
    found: dict[str, str] = {}

    def note(path: str, text: str) -> str:
        found[path] = text
        return text

    _mapped(request_input, note)
    return found


def map_input(
    request_input: Mapping[str, object], change: Callable[[str, str], object]
) -> dict[str, object]:
    """A copy of the input with each string replaced by `change(path, text)`."""
    return _mapped(request_input, change)


def _parsed(text: str) -> tuple[MediaForm | None, str | None]:
    """The form a string is, or the fault of the form it tries to be."""
    try:
        return read_form(text), None
    except FormError as error:
        return None, str(error)


def media_in(request_input: Mapping[str, object]) -> tuple[MediaUse, ...]:
    """Every string of the input that starts a local form, at any depth, in order."""
    found: list[MediaUse] = []

    def note(path: str, text: str) -> str:
        if starts_a_form(text):
            form, problem = _parsed(text)
            found.append(MediaUse(path, text, form, problem))
        return text

    _mapped(request_input, note)
    return tuple(found)


def dependencies_in(request_input: Mapping[str, object]) -> tuple[Reference, ...]:
    """The requests an input points at, by `@ref:`, `@tail:`, `@part:` or `@frame:`, in order."""
    found: list[Reference] = []

    def note(path: str, text: str) -> str:
        if text.startswith(REF_PREFIX):
            found.append(Reference.of(path, text.removeprefix(REF_PREFIX)))
        elif text.startswith((TAIL_PREFIX, PART_PREFIX, FRAME_PREFIX)):
            # A malformed form points at no request; the check of the media names its fault.
            form, _ = _parsed(text)
            if isinstance(form, TailForm | PartForm | FrameForm):
                found.append(Reference(path, form.source))
        return text

    _mapped(request_input, note)
    return tuple(found)


def default_fields(step: Step, defaults: Defaults) -> dict[str, object]:
    """The plan defaults a request would take: those set, for the fields its input leaves empty."""
    if not isinstance(step, Step):
        raise ValueError(f"step must be a Step, got {quoted(step)}")
    if not isinstance(defaults, Defaults):
        raise ValueError(f"defaults must be Defaults, got {quoted(defaults)}")
    if step.kind != "video":
        return {}
    wanted = {
        "resolution": defaults.resolution,
        "aspect_ratio": defaults.aspect_ratio,
        "generate_audio": defaults.generate_audio,
    }
    return {
        key: value
        for key, value in wanted.items()
        if value is not None and step.input.get(key) is None
    }


def planned_input(
    step: Step,
    urls: Mapping[str, str] | None = None,
    marker: str | int | None = None,
    media: Mapping[str, str] | None = None,
) -> PlannedInput:
    """The input of a step; `urls` (by request id) and `media` (by form text) replace its links,
    and links that have no such map stay as written. A text marker goes into `end_user_id`, a
    number into `seed`, over what the plan wrote there."""
    if isinstance(marker, bool) or not isinstance(marker, str | int | None):
        raise ValueError(f"marker must be a text, a seed or None, got {quoted(marker)}")
    unresolved: list[str] = []
    unrecorded: list[str] = []

    def resolve(path: str, text: str) -> object:
        if urls is not None and text.startswith(REF_PREFIX):
            ref = Reference.of(path, text.removeprefix(REF_PREFIX))
            if ref.key in urls:
                return urls[ref.key]
            unresolved.append(ref.target)
        elif media is not None and starts_a_form(text):
            if text in media:
                return media[text]
            unrecorded.append(text)
        return text

    values = _mapped(step.input, resolve)
    if isinstance(marker, int):
        values[SEED_FIELD] = marker
    elif marker is not None:
        values[MARKER_FIELD] = require_text(marker, "marker")
    return PlannedInput(values, tuple(dict.fromkeys(unresolved)), tuple(dict.fromkeys(unrecorded)))
