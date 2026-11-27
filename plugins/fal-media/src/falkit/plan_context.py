"""What a plan request says its shot asked of the generator; the journal copies it."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, TypeGuard, get_args

from falkit.text import quoted
from falkit.validate import is_whole

LastFrame = Literal["edit", "next_shot", "plates"]
LAST_FRAMES: tuple[str, ...] = get_args(LastFrame)
FIELDS = (
    "size",
    "angle",
    "movement",
    "on_frame",
    "last_frame",
    "prompt_parts",
    "prompt_words",
    "prompt_chars",
    "prompt_literals",
)

_WANTED = {
    "size": "a non-empty text",
    "angle": "a non-empty text",
    "movement": "a non-empty text",
    "on_frame": "true or false",
    "last_frame": f"one of {', '.join(LAST_FRAMES)}",
    "prompt_parts": "a list of non-empty texts",
    "prompt_words": "a whole number, 0 or more",
    "prompt_chars": "a whole number, 0 or more",
    "prompt_literals": "a list of non-empty texts",
}


class ContextError(ValueError):
    """A `context` that breaks the generation-plan contract; the message names the field."""


def _is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _is_flag(value: object) -> TypeGuard[bool]:
    return isinstance(value, bool)


def _is_last_frame(value: object) -> TypeGuard[LastFrame]:
    return isinstance(value, str) and value in LAST_FRAMES


def _is_texts(value: object) -> TypeGuard[tuple[str, ...]]:
    return isinstance(value, tuple) and all(_is_text(each) for each in value)


def _is_count(value: object) -> TypeGuard[int]:
    return is_whole(value) and value >= 0


_HOLDS: dict[str, Callable[[object], bool]] = {
    "size": _is_text,
    "angle": _is_text,
    "movement": _is_text,
    "on_frame": _is_flag,
    "last_frame": _is_last_frame,
    "prompt_parts": _is_texts,
    "prompt_words": _is_count,
    "prompt_chars": _is_count,
    "prompt_literals": _is_texts,
}


def _refused(key: str, value: object) -> ContextError:
    shown = "null" if value is None else quoted(value)
    return ContextError(f"{key} must be {_WANTED[key]}, got {shown}")


@dataclass(frozen=True)
class RequestContext:
    """A key the exporter left out is None. The values are copied into the journal as they are.
    prompt_literals holds sentences the prompt must keep; prompt_parts only names parts."""

    size: str | None = None
    angle: str | None = None
    movement: str | None = None
    on_frame: bool | None = None
    last_frame: LastFrame | None = None
    prompt_parts: tuple[str, ...] | None = None
    prompt_words: int | None = None
    prompt_chars: int | None = None
    prompt_literals: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        for key in FIELDS:
            value = getattr(self, key)
            if value is not None and not _HOLDS[key](value):
                raise _refused(key, value)

    @classmethod
    def read(cls, raw: object, where: str) -> RequestContext:
        """The `context` of one request; `where` names its place, such as `requests[2]/context`."""
        if not isinstance(raw, dict):
            raise ContextError(f"{where} must be an object, got {quoted(raw)}")
        unknown = sorted(str(key) for key in raw if key not in FIELDS)
        if unknown:
            raise ContextError(
                f"{where} has fields the contract does not know: {', '.join(unknown)}"
            )
        try:
            return cls(
                size=_text(raw, "size"),
                angle=_text(raw, "angle"),
                movement=_text(raw, "movement"),
                on_frame=_flag(raw, "on_frame"),
                last_frame=_last_frame(raw),
                prompt_parts=_texts(raw, "prompt_parts"),
                prompt_words=_count(raw, "prompt_words"),
                prompt_chars=_count(raw, "prompt_chars"),
                prompt_literals=_texts(raw, "prompt_literals"),
            )
        except ContextError as error:
            raise ContextError(f"{where}/{error}") from error

    def as_dict(self) -> dict[str, object]:
        """The keys that are set, as the plan writes them, in the order of the contract."""
        found: dict[str, object] = {}
        for key in FIELDS:
            value = getattr(self, key)
            if value is not None:
                found[key] = list(value) if isinstance(value, tuple) else value
        return found

    def lost_from(self, prompt: str | None) -> tuple[str, ...]:
        """The literals the prompt no longer holds word for word, in the order they are listed."""
        if prompt is not None and not isinstance(prompt, str):
            raise ValueError(f"prompt must be a text or None, got {quoted(prompt)}")
        # The exporter copies each literal out of the prompt it wrote, so an exact match is fair.
        text = prompt or ""
        return tuple(each for each in self.prompt_literals or () if each not in text)


def _stated(raw: Mapping[str, object], key: str) -> object:
    """The value of `key`, None when it is left out; a JSON null is no value the contract allows."""
    if key not in raw:
        return None
    value = raw[key]
    if value is None:
        raise _refused(key, value)
    return value


def _text(raw: Mapping[str, object], key: str) -> str | None:
    value = _stated(raw, key)
    if value is None or _is_text(value):
        return value
    raise _refused(key, value)


def _flag(raw: Mapping[str, object], key: str) -> bool | None:
    value = _stated(raw, key)
    if value is None or _is_flag(value):
        return value
    raise _refused(key, value)


def _last_frame(raw: Mapping[str, object]) -> LastFrame | None:
    value = _stated(raw, "last_frame")
    if value is None or _is_last_frame(value):
        return value
    raise _refused("last_frame", value)


def _texts(raw: Mapping[str, object], key: str) -> tuple[str, ...] | None:
    value = _stated(raw, key)
    found = tuple(value) if isinstance(value, list) else value
    if found is None or _is_texts(found):
        return found
    raise _refused(key, value)


def _count(raw: Mapping[str, object], key: str) -> int | None:
    value = _stated(raw, key)
    # JSON Schema counts 12.0 as an integer, so the reader does as well.
    found = int(value) if isinstance(value, float) and value.is_integer() else value
    if found is None or _is_count(found):
        return found
    raise _refused(key, value)
