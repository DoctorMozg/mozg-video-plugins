"""The checks that the readers of `shows`, its parts and joins share; a refusal names its place."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TypeGuard, TypeVar

from falkit.text import quoted

T = TypeVar("T")

TEXT = "a non-empty text"


class ShowsError(ValueError):
    """A `shows` or a join that breaks the generation-plan contract; the message names the place."""


def is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def is_flag(value: object) -> TypeGuard[bool]:
    return isinstance(value, bool)


def refused(where: str, wanted: str, value: object) -> ShowsError:
    shown = "null" if value is None else quoted(value)
    return ShowsError(f"{where} must be {wanted}, got {shown}")


def held(value: T | None, holds: Callable[[object], TypeGuard[T]], key: str, wanted: str) -> None:
    """Refuses a value that is set and not of the kind the contract allows."""
    if value is not None and not holds(value):
        raise refused(key, wanted, value)


def member(
    body: Mapping[str, object],
    key: str,
    where: str,
    holds: Callable[[object], TypeGuard[T]],
    wanted: str,
) -> T | None:
    """A member of the object, None when left out; a JSON null is no value the contract has."""
    if key not in body:
        return None
    value = body[key]
    if holds(value):
        return value
    raise refused(f"{where}/{key}", wanted, value)


def required(
    body: Mapping[str, object],
    key: str,
    where: str,
    holds: Callable[[object], TypeGuard[T]],
    wanted: str,
) -> T:
    """A member the contract requires; left out, the object is refused for lacking it."""
    found = member(body, key, where, holds, wanted)
    if found is None:
        article = "an" if key[0] in "aeiou" else "a"
        raise ShowsError(f"{where} needs {article} {key}")
    return found


def object_of(raw: object, where: str, known: tuple[str, ...]) -> Mapping[str, object]:
    """The object with only keys the contract knows, else a refusal naming the strays."""
    if not isinstance(raw, dict):
        raise refused(where, "an object", raw)
    unknown = sorted(str(key) for key in raw if key not in known)
    if unknown:
        raise ShowsError(f"{where} has fields the contract does not know: {', '.join(unknown)}")
    return raw


def each(
    body: Mapping[str, object], key: str, where: str, read: Callable[[object, str], T]
) -> tuple[T, ...] | None:
    if key not in body:
        return None
    value = body[key]
    if not isinstance(value, list):
        raise refused(f"{where}/{key}", "a list", value)
    return tuple(read(item, f"{where}/{key}[{place}]") for place, item in enumerate(value))


def written(item: object, keys: tuple[str, ...]) -> dict[str, object]:
    """The fields of the dataclass that are set, in the order of the contract."""
    return {key: value for key in keys if (value := getattr(item, key)) is not None}
