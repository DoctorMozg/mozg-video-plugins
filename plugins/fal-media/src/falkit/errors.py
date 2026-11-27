"""Errors shared by the falkit modules."""

from __future__ import annotations


class FalError(RuntimeError):
    """A file, a request or a setting breaks a rule of fal-media; the message says which."""
