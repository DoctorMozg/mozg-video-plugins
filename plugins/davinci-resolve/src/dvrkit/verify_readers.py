"""Measures one file with ffprobe, ffmpeg and the box walker; each measurement is made once."""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar, cast

from dvrkit.commands import BytesRunner, CommandError, run_captured, run_with_closed_stdin
from dvrkit.deliver import VERTICAL_1080X1920_30, DeliveryError, Loudness, Timeouts
from dvrkit.deliver_run import Deliverer
from dvrkit.errors import ResolveError
from dvrkit.mp4_boxes import Mp4BoxWalker, Mp4Layout, Mp4ReadError
from dvrkit.probe import (
    FfprobeRunner,
    FfprobeUnavailableError,
    MediaFacts,
    MediaProber,
    ProbeError,
    run_ffprobe,
)
from dvrkit.report import clipped
from dvrkit.validate import require_positive
from dvrkit.verify_model import DecodeResult, MeasureError, OpenGop, ToolMissingError

LOG = logging.getLogger(__name__)

_T = TypeVar("_T")

# x264 writes its settings into the first frames; this much of the media data is searched for them.
SETTINGS_WINDOW = 256 * 1024
SETTINGS_LENGTH = 4000
COMPLAINTS_KEPT = 3
COMPLAINT_LIMIT = 160
NAME_LIMIT = 120
PROGRAMS = ("ffprobe", "ffmpeg")
_OPEN_GOP = re.compile(rb"\bopen_gop=([0-9]+)")
_X264_SIGNATURE = b"x264 - core"


class FileUnavailableError(ResolveError):
    """The file to verify is not there or is not a regular file; nothing can be measured."""


@dataclass(frozen=True)
class Limits:
    """Seconds each program may take on one file; a long master needs more than a clip."""

    probe: float = 60.0
    keyframes: float = 120.0
    decode: float = 600.0
    loudness: float = 300.0

    def __post_init__(self) -> None:
        for name in ("probe", "keyframes", "decode", "loudness"):
            require_positive(getattr(self, name), f"{name} time limit")


@dataclass(frozen=True)
class Tools:
    """The readers and programs a measurement uses; tests put fakes in their place."""

    limits: Limits = field(default_factory=Limits)
    run: BytesRunner = run_with_closed_stdin
    ffprobe: FfprobeRunner = run_ffprobe
    which: Callable[[str], str | None] = shutil.which
    walker: Mp4BoxWalker = field(default_factory=Mp4BoxWalker)


def gop_from_settings(head: bytes) -> OpenGop:
    """Open or closed GOP as the x264 settings text says; undecided when there is none."""
    at = head.find(_X264_SIGNATURE)
    if at < 0:
        return OpenGop(None, "the stream carries no x264 settings text to read it from")
    found = _OPEN_GOP.search(head[at : at + SETTINGS_LENGTH])
    if found is None:
        return OpenGop(None, "the x264 settings text in the stream does not mention open_gop")
    value = found.group(1).decode("ascii")
    LOG.debug("the stream says open_gop=%s", value)
    return OpenGop(value != "0", f"x264 wrote open_gop={value}")


