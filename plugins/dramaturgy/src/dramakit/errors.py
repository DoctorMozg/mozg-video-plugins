"""Errors that end a dramakit run with a message for people instead of a traceback."""

from __future__ import annotations


class DramaError(RuntimeError):
    """An input or a data file cannot be used; the message says which and what to change."""


class DataFileError(DramaError):
    """A data file shipped with the plugin is missing, unreadable or breaks its own rules."""


class CheckError(DramaError):
    """A check broke while it ran, which is a bug in the plugin; the message names the check."""


class PackageError(DramaError):
    """A production package cannot be read, or does not fit the contract; the message says where."""


# It lives here, not with the subject, so that the command line can catch it without loading checks.
class Unavailable(Exception):
    """What a check needs is not there; the check is skipped and the reason is reported."""
