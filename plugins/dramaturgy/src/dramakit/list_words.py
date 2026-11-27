"""A short list of names or phrases written as one piece of a sentence."""

from __future__ import annotations

from collections.abc import Sequence

from dramakit.validate import require_text


def and_list(items: Sequence[str]) -> str:
    """The items joined as `a`, `a and b` or `a, b and c`; every item must hold text."""
    if not items:
        raise ValueError("a list of words needs at least one item")
    for each in items:
        require_text(each, "item")
    if len(items) == 1:
        return items[0]
    return f"{', '.join(items[:-1])} and {items[-1]}"
