"""Chores the dvr-* command lines share: bounded input files, files that are never overwritten
and output that cannot fail on text."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import logging
import os
import stat
from pathlib import Path
from typing import TextIO

from dvrkit.errors import ResolveError
from dvrkit.report import clipped
from dvrkit.sizes import MIB
from dvrkit.validate import require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

# A path comes from the command line, so what is shown of it is cut.
PATH_LIMIT = 200
# The largest JSON file in the plugin is 262 KB; a manifest or a report is a few thousand entries.
MAX_JSON_BYTES = 32 * MIB
PART_SUFFIX = ".part"
# FAT, exFAT and some network shares refuse hard links; placing a file then falls back to rename.
NO_HARD_LINKS = frozenset({errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.ENOSYS})


class InputFileError(ResolveError):
    """A file named on the command line cannot be used; the message says which and why."""


class FileTooLargeError(OSError):
    """A file is bigger than the limit it was read under; being an OSError, it fails like a read."""

    def __init__(self, path: Path, limit: int) -> None:
        super().__init__(errno.EFBIG, f"file is larger than {limit} bytes", str(path))
        self.limit = limit


def read_capped(path: Path, limit: int = MAX_JSON_BYTES) -> bytes:
    """The bytes of a file of at most `limit`; a bigger one is refused without being read whole."""
    _require_path(path)
    require_whole(limit, "limit", least=1)
    with path.open("rb") as handle:
        # One byte more than allowed shows that the file is too big without reading all of it.
        data = handle.read(limit + 1)
    if len(data) > limit:
        LOG.warning("%s is larger than %d bytes: refused", shown_path(path), limit)
        raise FileTooLargeError(path, limit)
    return data


def read_capped_text(path: Path, limit: int = MAX_JSON_BYTES, encoding: str = "utf-8") -> str:
    """`read_capped` decoded strictly, with line ends turned into newlines like Path.read_text."""
    text = read_capped(path, limit).decode(encoding)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_bounded_text(path: Path, what: str, limit: int) -> str:
    """The UTF-8 text of a regular file of at most `limit` bytes; a bigger one is not read whole."""
    _require_path(path)
    require_text(what, "what")
    require_positive(limit, "limit")
    shown = shown_path(path)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        raise InputFileError(f"{what} not found: {shown}") from None
    except OSError as error:
        raise InputFileError(
            f"{what} {shown} cannot be read ({error.strerror or error})"
        ) from error
    except ValueError as error:
        raise InputFileError(f"{what} {shown} cannot be read ({error})") from error
    # Checked before open(): opening a pipe for reading would wait for a writer.
    if not stat.S_ISREG(mode):
        raise InputFileError(f"{what} {shown} is not a regular file")
    try:
        data = read_capped(path, limit)
    except FileTooLargeError:
        raise InputFileError(f"{what} {shown} is larger than {limit} bytes") from None
    except OSError as error:
        raise InputFileError(
            f"{what} {shown} cannot be read ({error.strerror or error})"
        ) from error
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise InputFileError(f"{what} {shown} is not UTF-8 text ({error.reason})") from error


def json_text(document: object) -> str:
    """Indented JSON with a closing newline; letters stay as they are and NaN is refused."""
    text = json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        # A lone surrogate from a \ud800 escape in a quoted name cannot be written as UTF-8.
        text = json.dumps(document, indent=2)
    return text + "\n"


def part_path(target: Path) -> Path:
    """The name a file is written under until it is whole."""
    _require_path(target, "target")
    return target.with_name(target.name + PART_SUFFIX)


def claim(path: Path) -> None:
    """Makes an empty file at `path`; anything already there, a dangling link too, is refused."""
    _require_path(path)
    with path.open("xb"):
        pass


def place(part: Path, target: Path) -> None:
    """Gives `part` its final name; a file or a link already at `target` is never replaced."""
    _require_path(part, "part")
    _require_path(target, "target")
    try:
        os.link(part, target)
    except OSError as error:
        if error.errno not in NO_HARD_LINKS:
            raise
        LOG.info("no hard links where %r is: moving by rename", target.name)
        # Rename would replace a file that appeared since the check, a gap only this folder has.
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target)) from error
        os.rename(part, target)
        return
    os.unlink(part)


def remove_own(path: Path) -> None:
    """Deletes a file this run made; one that is gone already is no error."""
    _require_path(path)
    with contextlib.suppress(FileNotFoundError):
        path.unlink()


def write_new_text(path: Path, text: str) -> None:
    """Writes a text file that did not exist: whole under its name, or not at all."""
    _require_path(path)
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {text!r}")
    part = part_path(path)
    claim(part)
    try:
        part.write_text(text, encoding="utf-8")
        place(part, path)
    except BaseException:
        remove_own(part)
        raise


def escape_unencodable(stream: TextIO) -> None:
    """Makes a stream write a character it cannot encode as an escape, not fail on it."""
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def _require_path(value: object, name: str = "path") -> None:
    if not isinstance(value, Path):
        raise ValueError(f"{name} must be a Path, got {value!r}")


def shown_path(path: Path) -> str:
    """A path as a message shows it: quoted, on one line and cut."""
    return clipped(repr(str(path)), PATH_LIMIT)
