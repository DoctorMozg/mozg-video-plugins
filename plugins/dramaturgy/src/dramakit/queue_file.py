"""The queue file on disk: read whole, and replaced whole through the shared atomic writer."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Final

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

# A queue holds a few dozen rows; a file past this is not one.
MAX_QUEUE_BYTES: Final = 1_000_000
_WHAT: Final = "queue file"


def read_queue_text(path: Path) -> str | None:
    """The text of the queue file, or None where there is no such file."""
    if not path.exists() and not path.is_symlink():
        LOG.debug("no queue file at %s", path)
        return None
    data = read_capped(path, _WHAT, MAX_QUEUE_BYTES, DramaError)
    return decode_utf8(data, _WHAT, path, DramaError)


def write_queue_text(path: Path, text: str, expected: str | None) -> None:
    """Replaces the file with `text` in one step; `expected` is what the caller read from it.
    A file that changed since then is left alone, so two writers cannot undo each other.
    """
    if not path.parent.is_dir():
        raise DramaError(f"the folder of the queue file does not exist: {path.parent}")
    if read_queue_text(path) != expected:
        LOG.warning("%s changed under the command that was about to write it", path)
        raise DramaError(f"{path} changed while it was being updated; nothing was written")
    write_text_atomically(path, text)