class FileMeasures:
    """Everything the gate and the claims ask about one file; a failure is remembered as well."""

    def __init__(self, path: str | os.PathLike[str], tools: Tools | None = None) -> None:
        self._path = _require_file(path)
        self._tools = tools or Tools()
        _require_programs(self._tools.which)
        self._shown = clipped(repr(self._path.name), NAME_LIMIT)
        self._prober = MediaProber(self._tools.ffprobe, self._tools.limits.probe)
        self._done: dict[str, object] = {}

    def facts(self) -> MediaFacts:
        return self._once("facts", self._probe)

    def layout(self) -> Mp4Layout:
        return self._once("layout", self._walk)

    def keyframes(self) -> tuple[float, ...]:
        """Presentation times of the keyframes of the first picture, in seconds, ascending."""
        return self._once("keyframes", self._list_keyframes)

    def open_gop(self) -> OpenGop:
        return self._once("open_gop", self._read_open_gop)

    def decode(self) -> DecodeResult:
        return self._once("decode", self._decode)

    def loudness(self) -> Loudness:
        return self._once("loudness", self._meter)

    def _once(self, name: str, measure: Callable[[], _T]) -> _T:
        if name not in self._done:
            LOG.debug("measuring %s of %s", name, self._shown)
            try:
                self._done[name] = measure()
            except MeasureError as error:
                LOG.debug("%s of %s failed: %s", name, self._shown, error)
                self._done[name] = error
        outcome = self._done[name]
        if isinstance(outcome, MeasureError):
            raise outcome
        return cast("_T", outcome)

    def _probe(self) -> MediaFacts:
        try:
            return self._prober.probe(self._path)
        except FfprobeUnavailableError as error:
            raise ToolMissingError(str(error)) from error
        except ProbeError as error:
            raise MeasureError(str(error)) from error

    def _walk(self) -> Mp4Layout:
        try:
            return self._tools.walker.walk(self._path)
        except Mp4ReadError as error:
            raise MeasureError(str(error)) from error

    def _list_keyframes(self) -> tuple[float, ...]:
        argv = ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0"]
        argv += ["-skip_frame", "nokey", "-show_entries", "frame=pts_time"]
        argv += ["-of", "default=noprint_wrappers=1:nokey=1", str(self._path.absolute())]
        try:
            done = run_captured(argv, self._tools.limits.keyframes, self._tools.run)
        except CommandError as error:
            raise MeasureError(
                f"keyframes of {self._shown} could not be listed: {error}"
            ) from error
        times = {
            _seconds(line) for line in done.stdout.decode("utf-8", errors="replace").splitlines()
        }
        times.discard(None)
        return tuple(sorted(cast("set[float]", times)))

    def _read_open_gop(self) -> OpenGop:
        start = self.layout().media_start
        if start is None:
            return OpenGop(None, "the file has no media data box to read encoder settings from")
        try:
            with self._path.open("rb") as stream:
                stream.seek(start)
                head = stream.read(SETTINGS_WINDOW)
        except OSError as error:
            reason = error.strerror or str(error)
            raise MeasureError(
                f"{self._shown} cannot be read for encoder settings ({reason})"
            ) from error
        return gop_from_settings(head)

    def _decode(self) -> DecodeResult:
        argv = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file"]
        argv += ["-i", str(self._path.absolute()), "-f", "null", "-"]
        limit = self._tools.limits.decode
        try:
            done = self._tools.run(argv, capture_output=True, timeout=limit, check=False)
        except subprocess.TimeoutExpired:
            raise MeasureError(
                f"ffmpeg did not finish decoding {self._shown} in {limit:g} s"
            ) from None
        except OSError as error:
            raise MeasureError(
                f"ffmpeg could not be started for {self._shown} ({error})"
            ) from error
        text = done.stderr.decode("utf-8", errors="replace") if done.stderr else ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        kept = tuple(clipped(line, COMPLAINT_LIMIT) for line in lines[:COMPLAINTS_KEPT])
        return DecodeResult(done.returncode, kept, len(lines))

    def _meter(self) -> Loudness:
        timeouts = Timeouts(loudness=self._tools.limits.loudness)
        # The meter does not read the delivery spec; Deliverer just needs one to be built.
        deliverer = Deliverer(VERTICAL_1080X1920_30, self._tools.run, timeouts)
        try:
            return deliverer.measure_loudness(self._path.absolute())
        except (CommandError, DeliveryError) as error:
            raise MeasureError(
                f"loudness of {self._shown} could not be measured: {error}"
            ) from error


def _seconds(line: str) -> float | None:
    """A time printed by ffprobe; None for N/A and for anything that is no finite number."""
    try:
        value = float(line.strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _require_file(path: str | os.PathLike[str]) -> Path:
    target = Path(os.fspath(path)) if isinstance(path, str | os.PathLike) and path else None
    if target is None:
        raise ValueError(f"path must be a non-empty text or a path, got {path!r}")
    shown = clipped(repr(target.name), NAME_LIMIT)
    try:
        mode = target.stat().st_mode
    except OSError as error:
        raise FileUnavailableError(f"{shown} cannot be read ({error.strerror or error})") from error
    except ValueError as error:
        raise FileUnavailableError(f"{shown} cannot be read ({error})") from error
    if not stat.S_ISREG(mode):
        raise FileUnavailableError(f"{shown} is not a regular file")
    return target


def _require_programs(which: Callable[[str], str | None]) -> None:
    missing = [program for program in PROGRAMS if which(program) is None]
    if missing:
        names = " and ".join(missing)
        raise ToolMissingError(f"{names} not found on PATH; install FFmpeg to measure files")
