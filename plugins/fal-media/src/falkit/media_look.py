"""One look at a local file: the kind of media it is, or why it cannot go up."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.fetch_embedding import EmbeddingError, is_embedding, read_embedding
from falkit.fetch_probe import Inspection, ProbeError, inspect_file
from falkit.fetch_process import ProcessRunner, ToolError
from falkit.media_files import file_problem
from falkit.media_kinds import EMBEDDING, MediaKind, decoding_problem, kind_of
from falkit.text import clipped

LOG = logging.getLogger(__name__)

_PATH_CHARS = 160


@dataclass(frozen=True)
class Look:
    """What one look at a file found: the kind of media it is, or why it cannot go up."""

    kind: MediaKind | None
    problem: str | None = None
    found: Inspection | None = None


def named(path: Path) -> str:
    """The path as a message shows it: cut, so that a long one cannot flood the line."""
    return clipped(str(path), _PATH_CHARS)


def look_at(path: Path, limit: int, runner: ProcessRunner) -> Look:
    """Stats and probes a file that must weigh at most `limit` bytes; a fault is the answer."""
    try:
        info = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return Look(None, f"{named(path)} does not exist")
    except OSError as error:
        return Look(None, f"{named(path)} cannot be read: {error.strerror or error}")
    problem = file_problem(info, limit)
    if problem is not None:
        return Look(None, f"{named(path)} {problem}")
    if is_embedding(path):
        # A cloned voice is a tensor file with no sound, so ffprobe has nothing to say about it.
        return _look_at_embedding(path)
    try:
        found = inspect_file(path, runner)
    except ProbeError as error:
        return Look(None, str(error))
    except ToolError as error:
        LOG.warning("%s could not be looked at: %s", path.name, error)
        return Look(None, f"{error}, so {named(path)} cannot be checked")
    undecodable = decoding_problem(found)
    if undecodable is not None:
        return Look(None, f"{named(path)} is no picture, video or sound: {undecodable}")
    LOG.debug("%s is a %s", path.name, kind_of(found))
    return Look(kind_of(found), found=found)


def _look_at_embedding(path: Path) -> Look:
    try:
        read_embedding(path)
    except EmbeddingError as error:
        LOG.warning("%s is no voice embedding: %s", path.name, error)
        return Look(None, f"{named(path)}: {error}")
    return Look(EMBEDDING)
