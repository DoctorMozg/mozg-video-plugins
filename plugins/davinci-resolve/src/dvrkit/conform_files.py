"""Which file a shot or a stem uses, and whether it is the file the manifest described."""

from __future__ import annotations

import hashlib
import logging
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from dvrkit.conform_inputs import BakedDips, PreparedReport
from dvrkit.conform_run import StaleMode, refusal
from dvrkit.conform_values import GAP_REASONS, MediaFile
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError
from dvrkit.report import quoted

LOG = logging.getLogger(__name__)

SHORT_HASH = 12
AAC_FAIL = "AAC renders as silence in Resolve, ledger media-pool-aac-input-silent: run dvr-prepare"


class Prober(Protocol):
    """Reads the facts of a media file; `dvrkit.probe.MediaProber` is the real one."""

    def probe(self, path: Path) -> MediaFacts: ...


Hasher = Callable[[Path], str]


def sha256_of_file(path: Path) -> str:
    """The SHA-256 of a file, read in blocks so that a big clip never sits in memory."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def status_reason(status: str, stale: StaleMode) -> str | None:
    """The gap reason of a status that cannot be used; None for ok, and for stale when used."""
    if status == "ok" or (status == "stale" and stale == "use"):
        return None
    return f"status_{status}"


@dataclass(frozen=True)
class Source:
    """What the manifest says about the file a shot or a stem wants."""

    kind: Literal["shot", "stem", "bed"]
    item_id: str
    file: str | None
    sha256: str | None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.item_id}"


@dataclass(frozen=True)
class Unusable:
    """Why a shot or a stem cannot use a file; the reason is one of the gap reasons."""

    reason: str
    detail: str

    def __post_init__(self) -> None:
        if self.reason not in GAP_REASONS:
            raise ValueError(f"reason must be one of the gap reasons, got {quoted(self.reason)}")


@dataclass(frozen=True)
class Candidate:
    """A file that exists, is the one that was promised and has been probed."""

    path: Path
    sha256: str
    facts: MediaFacts

    def media_file(self, key: str) -> MediaFile:
        """The record of this file for the plan; `shot:` keys are videos and `stem:` keys sounds."""
        audio = self.facts.audio
        has_audio = audio is not None
        codec = None if audio is None else audio.codec
        sound_rate = None if audio is None else audio.sample_rate
        channels = None if audio is None else audio.channels
        if key.startswith("stem:"):
            return MediaFile(
                key=key,
                path=str(self.path),
                sha256=self.sha256,
                bytes=self.facts.size_bytes,
                kind="audio",
                has_audio=has_audio,
                audio_codec=codec,
                audio_rate=sound_rate,
                audio_channels=channels,
            )
        video = self.facts.video
        if video is None:
            raise ValueError(f"{key!r} has no picture to record, its kind is {self.facts.kind}")
        rate = video.r_frame_rate or video.avg_frame_rate
        return MediaFile(
            key=key,
            path=str(self.path),
            sha256=self.sha256,
            bytes=self.facts.size_bytes,
            kind="video",
            frames=video.frames,
            fps=None if rate is None else rate.text,
            width=video.width,
            height=video.height,
            has_audio=has_audio,
            audio_codec=codec,
            audio_rate=sound_rate,
            audio_channels=channels,
        )


def _hash_phrase(digest: str | None) -> str:
    return "no sha256" if digest is None else f"sha256 {digest[:SHORT_HASH]}"


def _problem_with(path: Path) -> str | None:
    """Why a path is not a file to read; hashing a pipe or a device could block for good."""
    shown = quoted(path.name)
    try:
        info = path.stat()
    except FileNotFoundError:
        return f"{shown} does not exist"
    except OSError as error:
        return f"{shown} cannot be read ({error.strerror or error})"
    if stat.S_ISDIR(info.st_mode):
        return f"{shown} is a folder, not a media file"
    if not stat.S_ISREG(info.st_mode):
        return f"{shown} is not a regular file"
    return None


class FileInspector:
    """Settles which file a shot or a stem uses; a file is hashed and probed once per run."""

    def __init__(
        self,
        prober: Prober,
        hasher: Hasher,
        locate: Callable[[str], Path],
        report: PreparedReport | None,
    ) -> None:
        self._prober = prober
        self._hasher = hasher
        self._locate = locate
        self._report = report
        self._hashes: dict[Path, str | Unusable] = {}
        self._facts: dict[Path, MediaFacts | Unusable] = {}

    def inspect(self, source: Source) -> Candidate | Unusable:
        if source.file is None:
            return Unusable("no_file", "the manifest gives it no file")
        chosen = self._choose(source, source.file)
        if isinstance(chosen, Unusable):
            LOG.debug("%s is unusable: %s", source.key, chosen.reason)
            return chosen
        found = self._open(*chosen)
        if isinstance(found, Unusable):
            LOG.debug("%s is unusable: %s", source.key, found.reason)
        else:
            LOG.debug("%s uses %s", source.key, found.path)
        return found

    def picture(self, file: str, sha256: str) -> Candidate | Unusable:
        """A picture the manifest names outside any shot or stem, such as a logo: hashed, compared
        with the promised hash and probed."""
        return self._open(self._path_of(file), sha256)

    def verified(self, file: str, sha256: str) -> Path | Unusable:
        """A file that is no media, such as a title template: its path once its hash is the one
        promised."""
        path = self._path_of(file)
        actual = self._checked_hash(path, sha256)
        return actual if isinstance(actual, Unusable) else path

    def _path_of(self, file: str) -> Path:
        return Path(os.path.abspath(self._locate(file)))

    def stand_in(self, shot_id: str) -> Candidate | Unusable | None:
        """The clip dvr-prepare made in place of a shot, a held frame or a title card; None when
        there is no report or it made none. It is made from another file, so no source hash fits."""
        if self._report is None:
            return None
        item = self._report.item("shot", shot_id)
        if item is None or not item.stands_in:
            return None
        target = item.target
        if target is None:
            return Unusable("prepare_failed", f"dvr-prepare {item.status} it: {item.reason}")
        return self._open(*target)

    def bed(self, stem: Source) -> tuple[Candidate | Unusable, BakedDips | None] | None:
        """The bed dvr-prepare baked of a stem, with the dips it was baked with; None when there is
        no report or it made none. It is made from the stem's file, so the stem's hash fits."""
        if self._report is None:
            return None
        item = self._report.item("bed", stem.item_id)
        if item is None:
            return None
        return self.inspect(Source("bed", stem.item_id, stem.file, stem.sha256)), item.dips

    def _choose(self, source: Source, file: str) -> tuple[Path, str | None] | Unusable:
        """The file to open and the hash it has to have, from the report or else the manifest."""
        if self._report is None:
            return Path(os.path.abspath(self._locate(file))), source.sha256
        item = self._report.item(source.kind, source.item_id)
        if item is None:
            noun = f"{source.kind} {quoted(source.item_id)}"
            return Unusable("not_in_report", f"the prepare report has no {noun}")
        target = item.target
        if target is None:
            return Unusable("prepare_failed", f"dvr-prepare {item.status} it: {item.reason}")
        if source.sha256 is not None and item.source_sha256 != source.sha256:
            return Unusable(
                "source_changed",
                f"dvr-prepare read a file with {_hash_phrase(item.source_sha256)} and the "
                f"manifest names {_hash_phrase(source.sha256)}",
            )
        return target

    def _checked_hash(self, path: Path, expected: str | None) -> str | Unusable:
        actual = self._hashes.get(path)
        if actual is None:
            actual = self._hashes[path] = self._hash(path)
        if isinstance(actual, Unusable):
            return actual
        if expected is not None and actual != expected:
            return Unusable(
                "hash_changed",
                f"{quoted(path.name)} has {_hash_phrase(actual)}, not the "
                f"{_hash_phrase(expected)} that was promised",
            )
        return actual

    def _open(self, path: Path, expected: str | None) -> Candidate | Unusable:
        actual = self._checked_hash(path, expected)
        if isinstance(actual, Unusable):
            return actual
        facts = self._facts.get(path)
        if facts is None:
            facts = self._facts[path] = self._probe(path)
        if isinstance(facts, Unusable):
            return facts
        return Candidate(path, actual, facts)

    def _hash(self, path: Path) -> str | Unusable:
        problem = _problem_with(path)
        if problem is not None:
            return Unusable("file_unreadable", problem)
        try:
            return self._hasher(path)
        except OSError as error:
            reason = error.strerror or error
            return Unusable("file_unreadable", f"{quoted(path.name)} cannot be read ({reason})")

    def _probe(self, path: Path) -> MediaFacts | Unusable:
        try:
            return self._prober.probe(path)
        except FfprobeUnavailableError as error:
            raise refusal(str(error)) from error
        except ProbeError as error:
            return Unusable("file_unreadable", str(error))
