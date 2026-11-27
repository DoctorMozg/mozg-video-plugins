"""What dvr-prepare does to the file system: bounded reads, hashes and free space."""

from __future__ import annotations

import hashlib
import logging
import shutil
import stat
from pathlib import Path
from typing import Protocol

from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError, read_capped
from dvrkit.errors import ResolveError
from dvrkit.prepare_estimate import describe_size
from dvrkit.prepare_model import shown
from dvrkit.probe import MediaFacts
from dvrkit.report import quoted
from dvrkit.validate import require_positive, require_text

LOG = logging.getLogger(__name__)


class PrepareInputError(ResolveError):
    """An input of the run cannot be used: it is missing, unreadable, too big or no JSON."""


class Hasher(Protocol):
    """Reads a file and gives the SHA-256 of its bytes as lowercase hex."""

    def hash_file(self, path: Path) -> str: ...


class Prober(Protocol):
    """Reads the facts of a media file; the real one is `MediaProber`."""

    def probe(self, path: Path) -> MediaFacts: ...


class Sha256Hasher:
    def hash_file(self, path: Path) -> str:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()


def read_bounded(path: Path, what: str, limit: int = MAX_JSON_BYTES) -> bytes:
    """The bytes of a regular file of at most `limit` bytes, read once."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    require_text(what, "what")
    limit = int(require_positive(limit, "limit"))
    named = f"{what} {shown(path)}"
    try:
        info = path.stat()
    except FileNotFoundError:
        raise PrepareInputError(f"{named} does not exist") from None
    except OSError as error:
        raise PrepareInputError(f"{named} cannot be read ({error.strerror or error})") from error
    if stat.S_ISDIR(info.st_mode):
        raise PrepareInputError(f"{named} is a folder, not a file")
    if not stat.S_ISREG(info.st_mode):
        raise PrepareInputError(f"{named} is not a regular file; a pipe could block the read")
    try:
        return read_capped(path, limit)
    except FileTooLargeError:
        raise PrepareInputError(f"{named} is larger than {describe_size(limit)}") from None
    except OSError as error:
        raise PrepareInputError(f"{named} cannot be read ({error.strerror or error})") from error


def free_bytes(folder: Path) -> int | None:
    """Free bytes where `folder` is or would be made: the nearest folder that exists is asked."""
    try:
        nearest = folder
        while not nearest.exists() and nearest.parent != nearest:
            nearest = nearest.parent
        return shutil.disk_usage(nearest).free
    except OSError as error:
        LOG.warning("free space of %s is unknown: %s", shown(folder), error)
        return None
