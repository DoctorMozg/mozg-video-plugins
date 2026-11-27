"""Text from a package as the plan checks compare it."""

from __future__ import annotations

from dramakit.text import folded


def compared(text: str | None) -> str | None:
    """The text in the form two spellings are compared in; None when it holds nothing."""
    return None if text is None else folded(text) or None
