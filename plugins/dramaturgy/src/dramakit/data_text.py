"""The values of the data rows as one line of text, for the lines `data` and `rates` print."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from dramakit.text import one_line

_BAND_KEYS = {"low", "high"}


def number_text(number: float) -> str:
    """Ten significant digits, so a float such as 0.1 + 0.2 shows as 0.3."""
    return f"{number:.10g}"


def value_text(value: object) -> str:
    """A value of JSON data in words; a band reads `4 to 30`, a member that is unset is left out."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return number_text(value)
    if isinstance(value, str):
        return one_line(value)
    if isinstance(value, Mapping):
        return _members_text(value)
    if isinstance(value, list | tuple):
        return _items_text(value)
    raise ValueError(f"{type(value).__name__} is not JSON data, so it cannot be shown: {value!r}")


def _members_text(members: Mapping[str, object]) -> str:
    if set(members) == _BAND_KEYS:
        return f"{value_text(members['low'])} to {value_text(members['high'])}"
    shown = [f"{name} {value_text(item)}" for name, item in members.items() if item is not None]
    # A member that holds a list uses commas inside, so the members are told apart by semicolons.
    holds_list = any(isinstance(item, list | tuple) for item in members.values())
    return ("; " if holds_list else ", ").join(shown) or "none"


def _items_text(items: Sequence[object]) -> str:
    if not items:
        return "none"
    holds_structure = any(isinstance(item, Mapping | list | tuple) for item in items)
    return ("; " if holds_structure else ", ").join(value_text(item) for item in items)
