"""Makes a review copy of a master with ffmpeg: H.264 and AAC in an MP4 that ordinary players
open, then checks that GStreamer finds its sound and that it sounds as loud as the master."""

from __future__ import annotations

import logging
import re
import shlex
import shutil
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dvrkit.cli_io import place
from dvrkit.commands import (
    BytesRunner,
    CommandError,
    run_captured,
    run_with_closed_stdin,
)
from dvrkit.deliver import VERTICAL_1080X1920_30, Loudness
from dvrkit.deliver_run import Deliverer, check_targets
from dvrkit.errors import ResolveError
from dvrkit.probe_rules import QcFinding
from dvrkit.render_facts import shown

LOG = logging.getLogger(__name__)

REVIEW_SUFFIX = "_review.mp4"
# Policy: crf 18 keeps the picture close to the master; a review copy is watched, not uploaded.
VIDEO_ARGS = ("-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p")
AUDIO_ARGS = ("-c:a", "aac", "-b:a", "256k")
# Container tags go, and Resolve's 01:00:00:00 start would ride along as a timecode track.
CONTAINER_ARGS = (
    *("-map_metadata", "-1", "-map_chapters", "-1"),
    *("-movflags", "+faststart", "-write_tmcd", "0"),
)
# Measured 2026-11-19: 20 masters and 12 music and mix files held within 0.1 LU after AAC
# 256 kb/s, so the 0.5 LU tolerance leaves margin.
LOUDNESS_TOLERANCE_LU = 0.5
# Policy: leaves two loudness passes (300 s each) and the GStreamer look under the 3900 s wrapper.
ENCODE_TIMEOUT_S = 3000.0
DISCOVER_TIMEOUT_S = 60.0
DISCOVERER = "gst-discoverer-1.0"
# What gst-discoverer-1.0 1.24.2 prints for a sound ("    audio #2: MPEG-4 AAC"), 2026-11-02.
_AUDIO_LINE = re.compile(r"^\s*audio #\d+:", re.MULTILINE)
# It exits 0 on a file it cannot read and prints this line instead (1.24.2, 2026-11-02).
_DISCOVER_ERROR = "An error was encountered while discovering the file"


class ReviewError(ResolveError):
    """No review copy was made; the master is untouched."""


@dataclass(frozen=True)
class ReviewOutcome:
    """The copy that was made and what its checks found; `gstreamer_audio` is None when unread."""

    master: Path
    review: Path
    master_lufs: float | None
    review_lufs: float | None
    gstreamer_audio: bool | None
    findings: tuple[QcFinding, ...]

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)


def review_path(master: Path) -> Path:
    """`<name>_review.mp4` beside the master."""
    return master.with_name(f"{master.stem}{REVIEW_SUFFIX}")


