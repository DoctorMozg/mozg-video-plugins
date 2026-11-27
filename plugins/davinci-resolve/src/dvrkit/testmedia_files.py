"""Writing files the way dvr-testmedia promises: staged first, never over a name in use."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from dvrkit.cli_io import part_path
from dvrkit.sizes import GIB
from dvrkit.testmedia_kinds import ClipError, require_instance
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)

MIN_FREE_BYTES = GIB

FreeSpace = Callable[[Path], int]


def free_bytes(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def require_room(folder: Path, free_space: FreeSpace = free_bytes) -> None:
    """Refuses a folder on a disk with under one gibibyte left; this disk runs nearly full."""
    require_instance(folder, Path, "folder")
    try:
        free = free_space(folder)
    except OSError as error:
        raise ClipError(f"cannot read the free space of {folder}: {error}") from error
    if free < MIN_FREE_BYTES:
        LOG.warning("refusing to write into %s: %d bytes are free", folder, free)
        raise ClipError(
            f"only {free / GIB:.2f} GiB are free in {folder}; "
            f"at least {MIN_FREE_BYTES // GIB} GiB is needed"
        )


def refuse_taken(path: Path) -> None:
    """Refuses a name that is in use, also as a dangling link, or whose folder is missing."""
    require_instance(path, Path, "path")
    if path.exists() or path.is_symlink():
        raise ClipError(f"refusing to overwrite {path}")
    if not path.parent.is_dir():
        raise ClipError(f"the folder of {path.name} does not exist: {path.parent}")


def place_without_replacing(partial: Path, target: Path) -> None:
    """Gives `partial` its final name; a hard link fails on a taken name where a rename replaces."""
    require_instance(partial, Path, "partial")
    require_instance(target, Path, "target")
    try:
        os.link(partial, target)
    except FileExistsError as error:
        LOG.warning("%s was taken while %s was being written", target, partial.name)
        raise ClipError(f"refusing to overwrite {target}") from error
    except OSError as error:
        raise ClipError(f"cannot place the file at {target}: {error}") from error


def require_written(partial: Path, name: str) -> None:
    """Refuses an output that is missing or empty although the program that wrote it succeeded."""
    require_instance(partial, Path, "partial")
    require_text(name, "name")
    if not partial.is_file() or partial.stat().st_size == 0:
        raise ClipError(f"ffmpeg finished but wrote no file for {name}")


def write_text_once(target: Path, text: str) -> None:
    """Writes `text` as UTF-8 to `target`, which must not exist, through a staging file."""
    require_instance(target, Path, "target")
    require_instance(text, str, "text")
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError(
            f"the text for {target.name} cannot be written as UTF-8: {error}"
        ) from error
    partial = part_path(target)
    refuse_taken(target)
    refuse_taken(partial)
    try:
        handle = partial.open("xb")
    except OSError as error:
        raise ClipError(f"cannot write {partial}: {error}") from error
    # Only now is the staging file ours, so only now may it be removed on the way out.
    try:
        with handle:
            handle.write(data)
        place_without_replacing(partial, target)
    except OSError as error:
        raise ClipError(f"cannot write {target}: {error}") from error
    finally:
        partial.unlink(missing_ok=True)


def sha256_of(path: Path) -> str:
    """Lowercase SHA-256 of the file, read in blocks."""
    require_instance(path, Path, "path")
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
