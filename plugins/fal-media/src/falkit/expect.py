"""What a plan request promises about its file: length, size, rate and sound, per the contract."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from falkit.text import quoted
from falkit.validate import is_number, is_whole

FIELDS = ("duration_s", "width", "height", "fps", "has_audio", "window")
WINDOW_FIELDS = ("in_s", "out_s")

_WANTED = {
    "duration_s": "a number above 0",
    "width": "a whole number, 1 or more",
    "height": "a whole number, 1 or more",
    "fps": "a number above 0",
    "has_audio": "true or false",
    "window": "an object with in_s and out_s",
}


class ExpectError(ValueError):
    """An `expect` that breaks the generation-plan contract; the message names the field."""


def _above_zero(value: object) -> bool:
    return is_number(value) and value > 0


def _counts(value: object) -> bool:
    return is_whole(value) and value >= 1


def _is_flag(value: object) -> bool:
    return isinstance(value, bool)


def _is_window(value: object) -> bool:
    return isinstance(value, Window)


_HOLDS: dict[str, Callable[[object], bool]] = {
    "duration_s": _above_zero,
    "width": _counts,
    "height": _counts,
    "fps": _above_zero,
    "has_audio": _is_flag,
    "window": _is_window,
}


def _refused(key: str, value: object) -> ExpectError:
    shown = "null" if value is None else quoted(value)
    return ExpectError(f"{key} must be {_WANTED[key]}, got {shown}")


@dataclass(frozen=True)
class Window:
    """The part of a take a shot plans to use, in seconds of the file; the rest is handle."""

    in_s: float
    out_s: float

    def __post_init__(self) -> None:
        if not is_number(self.in_s) or self.in_s < 0:
            raise ExpectError(f"window/in_s must be seconds, 0 or more, got {quoted(self.in_s)}")
        if not is_number(self.out_s) or self.out_s <= self.in_s:
            raise ExpectError(
                f"window/out_s must be after in_s ({self.in_s:g} s), got {quoted(self.out_s)}"
            )

    @property
    def length_s(self) -> float:
        return self.out_s - self.in_s

    def as_document(self) -> dict[str, float]:
        return {"in_s": self.in_s, "out_s": self.out_s}


@dataclass(frozen=True)
class Expect:
    """A field the plan leaves out is None, and nothing is checked against it."""

    duration_s: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool | None = None
    window: Window | None = None

    def __post_init__(self) -> None:
        for key in FIELDS:
            value = getattr(self, key)
            if value is not None and not _HOLDS[key](value):
                raise _refused(key, value)

    @classmethod
    def read(cls, raw: object, where: str) -> Expect:
        """The `expect` of one request; `where` names its place, such as `requests[2]/expect`."""
        if not isinstance(raw, dict):
            raise ExpectError(f"{where} must be an object, got {quoted(raw)}")
        unknown = sorted(str(key) for key in raw if key not in FIELDS)
        if unknown:
            raise ExpectError(
                f"{where} has fields the contract does not know: {', '.join(unknown)}"
            )
        try:
            return cls(
                duration_s=_number(raw, "duration_s"),
                width=_count(raw, "width"),
                height=_count(raw, "height"),
                fps=_number(raw, "fps"),
                has_audio=_flag(raw, "has_audio"),
                window=_window(raw),
            )
        except ExpectError as error:
            raise ExpectError(f"{where}/{error}") from error


def _stated(raw: Mapping[str, object], key: str) -> object:
    """The value of `key`, None when it is left out; a JSON null is no value the contract allows."""
    if key not in raw:
        return None
    value = raw[key]
    if value is None:
        raise _refused(key, value)
    return value


def _number(raw: Mapping[str, object], key: str) -> float | None:
    value = _stated(raw, key)
    if value is None:
        return None
    if not is_number(value):
        raise _refused(key, value)
    return float(value)


def _count(raw: Mapping[str, object], key: str) -> int | None:
    value = _stated(raw, key)
    # JSON Schema counts 1920.0 as an integer, so the reader does as well.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if value is None or is_whole(value):
        return value
    raise _refused(key, value)


def _flag(raw: Mapping[str, object], key: str) -> bool | None:
    value = _stated(raw, key)
    if value is None or isinstance(value, bool):
        return value
    raise _refused(key, value)


def _window(raw: Mapping[str, object]) -> Window | None:
    value = _stated(raw, "window")
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _refused("window", value)
    unknown = sorted(str(key) for key in value if key not in WINDOW_FIELDS)
    missing = [key for key in WINDOW_FIELDS if key not in value]
    if unknown or missing:
        raise ExpectError(
            f"window must hold in_s and out_s and nothing else, "
            f"got {', '.join(unknown + missing) or 'neither'}"
        )
    if not (is_number(value["in_s"]) and is_number(value["out_s"])):
        raise ExpectError(f"window/in_s and window/out_s must be numbers, got {quoted(value)}")
    return Window(float(value["in_s"]), float(value["out_s"]))
