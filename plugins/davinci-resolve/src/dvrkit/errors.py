"""Errors shared by the tools that drive Resolve."""

from __future__ import annotations


class ResolveError(RuntimeError):
    """Resolve is missing, in the wrong state, or did not take a call; the message says which."""


def require(result: object, action: str) -> None:
    """Resolve answers False or None without saying why, so each answer is checked and named."""
    if not action.strip():
        raise ValueError("require needs the name of the action it is checking")
    if not result:
        raise ResolveError(f"Resolve refused to {action}")
