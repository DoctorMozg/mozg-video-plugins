"""Replaces a file in one step, so a failure leaves the old file whole and no half-written one."""

from __future__ import annotations

import logging
import os
import secrets
import shutil
from pathlib import Path

from dramakit.errors import DramaError

LOG = logging.getLogger(__name__)


def write_text_atomically(path: Path, text: str) -> None:
    """Replaces the file with `text` through a synced temporary file beside it. A failure is
    refused with the path and the reason, and the file that was there stays as it was.
    """
    if not isinstance(text, str):
        raise ValueError(f"the text for {path} must be a string, got {type(text).__name__}")
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise DramaError(f"cannot write {path}: the text is not UTF-8 ({error.reason})") from error
    temp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        _write_synced(temp, data)
        # A file that is replaced keeps the permissions its owner gave it.
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    except OSError as error:
        temp.unlink(missing_ok=True)
        LOG.warning("could not write %s: %s", path, error)
        raise DramaError(f"cannot write {path}: {error.strerror or error}") from error
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    LOG.debug("wrote %d bytes to %s", len(data), path)


def _write_synced(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        # The data must be on disk before the swap, or a crash could leave an empty file.
        os.fsync(handle.fileno())
