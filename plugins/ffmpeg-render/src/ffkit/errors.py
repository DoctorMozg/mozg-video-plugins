"""Errors that end an ffkit run with a message for people instead of a traceback."""

from __future__ import annotations


class FfkitError(RuntimeError):
    """Base of every error the command line reports without a traceback."""


class ManifestError(FfkitError):
    """The manifest cannot be read or lacks something the render needs; the message names it."""


class PlanError(FfkitError):
    """The manifest cannot be laid out as a film: a shot that must play has no picture, a window
    lies past its file, or a media file is missing."""


class ProbeError(FfkitError):
    """ffprobe is missing, too slow, or cannot read a file."""


class RenderError(FfkitError):
    """ffmpeg failed, ran out of time, or the output could not be placed under its name."""


class GraphicsError(FfkitError):
    """A graphics page cannot be rendered: no Chrome, a page that breaks the contract, a bad
    parameter, or a browser or encoder that failed."""


class DependencyError(FfkitError):
    """A package or model file a command needs is missing; the message says how to get it."""


class MusicError(FfkitError):
    """A music search, download, licence check or licence record failed; the message says why."""
