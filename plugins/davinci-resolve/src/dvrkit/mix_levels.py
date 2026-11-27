"""The level of a clip over the window it plays, from ffmpeg's EBU R128 meter: the body by the
median momentary loudness, and a burst named when the integrated level rides far above it."""

from __future__ import annotations

import logging
import re
import shlex
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dvrkit.commands import BytesRunner, CommandError, run_captured
from dvrkit.errors import ResolveError
from dvrkit.report import quoted
from dvrkit.validate import is_number, require_non_negative, require_positive

LOG = logging.getLogger(__name__)

# Policy, UNTESTED: set from two takes whose integrated level rode on a short late burst.
BURST_LU = 10.0
# LRA comes from 3 s short-term values (EBU Tech 3342), so a shorter window holds too few of them.
LRA_MIN_S = 10.0
# The absolute gate of BS.1770; ffmpeg prints -120.7 for a block until its first 400 ms are in.
GATE_LUFS = -70.0
# Policy: a clip of a few seconds decodes in well under a second, so this long is a hang.
MEASURE_TIMEOUT_S = 120.0
_NUMBER = r"(-inf|-?[0-9]+(?:\.[0-9]+)?)"
# A block every 100 ms, `t` at its end and counted from the window start (ffmpeg 6.1.1).
_FRAME = re.compile(rf"\bt:\s*([0-9]+(?:\.[0-9]+)?)\s.*?\bM:\s*{_NUMBER}\s+S:")
_INTEGRATED = re.compile(rf"^\s*I:\s+{_NUMBER}\s+LUFS", re.MULTILINE)
_RANGE = re.compile(rf"^\s*LRA:\s+{_NUMBER}\s+LU\s*$", re.MULTILINE)
_TRUE_PEAK = re.compile(rf"True peak:\s+Peak:\s+{_NUMBER}\s+dBFS")
# "-map 0:a:0" is the only map of the command: ffmpeg refuses it when the file has no sound.
_MAP_REFUSED = "for option 'map'"


class LevelError(ResolveError):
    """The meter could not run on a window, or printed nothing that can be read."""


@dataclass(frozen=True)
class Window:
    """The stretch of a file an item plays, in seconds from the start of the file."""

    path: Path
    start_s: float
    duration_s: float

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path):
            raise ValueError(f"path must be a Path, got {quoted(self.path)}")
        require_non_negative(self.start_s, "start_s")
        require_positive(self.duration_s, "duration_s")

    @property
    def label(self) -> str:
        return f"{self.path.name} from {self.start_s:g} s for {self.duration_s:g} s"


@dataclass(frozen=True)
class ItemLevels:
    """LUFS, LU and dBTP over a window; None where nothing rose above the gate. `measured_s` is
    the sound the window held, less than asked when the file ends early."""

    measured_s: float
    integrated: float | None = None
    median_momentary: float | None = None
    loudest_momentary: float | None = None
    loudest_at_s: float | None = None
    true_peak: float | None = None
    loudness_range: float | None = None

    def __post_init__(self) -> None:
        require_non_negative(self.measured_s, "measured_s")
        levels = (self.integrated, self.median_momentary, self.loudest_momentary)
        others = (self.loudest_at_s, self.true_peak, self.loudness_range)
        if not all(value is None or is_number(value) for value in (*levels, *others)):
            raise ValueError("every level of an item must be a finite number or None")

    @property
    def burst_lu(self) -> float | None:
        """How far the integrated level sits above the body; None when either is unknown."""
        if self.integrated is None or self.median_momentary is None:
            return None
        return round(self.integrated - self.median_momentary, 1)

    @property
    def bursty(self) -> bool:
        burst = self.burst_lu
        return burst is not None and burst > BURST_LU

    @property
    def body(self) -> float | None:
        """The level a gain is set from: a burst would set it from a few loud blocks."""
        return self.median_momentary if self.bursty else self.integrated


