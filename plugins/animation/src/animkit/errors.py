"""Errors that end an animkit run with a message for people instead of a traceback."""

from __future__ import annotations


class AnimError(RuntimeError):
    """Base of every error the command line reports without a traceback."""


class GraphicsError(AnimError):
    """A page cannot be rendered: no Chrome, a page that breaks the contract, or a browser or
    encoder that failed. The vendored renderer raises it under this name."""
