"""Local media files as an upload sees them: a size check, a hash, a type, a picture read whole."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Final

from falkit.media_exif import metadata_format, picture_format
from falkit.text import quoted
from falkit.validate import require_whole

CHUNK_BYTES: Final = 1 << 20
OCTET_STREAM: Final = "application/octet-stream"
# Taken from the suffix and only shown to the person: fal documents no content-type field.
CONTENT_TYPES: Final = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}
# RIFF, its size and WEBP: the longest signature of the formats that are read.
_SIGNATURE_BYTES: Final = 12


def _require_path(path: object) -> None:
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")


def content_type_of(path: Path) -> str:
    """The content type a file name suggests; octet-stream when the suffix says nothing."""
    _require_path(path)
    return CONTENT_TYPES.get(path.suffix.lower(), OCTET_STREAM)


def file_problem(info: os.stat_result, max_bytes: int) -> str | None:
    """Why a file cannot go up as a prepared upload, or None when its kind and size are fine."""
    if not stat.S_ISREG(info.st_mode):
        return "is not a regular file"
    if info.st_size == 0:
        return "is empty, and fal takes a file of 1 byte or more"
    if info.st_size > max_bytes:
        return f"is {info.st_size} bytes, over the limit of {max_bytes} bytes for a prepared upload"
    return None


def sha256_of(path: Path) -> tuple[str, int]:
    """The hash and the size of the bytes read from a file, which is read once, in blocks."""
    _require_path(path)
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as file:
        while block := file.read(CHUNK_BYTES):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def _read_if(path: Path, max_bytes: int, recognised: Callable[[bytes], object]) -> bytes | None:
    _require_path(path)
    require_whole(max_bytes, "max_bytes", 1)
    with path.open("rb") as file:
        head = file.read(min(_SIGNATURE_BYTES, max_bytes))
        if recognised(head) is None:
            return None
        return head + file.read(max_bytes - len(head))


def read_picture(path: Path, max_bytes: int) -> bytes | None:
    """The bytes of a JPEG or PNG file, at most `max_bytes` of them; None for any other file."""
    return _read_if(path, max_bytes, picture_format)


def read_tagged(path: Path, max_bytes: int) -> bytes | None:
    """The bytes of a JPEG, PNG, WebP or TIFF, at most `max_bytes`; None for any other file."""
    return _read_if(path, max_bytes, metadata_format)
