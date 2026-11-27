"""Where a download lands: safe names, an exclusive `.part`, and moves that never replace a file."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from falkit.errors import FalError
from falkit.fetch_embedding import EMBEDDING_SUFFIX, EMBEDDING_TYPE
from falkit.fetch_mesh import COMPANION_SUFFIXES, MESH_SUFFIX, MESH_TYPES
from falkit.ledger_events import MAX_URLS
from falkit.models import MODEL_KINDS
from falkit.text import quoted

LOG = logging.getLogger(__name__)

MAX_STEM_CHARS = 80
MAX_REJECTED_COPIES = 99
# A call can return as many files as the ledger can hold links for; the cut keeps room for `-100`.
MAX_FILES = MAX_URLS
NUMBER_CHARS = len(f"-{MAX_FILES}")
FILE_MODE = 0o644
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_GIVEN_STEM = re.compile(rf"[A-Za-z0-9][A-Za-z0-9._-]{{0,{MAX_STEM_CHARS - 1}}}")

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
# Only these suffixes are taken from a URL, so a name cannot smuggle a path or a program type.
KNOWN_EXTENSIONS = frozenset(
    {
        *(".mp4", ".mov", ".webm", ".mkv"),
        *IMAGE_SUFFIXES,
        *(".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"),
        EMBEDDING_SUFFIX,
        MESH_SUFFIX,
        *COMPANION_SUFFIXES,
    }
)
EXTENSIONS_BY_KIND = {
    "video": ".mp4",
    "image": ".png",
    "speech": ".mp3",
    "music": ".mp3",
    "mesh": MESH_SUFFIX,
}
FALLBACK_EXTENSION = ".bin"
# fal states no format for a sound, so one whose link has no suffix is named by the type sent.
EXTENSIONS_BY_TYPE = {
    **dict.fromkeys(("audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"), ".wav"),
    **dict.fromkeys(("audio/mpeg", "audio/mp3"), ".mp3"),
    **dict.fromkeys(("audio/mp4", "audio/x-m4a"), ".m4a"),
    **dict.fromkeys(("audio/flac", "audio/x-flac"), ".flac"),
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
}


class PathTakenError(FalError):
    """A file, a link or a `.part` is already at a path the download needs; it is never replaced."""


@dataclass(frozen=True)
class Slot:
    """The final name of a download and the `.part` next to it where the bytes arrive first."""

    final: Path
    part: Path


def safe_stem(text: str, fallback: str = "file") -> str:
    """A name made from data (a URL, an id): letters, digits and `._-`, no leading dot."""
    cleaned = _UNSAFE.sub("_", text).strip("._-")[:MAX_STEM_CHARS].rstrip("._-")
    return cleaned or fallback


def require_stem(text: object) -> str:
    """A name a person chose: refused when it would have to be changed to be safe."""
    if not isinstance(text, str) or not _GIVEN_STEM.fullmatch(text):
        raise ValueError(
            f"name must start with a letter or digit and hold only letters, digits and ._- "
            f"(at most {MAX_STEM_CHARS} characters), got {quoted(text)}"
        )
    return text


def numbered_stems(stem: str, count: int) -> tuple[str, ...]:
    """The names of a call's files: the name itself for one file, else `name-1` to `name-N`."""
    require_stem(stem)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_FILES:
        raise ValueError(f"count must be a whole number from 1 to {MAX_FILES}, got {quoted(count)}")
    if count == 1:
        return (stem,)
    return tuple(
        f"{stem[: MAX_STEM_CHARS - NUMBER_CHARS]}-{number}" for number in range(1, count + 1)
    )


def extension_for(url: str, kind: str | None) -> str:
    """The URL's own suffix if it is a media one, else the usual one of the kind."""
    suffix = _url_suffix(url)
    if suffix in KNOWN_EXTENSIONS:
        return suffix
    if kind is not None and kind in MODEL_KINDS:
        return EXTENSIONS_BY_KIND.get(kind, FALLBACK_EXTENSION)
    return FALLBACK_EXTENSION


