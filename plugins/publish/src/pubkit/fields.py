"""Typed reading of the members of a decoded JSON object, taking only what a reader asks for."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import TypeVar

from pubkit.errors import PackageError
from pubkit.validate import is_number, is_whole

E = TypeVar("E", bound=StrEnum)
T = TypeVar("T")

_ROOT = "the document"
# What a member holds when it is there and says nothing.
_EMPTY: tuple[object, ...] = ("", [], {})


def describe(value: object) -> str:
    """A decoded JSON value in the words of a refusal."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, str):
        return "text"
    return "a number"


class Fields:
    """The members of one JSON object. A member that is absent or null is unset, one of the
    wrong type is an error that names its place, and members nobody asks for are never looked at.
    """

    def __init__(self, data: object, path: str) -> None:
        if not isinstance(data, dict):
            raise PackageError(f"{path or _ROOT} must be an object, got {describe(data)}")
        self._data: dict[str, object] = data
        self.path = path

    def place(self, key: str) -> str:
        return f"{self.path}.{key}" if self.path else key

    def has(self, key: str) -> bool:
        return self._data.get(key) is not None

    def is_blank(self) -> bool:
        """Whether no member holds anything: each is null or an empty text, list or object."""
        return all(value is None or value in _EMPTY for value in self._data.values())

    def text(self, key: str) -> str:
        return self._required(key, self.maybe_text(key))

    def maybe_text(self, key: str) -> str | None:
        value = self._data.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise self._wrong(key, "text", value)
        return value

    def number(self, key: str) -> float:
        return self._required(key, self.maybe_number(key))

    def maybe_number(self, key: str) -> float | None:
        value = self._data.get(key)
        if value is None:
            return None
        if not is_number(value):
            raise self._wrong(key, "a number", value)
        return float(value)

    def seconds(self, key: str) -> float:
        """A length in seconds, any positive or zero amount; one with no fraction is kept whole,
        so a message says 4 and a document says 4, not 4.0.
        """
        value = self.number(key)
        return int(value) if value.is_integer() else value

    def whole(self, key: str) -> int:
        return self._required(key, self.maybe_whole(key))

    def maybe_whole(self, key: str) -> int | None:
        """A whole number; JSON Schema reads 4.0 as an integer, so this does too."""
        value = self._data.get(key)
        if value is None:
            return None
        if is_whole(value) or (is_number(value) and float(value).is_integer()):
            return int(value)
        raise self._wrong(key, "a whole number", value)

    def flag(self, key: str) -> bool:
        return self._required(key, self.maybe_flag(key))

    def maybe_flag(self, key: str) -> bool | None:
        value = self._data.get(key)
        if value is None:
            return None
        if not isinstance(value, bool):
            raise self._wrong(key, "true or false", value)
        return value

    def choice(self, key: str, kind: type[E]) -> E:
        return self._required(key, self.maybe_choice(key, kind))

    def maybe_choice(self, key: str, kind: type[E]) -> E | None:
        word = self.maybe_text(key)
        return None if word is None else _member(word, kind, self.place(key))

    def choices(self, key: str, kind: type[E]) -> tuple[E, ...]:
        """A list of words of `kind`, kept in the order written; a list that is absent is empty."""
        return tuple(
            _member(word, kind, f"{self.place(key)}[{index}]")
            for index, word in enumerate(self.texts(key))
        )

    def texts(self, key: str) -> tuple[str, ...]:
        """A list of text; a list that is absent is empty."""
        return tuple(
            _text_item(item, f"{self.place(key)}[{index}]")
            for index, item in enumerate(self._list(key))
        )

    def numbers(self, key: str) -> tuple[float, ...]:
        """A list of numbers; a list that is absent is empty."""
        return tuple(
            _number_item(item, f"{self.place(key)}[{index}]")
            for index, item in enumerate(self._list(key))
        )

    def text_map(self, key: str) -> Mapping[str, str]:
        """An object whose members are all text; an object that is absent is empty."""
        value = self._data.get(key)
        if value is None:
            return MappingProxyType({})
        if not isinstance(value, dict):
            raise self._wrong(key, "an object", value)
        return MappingProxyType(
            {name: _text_item(item, f"{self.place(key)}.{name}") for name, item in value.items()}
        )

    def items(self, key: str, read: Callable[[Fields], T]) -> tuple[T, ...]:
        """Reads each object of a list with `read`; a list that is absent is empty."""
        return tuple(
            _read(Fields(item, f"{self.place(key)}[{index}]"), read)
            for index, item in enumerate(self._list(key))
        )

    def maybe_item(self, key: str, read: Callable[[Fields], T]) -> T | None:
        value = self._data.get(key)
        return None if value is None else _read(Fields(value, self.place(key)), read)

    def item(self, key: str, read: Callable[[Fields], T]) -> T:
        return self._required(key, self.maybe_item(key, read))

    def _list(self, key: str) -> list[object]:
        value = self._data.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            raise self._wrong(key, "a list", value)
        return value

    def _required(self, key: str, value: T | None) -> T:
        if value is None:
            raise PackageError(f"{self.place(key)} is missing")
        return value

    def _wrong(self, key: str, expected: str, value: object) -> PackageError:
        return PackageError(f"{self.place(key)} must be {expected}, got {describe(value)}")


def _member(word: str, kind: type[E], place: str) -> E:
    try:
        return kind(word)
    except ValueError:
        options = [member.value for member in kind]
        raise PackageError(f"{place} must be one of {options}, got {word!r}") from None


def _text_item(item: object, place: str) -> str:
    if not isinstance(item, str):
        raise PackageError(f"{place} must be text, got {describe(item)}")
    return item


def _number_item(item: object, place: str) -> float:
    if not is_number(item):
        raise PackageError(f"{place} must be a number, got {describe(item)}")
    return float(item)


def _read(fields: Fields, read: Callable[[Fields], T]) -> T:
    # A model that refuses what it is given (a waiver without a day) raises ValueError.
    try:
        return read(fields)
    except ValueError as error:
        raise PackageError(f"{fields.path}: {error}") from error
