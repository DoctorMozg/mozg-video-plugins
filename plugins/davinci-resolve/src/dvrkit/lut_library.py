"""Puts a look's .cube where Resolve reads LUTs, under a name that carries a digest of its text."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from dvrkit.errors import ResolveError

logger = logging.getLogger("dvrkit.lut_library")

DIGEST_LENGTH = 10
# These become path parts, so nothing that could climb out of a folder is accepted.
_SAFE_PART = re.compile(r"[A-Za-z0-9_]{1,40}")
_UNSAFE_CHAR = re.compile(r"[^A-Za-z0-9_]")


def safe_stem(name: str) -> str:
    """A file stem as a LUT name LutLibrary takes: any other character an underscore, cut to 40."""
    if not isinstance(name, str) or not name:
        raise ValueError(f"the stem must be a non-empty str, got {name!r}")
    return _UNSAFE_CHAR.sub("_", name)[:40]


def _require_safe(part: str, what: str) -> None:
    if not isinstance(part, str) or not _SAFE_PART.fullmatch(part):
        raise ValueError(f"{what} must be 1 to 40 letters, digits or underscores, got {part!r}")


def _require_directory(directory: Path, what: str) -> None:
    if not isinstance(directory, Path):
        raise ValueError(f"{what} must be a pathlib.Path, got {directory!r}")


def _look_bytes(text: str) -> bytes:
    """The bytes a look is stored as; ASCII keeps the digest and the file identical everywhere."""
    if not isinstance(text, str):
        raise ValueError(f"the LUT text must be a str, got {type(text).__name__}")
    if not text.strip():
        raise ValueError("the LUT text is empty")
    try:
        return text.encode("ascii")
    except UnicodeEncodeError as error:
        raise ValueError(
            f"a .cube must be ASCII text, but {text[error.start]!r} at position "
            f"{error.start} is not"
        ) from error


def _file_name(stem: str, data: bytes) -> str:
    _require_safe(stem, "the LUT name")
    return f"{stem}_{hashlib.sha256(data).hexdigest()[:DIGEST_LENGTH]}.cube"


def _create_or_read(path: Path, data: bytes) -> bytes | None:
    """Creates the file with `data`, or returns what is already there; it never replaces."""
    try:
        with path.open("xb") as handle:
            handle.write(data)
    except FileExistsError:
        return path.read_bytes()
    return None


class LutLibrary:
    """Keeps two copies of a look: a record folder and the LUT folder that SetLUT reads from."""

    def __init__(self, folder: str, record_dir: Path, library_dir: Path) -> None:
        _require_safe(folder, "the LUT folder")
        _require_directory(record_dir, "record_dir")
        _require_directory(library_dir, "library_dir")
        self._folder = folder
        self._record_dir = record_dir
        self._library_dir = library_dir

    def relative_name(self, stem: str, text: str) -> str:
        """The path SetLUT takes, relative to Resolve's LUT folder; a changed text changes it."""
        return self._relative(_file_name(stem, _look_bytes(text)))

    def install(self, stem: str, text: str) -> str:
        """Writes the look into both folders unless it is already there; returns the SetLUT path."""
        data = _look_bytes(text)
        name = _file_name(stem, data)
        relative = self._relative(name)
        # The record goes first: when the library refuses, the record shows what was meant.
        self._place(self._record_dir / name, data)
        self._place(self._library_dir / relative, data)
        return relative

    def _relative(self, name: str) -> str:
        return f"{self._folder}/{name}"

    @staticmethod
    def _place(path: Path, data: bytes) -> None:
        """The same look already there is left alone; a different one is never replaced."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            held = _create_or_read(path, data)
        except OSError as error:
            logger.error("cannot write the LUT %s: %s", path, error)
            raise ResolveError(f"cannot write the LUT {path}: {error}") from error
        if held is None:
            logger.info("LUT written: %s", path)
        elif held != data:
            raise ResolveError(
                f"{path} already holds another look under this name; not overwriting it"
            )
        else:
            logger.info("LUT already in place: %s", path)
