"""The files that go up: the end or a frame of a fetched video, cuts of a sound, and clean local
media."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from falkit.config import (
    CUT_TIMEOUT_SECONDS,
    DURATION_TOLERANCE_RATIO,
    DURATION_TOLERANCE_SECONDS,
    MAX_DOWNLOAD_BYTES,
    SHA_SHOWN,
    UPLOAD_MAX_BYTES,
)
from falkit.errors import FalError
from falkit.fetch_probe import Inspection, inspect_file
from falkit.fetch_process import ProcessRunner
from falkit.ledger_file import ensure_folder
from falkit.media_exif import PictureError, picture_format, strip_metadata
from falkit.media_files import CONTENT_TYPES, file_problem, read_picture, sha256_of
from falkit.media_forms import seconds_text
from falkit.media_frame import FrameAsked, FrameChooser, FramePicker, frame_args
from falkit.media_kinds import PICTURE, SOUND, VIDEO, MediaKind, decoding_problem, kind_of
from falkit.media_links import FetchedSource
from falkit.media_places import places_in
from falkit.media_slice import SLICE_SLACK_SECONDS, slice_problem
from falkit.text import clipped, quoted
from falkit.upload_records import (
    FileOrigin,
    FrameOrigin,
    Origin,
    PartOrigin,
    PreparedRecord,
    SliceOrigin,
    TailOrigin,
)
from falkit.validate import require_non_negative, require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

FFMPEG: Final = "ffmpeg"
FFMPEG_HEAD: Final = ("-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file")
# The tail an earlier pipeline cuts for its references: no sound, 1280 px on the long side at most.
_TAIL_FILTER: Final = (
    "scale='if(gt(iw,ih),min(iw,1280),-2)':'if(gt(iw,ih),-2,min(ih,1280))',format=yuv420p"
)
# The same bytes on every run, and none of the tags or chapters of the source in them.
PLAIN_FLAGS: Final = ("-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact")
# Containers that are copied stream by stream without their tags; any other file goes up as it is.
_COPIED_SUFFIXES: Final = frozenset(
    suffix for suffix, kind in CONTENT_TYPES.items() if kind.startswith(("video/", "audio/"))
)
_PICTURE_SUFFIXES: Final = {"jpeg": ".jpg", "png": ".png"}
# A container lasts a frame more or less than it says, so a tail may ask for a hair too much.
_LENGTH_SLACK_SECONDS: Final = 0.05


class CutError(FalError):
    """A tail that cannot be cut or a file that cannot be made ready; the message says which."""


@dataclass(frozen=True)
class PreparedMedia:
    """A file made ready for its upload: the row kept about it, and what the person should know."""

    record: PreparedRecord
    notes: tuple[str, ...] = ()

    @property
    def path(self) -> Path:
        return Path(self.record.path)


def _named(path: Path) -> str:
    return clipped(str(path))


def _cannot_write(path: Path, error: OSError) -> CutError:
    LOG.warning("cannot write %s: %s", path.name, error)
    return CutError(f"{_named(path)} cannot be written: {error.strerror or error}")


def _tail_args(source: Path, seconds: float, out: Path) -> list[str]:
    return [
        *FFMPEG_HEAD,
        *("-sseof", f"-{seconds_text(seconds)}", "-i", str(source)),
        *("-an", "-vf", _TAIL_FILTER, "-c:v", "libx264", "-preset", "veryfast"),
        *PLAIN_FLAGS,
        *("-flags:v", "+bitexact", "-threads", "1", "-movflags", "+faststart", "-f", "mp4"),
        str(out),
    ]


def _copy_args(source: Path, out: Path) -> list[str]:
    # Only video and sound are mapped, and `V` leaves out cover art: data streams can hold a place.
    maps = ("-map", "0:V?", "-map", "0:a?")
    return [*FFMPEG_HEAD, "-i", str(source), *maps, *PLAIN_FLAGS, "-c", "copy", str(out)]


def _sound_args(source: Path, start: float, length: float, out: Path) -> list[str]:
    # The seek sits before the input so the cut is exact for sound; PCM keeps the source rate.
    seek = ("-ss", seconds_text(start), "-t", seconds_text(length), "-i", str(source))
    sound = ("-vn", "-map", "0:a:0")
    pcm = ("-c:a", "pcm_s16le", "-f", "wav")
    return [*FFMPEG_HEAD, *seek, *sound, *PLAIN_FLAGS, *pcm, str(out)]


def _sound_name(origin: SliceOrigin | PartOrigin) -> str:
    kind = "slice" if isinstance(origin, SliceOrigin) else "part"
    window = f"{seconds_text(origin.start)}-{seconds_text(origin.end)}"
    return f"{kind}-{origin.source_sha256[:SHA_SHOWN]}-{window}.wav"


class MediaCutter:
    """Makes the files that go up, in a folder of their own; ffmpeg runs through the runner."""

    def __init__(
        self,
        runner: ProcessRunner,
        folder: Path,
        max_bytes: int = UPLOAD_MAX_BYTES,
        frames: FrameChooser | None = None,
    ) -> None:
        if not isinstance(folder, Path):
            raise ValueError(f"folder must be a Path, got {quoted(folder)}")
        self._runner = runner
        self._folder = folder
        self._max_bytes = require_whole(max_bytes, "max_bytes", 1)
        self._frames = frames or FramePicker(runner)

    def cut_tail(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia:
        """The last `seconds` of the fetched video of a request, as a small MP4 without sound."""
        if not isinstance(source, FetchedSource):
            raise ValueError(f"source must be a FetchedSource, got {quoted(source)}")
        require_text(request, "request")
        wanted = require_positive(seconds, "seconds")
        text = seconds_text(wanted)
        named = f"the last {text} s of request {request}"
        path = Path(os.path.abspath(source.path))
        self._require_fetched_bytes(path, source.sha256, named)
        length = self._length_of(path, named)
        if wanted > length + _LENGTH_SLACK_SECONDS:
            raise CutError(f"{named} cannot be cut: {_named(path)} lasts {length:.2f} s")
        final = self._folder / f"tail-{source.sha256[:SHA_SHOWN]}-{text}s.mp4"
        with self._scratch(".mp4") as part:
            self._ffmpeg(_tail_args(path, wanted, part), named)
            made = self._verified(part, VIDEO, named)
            self._require_length(made, wanted, named)
            self._publish(part, final)
        return self._prepared(final, TailOrigin(request, wanted, source.sha256))

    def cut_frame(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia:
        """The frame shown at `seconds` of the fetched video of a request, as a PNG with no tags."""
        if not isinstance(source, FetchedSource):
            raise ValueError(f"source must be a FetchedSource, got {quoted(source)}")
        asked = FrameAsked(request, seconds)
        path = Path(os.path.abspath(source.path))
        self._require_fetched_bytes(path, source.sha256, asked.named)
        self._length_of(path, asked.named)
        picked = self._frames.pick(path, asked)
        text = seconds_text(asked.seconds)
        final = self._folder / f"frame-{source.sha256[:SHA_SHOWN]}-{text}s.png"
        with self._scratch(".png") as part:
            self._ffmpeg(frame_args(path, picked.index, part), asked.named)
            self._verified(part, PICTURE, asked.named)
            self._publish(part, final)
        return self._prepared(final, FrameOrigin(request, asked.seconds, source.sha256))

    def cut_slice(self, path: Path, start: float, end: float) -> PreparedMedia:
        """The sound from second `start` to second `end` of a local file, as a WAV with no tags."""
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {quoted(path)}")
        first = require_non_negative(start, "start")
        last = require_positive(end, "end")
        if last <= first:
            raise ValueError(f"end must be after start, got {first:g} to {last:g}")
        path = Path(os.path.abspath(path))
        named = f"the slice {seconds_text(first)} to {seconds_text(last)} s of {_named(path)}"
        digest, _ = self._read(path, MAX_DOWNLOAD_BYTES)
        problem = slice_problem(_named(path), inspect_file(path, self._runner), last)
        if problem is not None:
            LOG.warning("%s cannot be cut: %s", named, problem)
            raise CutError(problem)
        origin = SliceOrigin(str(path), first, last, digest)
        return self._cut_sound(path, named, origin)

    def cut_part(
        self, source: FetchedSource, request: str, start: float, end: float
    ) -> PreparedMedia:
        """The sound from `start` to `end` of the fetched output of a request, as a tag-free WAV."""
        if not isinstance(source, FetchedSource):
            raise ValueError(f"source must be a FetchedSource, got {quoted(source)}")
        require_text(request, "request")
        first = require_non_negative(start, "start")
        last = require_positive(end, "end")
        if last <= first:
            raise ValueError(f"end must be after start, got {first:g} to {last:g}")
        path = Path(os.path.abspath(source.path))
        named = f"the part {seconds_text(first)} to {seconds_text(last)} s of request {request}"
        self._require_fetched_bytes(path, source.sha256, named)
        found = inspect_file(path, self._runner)
        problem = slice_problem(f"the output of request {request}", found, last, "part")
        if problem is not None:
            LOG.warning("%s cannot be cut: %s", named, problem)
            raise CutError(problem)
        origin = PartOrigin(request, first, last, source.sha256)
        return self._cut_sound(path, named, origin)

    def _cut_sound(self, path: Path, named: str, origin: SliceOrigin | PartOrigin) -> PreparedMedia:
        """Cuts the sound of `path` to the window of `origin` and reads the made file back."""
        length = round(origin.end - origin.start, 3)
        final = self._folder / _sound_name(origin)
        with self._scratch(".wav") as part:
            self._ffmpeg(_sound_args(path, origin.start, length, part), named)
            made = self._verified(part, SOUND, named)
            self._require_slice_length(made, length, named)
            self._publish(part, final)
        return self._prepared(final, origin)

    def clean_copy(self, path: Path) -> PreparedMedia:
        """The file as it should go up: a copy without its metadata where that can be done."""
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {quoted(path)}")
        path = Path(os.path.abspath(path))
        digest, size = self._read(path, self._max_bytes)
        found = inspect_file(path, self._runner)
        undecodable = decoding_problem(found)
        if undecodable is not None:
            raise CutError(f"{_named(path)} is no picture, video or sound: {undecodable}")
        origin = FileOrigin(str(path), digest)
        picture = self._picture(path)
        if picture is not None:
            return self._cleaned_picture(path, picture, origin)
        kind = kind_of(found)
        if kind is not None and path.suffix.lower() in _COPIED_SUFFIXES:
            return self._cleaned_container(path, kind, origin)
        return self._left_alone(path, found, size, origin)

    def _read(self, path: Path, limit: int) -> tuple[str, int]:
        """The hash and the size of a source file, which must be a regular file of a size to use."""
        try:
            problem = file_problem(path.stat(), limit)
            if problem is not None:
                raise CutError(f"{_named(path)} {problem}")
            return sha256_of(path)
        except (FileNotFoundError, NotADirectoryError) as error:
            raise CutError(f"{_named(path)} does not exist") from error
        except OSError as error:
            raise CutError(f"{_named(path)} cannot be read: {error.strerror or error}") from error

    def _picture(self, path: Path) -> bytes | None:
        try:
            return read_picture(path, self._max_bytes)
        except OSError as error:
            raise CutError(f"{_named(path)} cannot be read: {error.strerror or error}") from error

    def _require_fetched_bytes(self, path: Path, recorded: str, named: str) -> None:
        digest, _ = self._read(path, MAX_DOWNLOAD_BYTES)
        if digest != recorded:
            raise CutError(
                f"{named} cannot be cut: {_named(path)} is not the file that was fetched "
                f"(its sha256 is {digest[:SHA_SHOWN]}, the ledger has {recorded[:SHA_SHOWN]})"
            )

    def _length_of(self, path: Path, named: str) -> float:
        found = inspect_file(path, self._runner)
        if kind_of(found) != VIDEO:
            raise CutError(f"{named} cannot be cut: {_named(path)} is no video that has a length")
        # A video has a length by the rules of kind_of; a zero would only make every tail too long.
        return found.probe.duration_s or 0.0

    def _cleaned_picture(self, path: Path, picture: bytes, origin: FileOrigin) -> PreparedMedia:
        named = _named(path)
        form = picture_format(picture)
        try:
            clean = strip_metadata(picture)
        except PictureError as error:
            raise CutError(f"{named} cannot be cleaned of its metadata: {error}") from error
        # The two readers look at the same bytes; if they ever disagree, nothing unclean goes up.
        if form is None or clean is None:
            raise CutError(f"{named} is not a JPEG or a PNG that can be cleaned")
        suffix = _PICTURE_SUFFIXES[form]
        final = self._folder / f"file-{origin.source_sha256[:SHA_SHOWN]}{suffix}"
        with self._scratch(suffix) as part:
            try:
                part.write_bytes(clean)
            except OSError as error:
                raise _cannot_write(part, error) from error
            self._verified(part, PICTURE, named)
            self._publish(part, final)
        return self._prepared(final, origin)

    def _cleaned_container(self, path: Path, kind: MediaKind, origin: FileOrigin) -> PreparedMedia:
        named = _named(path)
        suffix = path.suffix.lower()
        final = self._folder / f"file-{origin.source_sha256[:SHA_SHOWN]}{suffix}"
        with self._scratch(suffix) as part:
            self._ffmpeg(_copy_args(path, part), named)
            self._verified(part, kind, named)
            self._publish(part, final)
        return self._prepared(final, origin)

    def _left_alone(
        self, path: Path, found: Inspection, size: int, origin: FileOrigin
    ) -> PreparedMedia:
        """A file of a kind that is not cleaned here goes up as it is, unless it names a place."""
        places = places_in(path, found, self._max_bytes)
        if places:
            raise CutError(
                f"{_named(path)} carries a location ({places}), and this kind of file is not "
                "cleaned here: remove the location from it first"
            )
        note = (
            f"{quoted(path.name)} is sent as it is: only JPEG, PNG and the usual video and sound "
            "files are cleaned, and ffprobe shows no location tag in this one"
        )
        LOG.info("%s is not cleaned: its kind has no cleaner here", path.name)
        return PreparedMedia(PreparedRecord(origin.source_sha256, size, str(path), origin), (note,))

    @contextmanager
    def _scratch(self, suffix: str) -> Iterator[Path]:
        """A private file in the media folder for a made file to be written to first."""
        ensure_folder(self._folder, "media")
        try:
            descriptor, name = tempfile.mkstemp(prefix=".cut-", suffix=suffix, dir=self._folder)
        except OSError as error:
            raise _cannot_write(self._folder, error) from error
        os.close(descriptor)
        scratch = Path(name)
        try:
            yield scratch
        finally:
            try:
                scratch.unlink()
            except FileNotFoundError:
                pass  # it was moved to its final name, which is the usual end
            except OSError as error:
                LOG.warning("%s could not be removed: %s", scratch.name, error)

    def _ffmpeg(self, args: list[str], named: str) -> None:
        done = self._runner.run([FFMPEG, *args], CUT_TIMEOUT_SECONDS)
        if done.returncode != 0:
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            LOG.warning("ffmpeg failed for %s: %s", named, reason)
            raise CutError(f"{named} cannot be made: ffmpeg failed: {reason}")

    def _verified(self, path: Path, wanted: MediaKind, named: str) -> Inspection:
        """Reads a made file back: it must decode, be what was meant, and name no place."""
        try:
            problem = file_problem(path.stat(), self._max_bytes)
        except OSError as error:
            reason = error.strerror or error
            raise CutError(f"{named}: the made file cannot be read: {reason}") from error
        if problem is not None:
            raise CutError(f"{named}: the made file {problem}")
        found = inspect_file(path, self._runner)
        undecodable = decoding_problem(found)
        if undecodable is not None:
            raise CutError(f"{named}: the made file cannot be decoded: {undecodable}")
        if kind_of(found) != wanted:
            raise CutError(f"{named}: the made file is a {kind_of(found)}, not a {wanted}")
        places = places_in(path, found, self._max_bytes)
        if places:
            raise CutError(f"{named}: the made file still carries a location ({places})")
        return found

    @staticmethod
    def _require_length(made: Inspection, wanted: float, named: str) -> None:
        measured = made.probe.duration_s or 0.0
        allowed = max(DURATION_TOLERANCE_SECONDS, DURATION_TOLERANCE_RATIO * wanted)
        if abs(measured - wanted) > allowed:
            raise CutError(
                f"{named} came out {measured:.2f} s long, more than {allowed:.2f} s from the "
                "length asked for"
            )

    @staticmethod
    def _require_slice_length(made: Inspection, wanted: float, named: str) -> None:
        # Sound is cut to the sample, so the loose tolerance of a video tail would hide a bad cut.
        measured = made.probe.duration_s or 0.0
        if abs(measured - wanted) > SLICE_SLACK_SECONDS:
            raise CutError(
                f"{named} came out {measured:.2f} s long, more than {SLICE_SLACK_SECONDS:g} s "
                "from the length asked for"
            )

    @staticmethod
    def _publish(part: Path, final: Path) -> None:
        try:
            os.replace(part, final)
        except OSError as error:
            raise _cannot_write(final, error) from error

    @staticmethod
    def _prepared(final: Path, origin: Origin) -> PreparedMedia:
        try:
            digest, size = sha256_of(final)
        except OSError as error:
            raise CutError(f"{_named(final)} cannot be read: {error.strerror or error}") from error
        LOG.info("prepared %s (%d bytes, sha256 %s)", final.name, size, digest[:SHA_SHOWN])
        return PreparedMedia(PreparedRecord(digest, size, str(final), origin))
