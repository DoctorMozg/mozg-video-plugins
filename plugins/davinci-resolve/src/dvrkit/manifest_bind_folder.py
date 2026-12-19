"""dvr-manifest bind, the folder: which shot and attempt each file stands for, and the leftovers."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.manifest_bind_io import ID_RULE, BindInputError, is_valid_id, natural_key
from dvrkit.probe_rules import ORIGINS, STILL_ORIGINS
from dvrkit.report import quoted
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)

VIDEO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
PICTURE_EXTENSIONS = (".png", ".jpg", ".jpeg")
# Six digits is far more takes than a shot has; a longer number is a name and not an attempt.
ATTEMPT_DIGITS = 6
FOOTAGE = "footage"

_ATTEMPT = re.compile(rf"(?P<shot>.+)[_.-]a(?P<number>[0-9]{{1,{ATTEMPT_DIGITS}}})")
_SOURCES = ("folder", "ledger")


def extensions_for(origin: str) -> tuple[str, ...]:
    """The file extensions that may stand for a shot of this origin."""
    if origin not in ORIGINS:
        raise ValueError(f"origin must be one of {', '.join(ORIGINS)}, got {origin!r}")
    return PICTURE_EXTENSIONS if origin in STILL_ORIGINS else VIDEO_EXTENSIONS


def split_attempt(stem: str) -> tuple[str, int] | None:
    """('s1', 2) for s1_a2, s1-a2 and s1.a2; None without an attempt suffix, and for attempt 0."""
    found = _ATTEMPT.fullmatch(stem)
    if found is None or int(found["number"]) < 1:
        return None
    return found["shot"], int(found["number"])


@dataclass(frozen=True)
class Ignored:
    """Something a source holds that the manifest has no use for, and why."""

    source: str
    name: str
    reason: str

    def __post_init__(self) -> None:
        if self.source not in _SOURCES:
            raise ValueError(f"source must be one of {', '.join(_SOURCES)}, got {self.source!r}")
        # A file may be called " ", so the name is only required to be there.
        if not isinstance(self.name, str) or not self.name:
            raise ValueError(f"name must be a non-empty text, got {self.name!r}")
        require_text(self.reason, "reason")

    def as_dict(self) -> dict[str, str]:
        return {"source": self.source, "name": self.name, "reason": self.reason}


@dataclass(frozen=True)
class Claim:
    """A file stem says it belongs to `key`, a shot id or, for footage, a clip id."""

    key: str
    attempt: int
    origin: str
    clip: bool = False


@dataclass(frozen=True)
class ScannedFile:
    path: Path
    claims: tuple[Claim, ...]


@dataclass(frozen=True)
class FolderScan:
    files: tuple[ScannedFile, ...]
    ignored: tuple[Ignored, ...]


class NameBook:
    """Which shot, and which attempt of it, a file stem stands for."""

    def __init__(
        self,
        origin: str | None,
        shots: Mapping[str, str],
        footage: Mapping[str, str | None],
        reuse: Mapping[str, str] | None = None,
    ) -> None:
        self._origin = origin
        self._shots = shots
        self._footage = footage
        self._reuse = reuse or {}
        self._clips = frozenset(clip for clip in footage.values() if clip)

    @classmethod
    def open(cls, origin: str) -> NameBook:
        """Without a skeleton: any valid id is a shot, and all shots are of one origin."""
        extensions_for(origin)
        return cls(origin, {}, {})

    @classmethod
    def closed(
        cls,
        shots: Mapping[str, str],
        footage: Mapping[str, str | None],
        reuse: Mapping[str, str] | None = None,
    ) -> NameBook:
        """With a skeleton: its other shots with their origins, its footage shots by clip id.

        `reuse` maps a shot that plays a window of another shot's take to that shot; it has no
        file of its own, so no stem names it.
        """
        for origin in shots.values():
            extensions_for(origin)
        return cls(None, dict(shots), dict(footage), dict(reuse or {}))

    def claims(self, stem: str) -> tuple[Claim, ...]:
        if self._origin is not None:
            return self._open_claims(stem, self._origin)
        found = []
        if stem in self._clips:
            found.append(Claim(stem, 1, FOOTAGE, clip=True))
        # A known id comes first, so s1_a2 is shot s1_a2 when the skeleton has one.
        if stem in self._shots:
            found.append(Claim(stem, 1, self._shots[stem]))
        else:
            split = split_attempt(stem)
            if split is not None and split[0] in self._shots:
                found.append(Claim(split[0], split[1], self._shots[split[0]]))
        return tuple(found)

    def why_not(self, stem: str) -> str:
        """Why a stem that claims nothing is left over."""
        if self._origin is not None:
            return f"{quoted(stem)} is not a valid shot id: {ID_RULE}"
        if stem in self._footage:
            clip = self._footage[stem]
            has = f"clip_id {quoted(clip)}" if clip else "no clip_id"
            return f"shot {quoted(stem)} is footage and is found by its clip_id; it has {has}"
        split = split_attempt(stem)
        for name in (stem, split[0]) if split else (stem,):
            if name in self._reuse:
                return (
                    f"shot {quoted(name)} plays a window of the take of shot "
                    f"{quoted(self._reuse[name])} and has no file of its own"
                )
        return "names no shot or clip of the skeleton"

    @staticmethod
    def _open_claims(stem: str, origin: str) -> tuple[Claim, ...]:
        # Footage has no takes, and a clip called cam_a01 is a clip and not attempt 1 of cam.
        split = None if origin == FOOTAGE else split_attempt(stem)
        if split is not None and is_valid_id(split[0]):
            return (Claim(split[0], split[1], origin),)
        return (Claim(stem, 1, origin),) if is_valid_id(stem) else ()


class FolderScanner:
    """Lists one folder, not the folders in it, and sorts each file into a claim or a leftover."""

    def __init__(self, names: NameBook) -> None:
        self._names = names
        self._files: list[ScannedFile] = []
        self._ignored: list[Ignored] = []

    def scan(self, folder: Path) -> FolderScan:
        try:
            with os.scandir(folder) as listing:
                entries = list(listing)
        except OSError as error:
            raise BindInputError(f"cannot list the folder {folder}: {error.strerror}") from error
        for entry in sorted(entries, key=lambda item: (natural_key(item.name), item.name)):
            found = self._examine(entry)
            if isinstance(found, str):
                LOG.debug("leaving %s: %s", quoted(entry.name), found)
                self._ignored.append(Ignored("folder", entry.name, found))
            else:
                self._files.append(ScannedFile(Path(entry.path), found))
        LOG.info(
            "folder %s: %d file(s) belong to shots, %d left over",
            folder,
            len(self._files),
            len(self._ignored),
        )
        return FolderScan(tuple(self._files), tuple(self._ignored))

    def _examine(self, entry: os.DirEntry[str]) -> str | tuple[Claim, ...]:
        """The claims of a file, or the reason it is left over."""
        if _is_folder(entry):
            return "a folder; bind does not look inside folders"
        if not _is_file_or_link(entry):
            return "not a regular file (a pipe, a socket or a device)"
        name = Path(entry.name)
        suffix = name.suffix.lower()
        if suffix in ("", "."):
            return "no extension"
        if suffix not in (*VIDEO_EXTENSIONS, *PICTURE_EXTENSIONS):
            return f"unknown extension {quoted(suffix)}"
        claims = self._names.claims(name.stem)
        if not claims:
            return self._names.why_not(name.stem)
        fitting = tuple(claim for claim in claims if suffix in extensions_for(claim.origin))
        return fitting or _misfit(suffix, claims[0])


def _is_folder(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _is_file_or_link(entry: os.DirEntry[str]) -> bool:
    """A regular file or a link, even one to nothing, which the judge reports as not there."""
    try:
        return entry.is_file() or entry.is_symlink()
    except OSError:
        # A link loop cannot be followed, which makes it a link to nothing like a dangling one.
        return True


def _misfit(suffix: str, claim: Claim) -> str:
    kind = "a picture" if suffix in PICTURE_EXTENSIONS else "a video"
    subject = "clip" if claim.clip else "shot"
    return f"{kind} cannot serve the {claim.origin} {subject} {quoted(claim.key)}"


def scan_folder(folder: Path, names: NameBook) -> FolderScan:
    """Sorts the files of `folder` into those that belong to shots and those that do not."""
    if not isinstance(folder, Path):
        raise ValueError(f"folder must be a Path, got {quoted(folder)}")
    if not isinstance(names, NameBook):
        raise ValueError(f"names must be a NameBook, got {quoted(names)}")
    return FolderScanner(names).scan(folder)
