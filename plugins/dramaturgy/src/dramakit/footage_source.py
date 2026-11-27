"""How a footage file reaches a reader: capped in size, UTF-8, and without a byte order mark."""

from __future__ import annotations

import logging
from pathlib import Path

from dramakit.errors import DramaError
from dramakit.textfile import decode_utf8, read_capped
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

# Some Windows exporters start a UTF-8 file with this, and it hides what the file opens with.
BOM = "\N{BYTE ORDER MARK}"
# A transcript with a line to a word is a few megabytes at most; a larger file is not one.
MAX_SOURCE_BYTES = 16 * 1024 * 1024


def source_text(text: str) -> str:
    """The text a reader works on: a str, without the byte order mark that may open it."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {type(text).__name__}")
    return text.removeprefix(BOM)


def read_source(path: Path, what: str) -> str:
    """The text of the file at `path` as a reader takes it; `what` names the file in refusals."""
    require_text(what, "what")
    data = read_capped(path, what, MAX_SOURCE_BYTES, DramaError)
    text = source_text(decode_utf8(data, what, path, DramaError))
    LOG.debug("read %s from %s: %d bytes", what, path, len(data))
    return text
