"""What the file system says about the files a package names, asked once before a run."""

from __future__ import annotations

import hashlib
import logging
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from dramakit.media_probe import DurationProbe, ProbeUnavailable, UnreadableMedia, ffprobe_duration
from dramakit.package import Package
from dramakit.package_files import named_files
from dramakit.package_staged import is_written
from dramakit.text import MAX_MESSAGE, shown
from dramakit.validate import require_positive, require_text

LOG = logging.getLogger(__name__)

_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SongUnusable:
    """The song file cannot be used; `problem` follows the name of the file."""

    problem: str

    def __post_init__(self) -> None:
        require_text(self.problem, "the problem of the song file")


@dataclass(frozen=True)
class SongMeasured:
    """The song file is there and ffprobe measured its length."""

    length_s: float

    def __post_init__(self) -> None:
        require_positive(self.length_s, "the measured length of the song file")


@dataclass(frozen=True)
class SongUnmeasured:
    """The song file is there, but ffprobe could not be made to measure it."""

    reason: str

    def __post_init__(self) -> None:
        require_text(self.reason, "the reason the song file was not measured")


SongFacts = SongUnusable | SongMeasured | SongUnmeasured


@dataclass(frozen=True)
class FileFacts:
    """The clip files that cannot be used, by the name the package gives them, and why not; the
    hash of each file the provenance lists a hash for, and why a listed file has none; the files
    of the assets and of the audio cues that cannot be used; what the look found of the song file.
    """

    problems: Mapping[str, str]
    hashes: Mapping[str, str] = field(default_factory=dict)
    unhashed: Mapping[str, str] = field(default_factory=dict)
    supplied: Mapping[str, str] = field(default_factory=dict)
    cues: Mapping[str, str] = field(default_factory=dict)
    song: SongFacts | None = None

    def __post_init__(self) -> None:
        for file, problem in self.problems.items():
            require_text(file, "the name of a file with a problem")
            require_text(problem, f"the problem of the file {file!r}")
        for file, digest in self.hashes.items():
            require_text(file, "the name of a hashed file")
            if _SHA256.fullmatch(digest) is None:
                raise ValueError(f"the hash of the file {file!r} is 64 lower case hex digits")
        for file, problem in self.unhashed.items():
            require_text(file, "the name of a file with no hash")
            require_text(problem, f"the reason the file {file!r} has no hash")
        for file, problem in self.supplied.items():
            require_text(file, "the name of an asset file with a problem")
            require_text(problem, f"the problem of the asset file {file!r}")
        for file, problem in self.cues.items():
            require_text(file, "the name of a cue file with a problem")
            require_text(problem, f"the problem of the cue file {file!r}")
        twice = sorted(self.hashes.keys() & self.unhashed.keys())
        if twice:
            raise ValueError(f"the file {twice[0]!r} is given both a hash and a reason for none")
        # Copies nobody can change, so the facts stay what the file system said.
        object.__setattr__(self, "problems", MappingProxyType(dict(self.problems)))
        object.__setattr__(self, "hashes", MappingProxyType(dict(self.hashes)))
        object.__setattr__(self, "unhashed", MappingProxyType(dict(self.unhashed)))
        object.__setattr__(self, "supplied", MappingProxyType(dict(self.supplied)))
        object.__setattr__(self, "cues", MappingProxyType(dict(self.cues)))


class Unhashable(Exception):
    """Why a file has no hash, in words that follow its name."""


def gather_file_facts(
    package: Package, folder: Path, probe: DurationProbe = ffprobe_duration
) -> FileFacts:
    """Looks at the file of each clip, asset and audio cue, measures the song with `probe` and
    hashes each file the provenance lists a hash for; a relative name is read from `folder`, the
    package's own.
    """
    problems: dict[str, str] = {}
    for clip in package.footage:
        problem = _problem_of(folder / clip.file)
        if problem is not None:
            problems[clip.file] = problem
    LOG.info(
        "%s: %d of %d clip files have a problem",
        package.package_id,
        len(problems),
        len(package.footage),
    )
    supplied = _asset_problems(package, folder)
    cues = _cue_problems(package, folder)
    song = _song_facts(package, folder, probe)
    hashes, unhashed = _hash_listed(package, folder)
    return FileFacts(problems, hashes, unhashed, supplied, cues, song)