def named_by_type(slot: Slot, kind: str | None, content_type: str | None) -> Slot:
    """A speaker embedding takes `.safetensors`, a GLB `.glb`, and a sound named `.bin` the audio
    type's suffix."""
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type == EMBEDDING_TYPE and slot.final.suffix != EMBEDDING_SUFFIX:
        return Slot(slot.final.with_suffix(EMBEDDING_SUFFIX), slot.part)
    if media_type in MESH_TYPES and slot.final.suffix != MESH_SUFFIX:
        return Slot(slot.final.with_suffix(MESH_SUFFIX), slot.part)
    if kind != "sound" or slot.final.suffix != FALLBACK_EXTENSION:
        return slot
    extension = EXTENSIONS_BY_TYPE.get(media_type)
    if extension is None:
        return slot
    return Slot(slot.final.with_suffix(extension), slot.part)


def _url_suffix(url: str) -> str:
    try:
        return Path(unquote(urlsplit(url).path)).suffix.lower()
    except ValueError:
        return ""


def reserve(directory: Path, stem: str, extension: str) -> Slot:
    """Makes the folder if it is missing, and refuses a name that is taken, a link included."""
    if not isinstance(directory, Path):
        raise ValueError(f"directory must be a Path, got {quoted(directory)}")
    require_stem(stem)
    if extension != EMBEDDING_SUFFIX and not re.fullmatch(r"\.[a-z0-9]{1,8}", extension):
        raise ValueError(f"extension must look like .mp4, got {quoted(extension)}")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError) as error:
        raise PathTakenError(f"{directory} exists and is not a folder") from error
    slot = Slot(directory / f"{stem}{extension}", directory / f"{stem}{extension}.part")
    for path in (slot.final, slot.part):
        if os.path.lexists(path):
            LOG.warning("name refused: %s is taken", path.name)
            raise PathTakenError(f"{path} already exists and is never replaced")
    return slot


def open_part(slot: Slot) -> BinaryIO:
    """Creates the `.part` for writing; it fails if anything, even a dangling link, is there."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        descriptor = os.open(slot.part, flags, FILE_MODE)
    except FileExistsError as error:
        raise PathTakenError(f"{slot.part} already exists and is never replaced") from error
    return os.fdopen(descriptor, "wb")


def publish(slot: Slot) -> Path:
    """Gives the finished `.part` its final name, unless something took that name meanwhile."""
    _move_without_replacing(slot.part, slot.final)
    LOG.info("published as %s", slot.final.name)
    return slot.final


def quarantine(slot: Slot) -> Path:
    """Keeps a file that failed verification as `<name>.rejected`, numbered when that is taken."""
    for candidate in _rejected_names(slot.final):
        try:
            _move_without_replacing(slot.part, candidate)
        except PathTakenError:
            continue
        LOG.warning("download kept as %s because it failed verification", candidate.name)
        return candidate
    raise PathTakenError(f"{slot.final}.rejected has {MAX_REJECTED_COPIES} copies already")


def discard_part(slot: Slot) -> None:
    """Removes the `.part` of a download that did not finish; nothing else is ever deleted."""
    try:
        slot.part.unlink()
    except FileNotFoundError:
        return
    LOG.info("removed the unfinished %s", slot.part.name)


def _rejected_names(final: Path) -> Iterator[Path]:
    yield final.with_name(f"{final.name}.rejected")
    for number in range(2, MAX_REJECTED_COPIES + 1):
        yield final.with_name(f"{final.name}.rejected.{number}")


def _move_without_replacing(source: Path, target: Path) -> None:
    """A hard link fails if the target exists; a file system without links gets a checked rename."""
    try:
        os.link(source, target)
    except FileExistsError as error:
        raise PathTakenError(f"{target} already exists and is never replaced") from error
    except OSError as error:
        LOG.info("no hard links here (%s), moving with a rename", error.strerror or "unsupported")
        if os.path.lexists(target):
            raise PathTakenError(f"{target} already exists and is never replaced") from error
        os.rename(source, target)
    else:
        source.unlink()