def encode_command(master: Path, out: Path) -> list[str]:
    """The ffmpeg call: first picture and first sound, not normalised, container tags dropped."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(master)]
    command += ["-map", "0:v:0", "-map", "0:a:0", *VIDEO_ARGS, *AUDIO_ARGS, *CONTAINER_ARGS]
    return [*command, "-f", "mp4", str(out)]


def gstreamer_sound(report: str) -> bool:
    """Whether a gst-discoverer-1.0 report lists a sound; a report of a failure is a ReviewError."""
    if _DISCOVER_ERROR in report:
        lines = [line.strip() for line in report.splitlines() if line.strip()]
        reason = lines[-1] if lines else _DISCOVER_ERROR
        raise ReviewError(f"GStreamer cannot read the file: {reason}")
    return bool(_AUDIO_LINE.search(report))


def _fail(code: str, message: str) -> QcFinding:
    LOG.warning("review copy: %s: %s", code, message)
    return QcFinding("fail", code, message)


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("review copy: %s: %s", code, message)
    return QcFinding("warn", code, message)


class ReviewCopy:
    """Encodes and checks one review copy; `run` stands in for subprocess.run in tests."""

    def __init__(
        self,
        loudness: Callable[[Path], Loudness],
        run: BytesRunner = run_with_closed_stdin,
        which: Callable[[str], str | None] = shutil.which,
    ) -> None:
        if not callable(loudness) or not callable(run) or not callable(which):
            raise ValueError("a review copy needs a loudness meter, a runner and a program lookup")
        self._loudness = loudness
        self._run = run
        self._which = which

    @classmethod
    def system(cls) -> ReviewCopy:
        return cls(Deliverer(VERTICAL_1080X1920_30).measure_loudness)

    def make(self, master: Path) -> ReviewOutcome:
        """Writes the copy beside the master, never over a file; ReviewError when none was made."""
        _require_master(master)
        target = review_path(master)
        try:
            check_targets(target)
        except ResolveError as error:
            raise ReviewError(str(error)) from error
        self._encode(master, target)
        LOG.info("made the review copy %s", target)
        audio, heard = self._gstreamer(target)
        before, after, levels = self._levels(master, target)
        return ReviewOutcome(
            master=master,
            review=target,
            master_lufs=before,
            review_lufs=after,
            gstreamer_audio=audio,
            findings=(*heard, *levels),
        )

    def _encode(self, master: Path, target: Path) -> None:
        partial = target.with_name(f"{target.name}.{uuid.uuid4().hex}.part")
        command = encode_command(master, partial)
        LOG.debug("running %s", shlex.join(command))
        try:
            run_captured(command, ENCODE_TIMEOUT_S, self._run)
            place(partial, target)
        except CommandError as error:
            raise ReviewError(f"no review copy of {master.name}: {error}") from error
        except FileExistsError as error:
            raise ReviewError(f"refusing to overwrite existing file: {target}") from error
        except OSError as error:
            raise ReviewError(f"cannot place the review copy at {target}: {error}") from error
        finally:
            partial.unlink(missing_ok=True)

    def _gstreamer(self, target: Path) -> tuple[bool | None, list[QcFinding]]:
        if self._which(DISCOVERER) is None:
            message = f"{DISCOVERER} is not installed, so no GStreamer player was tried"
            return None, [_warn("gstreamer_unchecked", message)]
        try:
            report = run_captured([DISCOVERER, str(target)], DISCOVER_TIMEOUT_S, self._run)
            audio = gstreamer_sound(report.stdout.decode("utf-8", errors="replace"))
        except CommandError as error:
            return None, [_warn("gstreamer_unchecked", f"{DISCOVERER} did not answer: {error}")]
        except ReviewError as error:
            return False, [_fail("gstreamer_unreadable", str(error))]
        if not audio:
            message = (
                f"GStreamer finds no sound in {target.name}, so its players would play it mute"
            )
            return False, [_fail("gstreamer_no_audio", message)]
        return True, []

    def _levels(
        self, master: Path, target: Path
    ) -> tuple[float | None, float | None, list[QcFinding]]:
        try:
            before = self._loudness(master).integrated
            after = self._loudness(target).integrated
        except ResolveError as error:
            return None, None, [_warn("loudness_unchecked", f"cannot measure: {error}")]
        apart = abs(after - before)
        if apart <= LOUDNESS_TOLERANCE_LU:
            return before, after, []
        message = (
            f"the copy measures {after:.1f} LUFS against the master's {before:.1f} LUFS, "
            f"{apart:.1f} LU apart (allowed {LOUDNESS_TOLERANCE_LU:g})"
        )
        return before, after, [_fail("loudness_changed", message)]


def make_review(master: Path) -> ReviewOutcome:
    """The review copy through the real programs."""
    return ReviewCopy.system().make(master)


def _require_master(master: Path) -> None:
    if not isinstance(master, Path) or not master.is_absolute():
        raise ValueError(f"the master must be an absolute Path, got {master!r}")
    try:
        info = master.stat()
    except OSError as error:
        raise ReviewError(f"cannot read the master {shown(master)}: {error.strerror}") from error
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise ReviewError(f"the master {shown(master)} is not a file with content")
