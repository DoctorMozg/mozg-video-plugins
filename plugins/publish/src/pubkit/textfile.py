"""Reading a file of text with a size cap and a checked encoding, for data files and for scripts."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

LOG = logging.getLogger(__name__)

# Builds the error for a file that is refused; each reader chooses the type its callers catch.
Refusal = Callable[[str], Exception]


def read_capped(path: Path, what: str, max_bytes: int, refuse: Refusal) -> bytes:
    """The bytes of a file of at most `max_bytes`; a larger one is refused through `refuse`."""
    if not path.exists():
        raise FileNotFoundError(f"{what} not found: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"{what} is not a file: {path}")
    try:
        with path.open("rb") as handle:
            # One byte more than allowed shows that the file is too big without reading all of it.
            data = handle.read(max_bytes + 1)
    except OSError as error:
        raise OSError(f"cannot read {what} {path}: {error.strerror or error}") from error
    if len(data) > max_bytes:
        raise refuse(f"{what} is larger than {max_bytes} bytes: {path}")
    return data


def decode_utf8(data: bytes, what: str, path: Path, refuse: Refusal) -> str:
    """The text of UTF-8 bytes; anything else is refused with the place of the first bad byte."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        LOG.warning("%s %s is not UTF-8 text: %s", what, path, error)
        raise refuse(
            f"{what} {path} is not UTF-8 text: {error.reason} at byte {error.start}"
        ) from error