def _asset_problems(package: Package, folder: Path) -> dict[str, str]:
    """The files of the assets that cannot be used, by the name the package gives them."""
    # A package read up to an earlier stage has not got its assets yet, so it names no file.
    if not is_written(package, "assets"):
        return {}
    named = [asset.file for asset in package.assets if asset.file is not None]
    found = _unusable(named, folder)
    LOG.info("%s: %d of %d asset files have a problem", package.package_id, len(found), len(named))
    return found


def _cue_problems(package: Package, folder: Path) -> dict[str, str]:
    """The files of the audio cues that cannot be used, by the name the package gives them."""
    if not is_written(package, "audio_cues"):
        return {}
    named = [cue.file for cue in package.audio_cues if cue.file is not None]
    found = _unusable(named, folder)
    LOG.info("%s: %d of %d cue files have a problem", package.package_id, len(found), len(named))
    return found


def _unusable(names: list[str], folder: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for file in names:
        problem = _problem_of(folder / file)
        if problem is not None:
            found[file] = problem
    return found


def _song_facts(package: Package, folder: Path, probe: DurationProbe) -> SongFacts | None:
    """The song file looked at and measured; None when the brief records no song."""
    song = package.brief.song
    if song is None:
        return None
    path = folder / song.file
    problem = _problem_of(path)
    if problem is not None:
        LOG.warning("%s: the song file %s", package.package_id, problem)
        return SongUnusable(problem)
    try:
        length = probe(path)
    except UnreadableMedia as error:
        LOG.warning("%s: the song file %s", package.package_id, error)
        return SongUnusable(str(error))
    except ProbeUnavailable as error:
        LOG.warning("%s: the song file is not measured: %s", package.package_id, error)
        return SongUnmeasured(str(error))
    LOG.info("%s: ffprobe measures %s s for the song file", package.package_id, length)
    return SongMeasured(length)


def _hash_listed(package: Package, folder: Path) -> tuple[dict[str, str], dict[str, str]]:
    """The hashes of the files the provenance lists, and the files among them that have none."""
    # A package read up to an earlier stage has no provenance yet, so it lists nothing to hash.
    if not is_written(package.tail, "provenance"):
        return {}, {}
    listed = package.tail.provenance.input_hashes
    hashes: dict[str, str] = {}
    unhashed: dict[str, str] = {}
    for named in named_files(package):
        name = named.name
        if name not in listed or name in hashes or name in unhashed:
            continue
        try:
            hashes[name] = digest_of(folder / name)
        except Unhashable as error:
            unhashed[name] = str(error)
    LOG.info(
        "%s: %d of %d listed input files are hashed",
        package.package_id,
        len(hashes),
        len(hashes) + len(unhashed),
    )
    return hashes, unhashed


def digest_of(path: Path) -> str:
    """The sha256 of a regular file, read in chunks; any other path is `Unhashable`."""
    problem = _problem_of(path)
    if problem is not None:
        raise Unhashable(problem)
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except (OSError, ValueError) as error:
        LOG.warning("cannot read the file %s to hash it: %s", path, error)
        why = getattr(error, "strerror", None) or error
        raise Unhashable(f"cannot be read at {shown(str(path), MAX_MESSAGE)}: {why}") from error


def _problem_of(path: Path) -> str | None:
    """Why the path is not a usable file, in words that follow a file name; None when it is."""
    where = shown(str(path), MAX_MESSAGE)
    try:
        mode = path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return f"was not found at {where}"
    except OSError as error:
        LOG.warning("cannot look at the file %s: %s", path, error)
        return f"cannot be read at {where}: {error.strerror or error}"
    except ValueError as error:
        # A name with a NUL byte cannot be a path on any system.
        LOG.warning("the file name %r is not a path: %s", str(path), error)
        return f"cannot be read at {where}: {error}"
    return None if stat.S_ISREG(mode) else f"is not a regular file at {where}"