class LevelMeter(Protocol):
    """What a mix plan needs of a meter, so a test can stand in for ffmpeg."""

    def measure(self, window: Window) -> ItemLevels: ...


def parse_levels(log_text: str) -> ItemLevels:
    """Reads ebur128's frame log (framelog=info, times from the window start) and its summary."""
    if not isinstance(log_text, str):
        raise ValueError(f"the ebur128 log must be a text, got {quoted(log_text)}")
    frames_text, marker, summary = log_text.rpartition("Summary:")
    if not marker:
        raise LevelError("ebur128 printed no summary, so the window has no level")
    frames = [(float(at), _gated(level)) for at, level in _FRAME.findall(frames_text)]
    if not frames:
        # With no block metered the summary still prints, and says 0.0 dBFS for the true peak.
        return ItemLevels(measured_s=0.0)
    measured_s = round(frames[-1][0], 1)
    heard = [(at, level) for at, level in frames if level is not None]
    loudest_at, loudest = max(heard, key=lambda pair: pair[1]) if heard else (None, None)
    return ItemLevels(
        measured_s=measured_s,
        integrated=_gated(_summary_value(_INTEGRATED, summary, "integrated loudness")),
        median_momentary=statistics.median(level for _, level in heard) if heard else None,
        loudest_momentary=loudest,
        loudest_at_s=None if loudest_at is None else round(loudest_at, 1),
        true_peak=_heard_peak(_summary_value(_TRUE_PEAK, summary, "true peak")),
        loudness_range=_range(summary) if measured_s >= LRA_MIN_S else None,
    )


def _gated(text: str) -> float | None:
    value = float(text)
    return value if value > GATE_LUFS else None


def _heard_peak(text: str) -> float | None:
    value = float(text)
    return None if value == float("-inf") else value


def _range(summary: str) -> float:
    return float(_summary_value(_RANGE, summary, "loudness range"))


def _summary_value(pattern: re.Pattern[str], summary: str, what: str) -> str:
    found = pattern.search(summary)
    if found is None:
        raise LevelError(f"the ebur128 summary states no {what}")
    return found.group(1)


class FfmpegLevels:
    """Meters a window with ffmpeg; atrim cuts it out first, so the summary covers it alone."""

    def __init__(
        self, run: BytesRunner = subprocess.run, timeout_s: float = MEASURE_TIMEOUT_S
    ) -> None:
        if not callable(run):
            raise ValueError(f"run must be callable, got {quoted(run)}")
        self._run = run
        self._timeout = require_positive(timeout_s, "timeout_s")

    def measure(self, window: Window) -> ItemLevels:
        if not isinstance(window, Window):
            raise ValueError(f"window must be a Window, got {quoted(window)}")
        command = meter_command(window)
        LOG.debug("metering %s: %s", window.label, shlex.join(command))
        try:
            done = run_captured(command, self._timeout, self._run)
        except CommandError as error:
            LOG.error("metering %s failed: %s", window.label, error)
            if error.ran and _MAP_REFUSED in str(error):
                raise LevelError(f"{window.path.name} has no audio stream to meter") from error
            raise LevelError(f"cannot meter {window.label}: {error}") from error
        levels = parse_levels(done.stderr)
        LOG.info(
            "levels of %s: integrated %s, body %s, burst %s LU%s",
            window.label,
            levels.integrated,
            levels.body,
            levels.burst_lu,
            ", bursty" if levels.bursty else "",
        )
        return levels


def meter_command(window: Window) -> list[str]:
    """The ffmpeg call that meters a window; asetpts makes the logged times count from its start."""
    if not isinstance(window, Window):
        raise ValueError(f"window must be a Window, got {quoted(window)}")
    cut = f"atrim=start={window.start_s:.6f}:duration={window.duration_s:.6f}"
    chain = f"{cut},asetpts=PTS-STARTPTS,ebur128=peak=true:framelog=info"
    source = ["-i", str(window.path), "-map", "0:a:0", "-af", chain]
    return ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", *source, "-f", "null", "-"]
