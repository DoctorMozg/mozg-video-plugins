"""JSON Schema's idea of a type and of two equal values, where Python's differs on `bool`."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping

TYPE_NAMES = ("null", "boolean", "integer", "number", "string", "array", "object")


def number_of(value: object) -> int | float | None:
    """The value when JSON calls it a number, else None; `true` is an `int` only in Python."""
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def integer_of(value: object) -> int | None:
    """The value as an `int` when JSON calls it an integer: `2.0` is one, `true` is not."""
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


_TESTS: dict[str, Callable[[object], bool]] = {
    "null": lambda value: value is None,
    "boolean": lambda value: isinstance(value, bool),
    "integer": lambda value: integer_of(value) is not None,
    "number": lambda value: number_of(value) is not None,
    "string": lambda value: isinstance(value, str),
    "array": lambda value: isinstance(value, list),
    "object": lambda value: isinstance(value, Mapping),
}


def is_type(value: object, name: str) -> bool:
    """Whether decoded JSON has the JSON Schema type: `true` is no number, `1.0` is an integer."""
    test = _TESTS.get(name)
    if test is None:
        raise ValueError(f"{name!r} is not a JSON Schema type; the types are {list(TYPE_NAMES)}")
    return test(value)


def same_value(left: object, right: object) -> bool:
    """JSON equality: `1` equals `1.0` but neither equals `true`, and containers compare deeply."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(
            same_value(left[key], right[key]) for key in left
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            same_value(one, other) for one, other in zip(left, right, strict=True)
        )
    return left == right


def value_key(value: object) -> Hashable:
    """A key under which two values collide exactly when `same_value` calls them equal."""
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, Mapping):
        return ("object", frozenset((name, value_key(member)) for name, member in value.items()))
    if isinstance(value, list):
        return ("array", tuple(value_key(item) for item in value))
    if isinstance(value, str):
        return ("string", value)
    if value is None:
        return ("null", None)
    # `1` and `1.0` hash and compare alike in Python, which is what JSON wants of numbers.
    return ("number", value)
