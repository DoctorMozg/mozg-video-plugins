"""Judges the sound of a master by its samples, read from ffmpeg in blocks: a stereo stem keeps
its side, no run of samples sits at full scale, and no planned sound is digital silence."""

from __future__ import annotations

import logging
import math
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Protocol

import numpy as np
import numpy.typing as npt

from dvrkit.audio_measure import CHANNELS, SILENCE_DB, Audio
from dvrkit.conform_manifest import LoudnessTarget
from dvrkit.deliver import Loudness, MediaFacts
from dvrkit.errors import ResolveError
from dvrkit.ffmpeg_pipe import Spawn, Spawned, Timers, complaint, kill_after
from dvrkit.probe_rules import QcFinding
from dvrkit.validate import is_number, require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

# ffmpeg writes the sound as little-endian 32-bit floats, which hold 24-bit PCM exactly.
SOUND_SAMPLE = np.dtype("<f4")
# Float64 stereo for a 200 s master is 154 MB, so the sound is read ten seconds at a time.
BLOCK_SECONDS = 10
# Policy, not a measurement: ten seconds of PCM decode in far less, so a silent minute is a hang.
BLOCK_TIMEOUT_S = 60.0
# The largest 16-bit sample, so a clip of 16-bit or 24-bit sound reaches it.
FULL_SCALE = 32767 / 32768
# Policy, checked 2026-11-19: runs of 3 or more samples are counted (1 sample is not, 2 only warn
# through the true peak) and 31 real masters had none. Three in a row at full scale is one clip.
CLIP_RUN = 3
# A song mastered at -0.3 dBTP would trip a -1 dBTP line, so only a peak above 0 dBTP counts.
TRUE_PEAK_LIMIT_DB = 0.0
# The EBU R128 allowance for a programme that cannot meet its target exactly, as the platform data
# keeps it for delivery. A policy value: the check trips just past 1 LU at known offsets of -2 to
# +2 dB, and 28 ffmpeg-built masters read within 0.4 LU of their target (2026-11-19).
TARGET_TOLERANCE_LU = 1.0

Mask = npt.NDArray[np.bool_]


class SoundReadError(ResolveError):
    """The sound of a file could not be read to the end; its checks are not made."""


@dataclass(frozen=True)
class SoundWindow:
    """A stretch of the master where the plan has sound; `stereo` when a stereo stem plays in it."""

    label: str
    start_s: float
    end_s: float
    stereo: bool = False

    def __post_init__(self) -> None:
        require_text(self.label, "the window label")
        for name in ("start_s", "end_s"):
            value = getattr(self, name)
            if not is_number(value) or value < 0:
                raise ValueError(f"{self.label}: {name} must be a finite number, 0 or more")
            object.__setattr__(self, name, float(value))
        if self.end_s <= self.start_s:
            raise ValueError(
                f"{self.label} must end after it starts, got {self.start_s}-{self.end_s}"
            )
        if not isinstance(self.stereo, bool):
            raise ValueError(f"{self.label}: stereo must be True or False, got {self.stereo!r}")


@dataclass(frozen=True)
class WindowReading:
    """What one window sounds like in the master; `heard` counts its samples the master holds."""

    window: SoundWindow
    heard: int
    silent: bool
    side_db: float


@dataclass(frozen=True)
class SoundReading:
    """The sample facts of a master: its length, its windows and the clipped runs it holds."""

    samples: int
    rate: int
    windows: tuple[WindowReading, ...]
    clip_runs: int
    first_clip: int | None


class SoundBlocks(Protocol):
    """Hands out the first sound of a stereo file (the caller checks the layout) in blocks."""

    def blocks(self, path: Path, block_samples: int) -> AbstractContextManager[Iterator[Audio]]: ...


class BlockSink(Protocol):
    """Takes every block of the master in order, with the sample it starts at."""

    def feed(self, block: Audio, offset: int) -> None: ...


class FfmpegSound:
    """Decodes with ffmpeg through a pipe, so only one block is ever held in memory."""

    def __init__(
        self,
        spawn: Spawn = subprocess.Popen,
        timer: Timers = threading.Timer,
        block_timeout_s: float = BLOCK_TIMEOUT_S,
    ) -> None:
        if not callable(spawn) or not callable(timer):
            raise ValueError("spawn and timer must be callable")
        self._spawn = spawn
        self._timer = timer
        self._timeout = require_positive(block_timeout_s, "the block time limit in seconds")

    @contextmanager
    def blocks(self, path: Path, block_samples: int) -> Iterator[Iterator[Audio]]:
        if not isinstance(path, Path):
            raise ValueError(f"the path must be a Path, got {path!r}")
        size = require_whole(block_samples, "the block size in samples", least=1)
        # A pipe nobody reads while the sound is read fills up and blocks ffmpeg for good.
        with tempfile.TemporaryFile() as complaints, self._start(path, complaints) as process:
            try:
                yield self._read(path, process, complaints, size * SOUND_SAMPLE.itemsize * CHANNELS)
            finally:
                process.kill()

    def _start(self, path: Path, complaints: IO[bytes]) -> AbstractContextManager[Spawned]:
        try:
            return self._spawn(
                _sound_command(path),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=complaints,
            )
        except OSError as error:
            raise SoundReadError(f"cannot start ffmpeg for {path.name}: {error}") from error

    def _read(
        self, path: Path, process: Spawned, complaints: IO[bytes], block_bytes: int
    ) -> Iterator[Audio]:
        stream = process.stdout
        if stream is None:
            raise SoundReadError(f"ffmpeg gave no output stream for {path.name}")
        what = f"the sound of {path.name}"
        while True:
            with kill_after(process, self._timeout, self._timer) as expired:
                raw = stream.read(block_bytes)
            if expired.is_set():
                raise SoundReadError(f"ffmpeg gave no sound within {self._timeout:g} s for {what}")
            last = len(raw) < block_bytes
            # ffmpeg's own reason for stopping early beats a complaint about a cut sample.
            if last:
                self._require_clean_end(process, complaints, what)
            if raw:
                yield _stereo(raw, what)
            if last:
                return

    def _require_clean_end(self, process: Spawned, complaints: IO[bytes], what: str) -> None:
        try:
            code = process.wait(timeout=self._timeout)
        except subprocess.TimeoutExpired as error:
            raise SoundReadError(f"ffmpeg did not end after {what}") from error
        if code:
            reason = complaint(complaints) or f"exit code {code}"
            raise SoundReadError(f"ffmpeg could not decode {what}: {reason}")


def _sound_command(path: Path) -> list[str]:
    # The first sound only, in its own rate and channel count.
    return [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-map",
        "0:a:0",
        "-f",
        "f32le",
        "-",
    ]


def _stereo(raw: bytes, what: str) -> Audio:
    if len(raw) % (SOUND_SAMPLE.itemsize * CHANNELS):
        raise SoundReadError(
            f"ffmpeg wrote {len(raw)} bytes of {what}, not a whole number of stereo samples"
        )
    return np.frombuffer(raw, dtype=SOUND_SAMPLE).astype(np.float64).reshape(-1, CHANNELS)


@dataclass
class _ClipRuns:
    """Counts runs at full scale on one channel; a run may go on from one block into the next."""

    count: int = 0
    first: int | None = None
    _open: int = 0
    _open_start: int = 0

    def feed(self, hot: Mask, offset: int) -> None:
        edges = np.flatnonzero(np.diff(np.concatenate(([0], hot.view(np.int8), [0]))))
        starts, ends = edges[0::2], edges[1::2]
        if not starts.size:
            self.close()
            return
        lengths, at = ends - starts, starts + offset
        if starts[0] == 0 and self._open:
            lengths[0] += self._open
            at[0] = self._open_start
            self._open = 0
        else:
            self.close()
        still_open = bool(ends[-1] == hot.size)
        done = slice(0, -1) if still_open else slice(None)
        self._count(lengths[done], at[done])
        if still_open:
            self._open, self._open_start = int(lengths[-1]), int(at[-1])

    def close(self) -> None:
        if self._open:
            self._count(np.asarray([self._open]), np.asarray([self._open_start]))
        self._open = 0

    def _count(self, lengths: npt.NDArray[np.int64], at: npt.NDArray[np.int64]) -> None:
        long_enough = at[lengths >= CLIP_RUN]
        self.count += int(long_enough.size)
        # Runs arrive in the order they sit in, so the first one counted is the earliest.
        if long_enough.size and self.first is None:
            self.first = int(long_enough[0])


@dataclass
class _WindowSum:
    window: SoundWindow
    start: int
    end: int
    heard: int = 0
    side_power: float = 0.0
    silent: bool = True

    @classmethod
    def at_rate(cls, window: SoundWindow, rate: int) -> _WindowSum:
        start = round(window.start_s * rate)
        # A window shorter than a sample still covers the sample it starts in.
        return cls(window, start, max(start + 1, round(window.end_s * rate)))

    def feed(self, block: Audio, offset: int) -> None:
        low, high = max(self.start, offset), min(self.end, offset + len(block))
        if low >= high:
            return
        part = block[low - offset : high - offset]
        side = (part[:, 0] - part[:, 1]) / 2
        self.heard += high - low
        self.side_power += float(np.dot(side, side))
        self.silent = self.silent and not bool(np.any(part))

    def reading(self) -> WindowReading:
        side_db = SILENCE_DB
        if self.side_power > 0.0:
            side_db = max(SILENCE_DB, 10 * math.log10(self.side_power / self.heard))
        return WindowReading(self.window, self.heard, self.silent, side_db)


@dataclass
class _Tally:
    windows: list[_WindowSum]
    sinks: tuple[BlockSink, ...] = ()
    runs: list[_ClipRuns] = field(default_factory=lambda: [_ClipRuns() for _ in range(CHANNELS)])
    samples: int = 0

    def feed(self, block: Audio) -> None:
        for window in self.windows:
            window.feed(block, self.samples)
        for sink in self.sinks:
            sink.feed(block, self.samples)
        hot = np.abs(block) >= FULL_SCALE
        for channel, runs in enumerate(self.runs):
            runs.feed(hot[:, channel], self.samples)
        self.samples += len(block)

    def reading(self, rate: int) -> SoundReading:
        for runs in self.runs:
            runs.close()
        firsts = [runs.first for runs in self.runs if runs.first is not None]
        return SoundReading(
            samples=self.samples,
            rate=rate,
            windows=tuple(window.reading() for window in self.windows),
            clip_runs=sum(runs.count for runs in self.runs),
            first_clip=min(firsts) if firsts else None,
        )


class MasterSound:
    """Reads a master's sound once and judges it against the windows the plan gives."""

    def __init__(
        self,
        sound: SoundBlocks,
        loudness: Callable[[Path], Loudness],
        block_seconds: int = BLOCK_SECONDS,
    ) -> None:
        if not callable(getattr(sound, "blocks", None)) or not callable(loudness):
            raise ValueError("a sound check needs a block reader and a loudness meter")
        self._sound = sound
        self._loudness = loudness
        self._block_seconds = require_whole(block_seconds, "the block length in seconds", least=1)

    def check(
        self,
        path: Path,
        facts: MediaFacts,
        windows: Sequence[SoundWindow],
        sinks: Sequence[BlockSink] = (),
        target: LoudnessTarget | None = None,
    ) -> list[QcFinding]:
        """The findings of the sound, and of its loudness against `target` when one is set;
        SoundReadError when it cannot be read to the end."""
        if target is not None and not isinstance(target, LoudnessTarget):
            raise ValueError(f"the target must be a LoudnessTarget or None, got {target!r}")
        reading = self.measure(path, facts, windows, sinks)
        try:
            loudness = self._loudness(path)
        except ResolveError as error:
            raise SoundReadError(f"cannot measure the true peak of {path.name}: {error}") from error
        findings = judge(reading, loudness.true_peak)
        off = None if target is None else off_target(loudness, target)
        findings += [off] if off else []
        LOG.info("judged the sound of %s: %d finding(s)", path.name, len(findings))
        return findings

    def measure(
        self,
        path: Path,
        facts: MediaFacts,
        windows: Sequence[SoundWindow],
        sinks: Sequence[BlockSink] = (),
    ) -> SoundReading:
        """Reads the sound in blocks and sums what the judgement needs; each sink is handed every
        block too, so a comparison costs no second read."""
        rate = _require_stereo(facts, path)
        if not all(isinstance(window, SoundWindow) for window in windows):
            raise ValueError(f"windows must be SoundWindow values, got {windows!r}")
        if not all(callable(getattr(sink, "feed", None)) for sink in sinks):
            raise ValueError(f"sinks must each have a feed method, got {sinks!r}")
        tally = _Tally([_WindowSum.at_rate(window, rate) for window in windows], tuple(sinks))
        LOG.info("reading the sound of %s against %d window(s)", path.name, len(windows))
        with self._sound.blocks(path, rate * self._block_seconds) as blocks:
            for block in blocks:
                tally.feed(block)
        return tally.reading(rate)


def _require_stereo(facts: MediaFacts, path: Path) -> int:
    if not isinstance(facts, MediaFacts):
        raise ValueError(f"the file facts must be MediaFacts, got {facts!r}")
    if facts.channels != CHANNELS or not facts.sample_rate:
        # Another layout is a wrong master, which the fact check reports; it is never folded.
        raise SoundReadError(
            f"{path.name} has {facts.channels} channel(s) at {facts.sample_rate} Hz; "
            f"only {CHANNELS}-channel sound is judged"
        )
    return facts.sample_rate


def judge(reading: SoundReading, true_peak_db: float) -> list[QcFinding]:
    """Silence and a lost side fail; a clip only warns, as delivery can still tame it."""
    if not isinstance(reading, SoundReading):
        raise ValueError(f"the reading must be a SoundReading, got {reading!r}")
    # Silence measures -inf dBTP, which is a reading; NaN and +inf are not.
    if not (is_number(true_peak_db) or true_peak_db == -math.inf):
        raise ValueError(f"the true peak must be a number of dBTP, got {true_peak_db!r}")
    findings = [finding for window in reading.windows for finding in _window_findings(window)]
    clipping = _clipping(reading, true_peak_db)
    return findings + ([clipping] if clipping else [])


def off_target(loudness: Loudness, target: LoudnessTarget) -> QcFinding | None:
    """A warning when the master lies further from the target than the tolerance, or peaks over
    the target's ceiling; delivery can still bring it there."""
    reasons = []
    apart = loudness.integrated - target.integrated_lufs
    if not abs(apart) <= TARGET_TOLERANCE_LU:
        reasons.append(
            f"the master measures {loudness.integrated:.1f} LUFS against the target of "
            f"{target.integrated_lufs:g} LUFS, {apart:+.1f} LU (allowed {TARGET_TOLERANCE_LU:g})"
        )
    ceiling = target.true_peak_dbtp
    if ceiling is not None and loudness.true_peak > ceiling:
        reasons.append(
            f"the true peak is {loudness.true_peak:+.1f} dBTP, above the target's {ceiling:g} dBTP"
        )
    if not reasons:
        return None
    message = "; ".join(reasons)
    LOG.info("master sound: loudness_off_target: %s", message)
    return QcFinding("warn", "loudness_off_target", message)


def _span(window: SoundWindow) -> str:
    return f"{window.label} ({window.start_s:.3f}-{window.end_s:.3f} s)"


def _window_findings(window: WindowReading) -> list[QcFinding]:
    if not window.heard:
        LOG.warning("%s lies past the end of the master and is not judged", window.window.label)
        return []
    if window.silent:
        planned = _span(window.window)
        return [_fail("silent_window", f"the master is digital silence over {planned}")]
    if window.window.stereo and window.side_db <= SILENCE_DB:
        message = (
            f"left and right are the same sample for sample over {_span(window.window)}, "
            "where a stereo stem plays: the stereo was folded to mono"
        )
        return [_fail("stereo_lost", message)]
    return []


def _clipping(reading: SoundReading, true_peak_db: float) -> QcFinding | None:
    reasons = []
    if true_peak_db > TRUE_PEAK_LIMIT_DB:
        reasons.append(
            f"the true peak is {true_peak_db:+.1f} dBTP, above {TRUE_PEAK_LIMIT_DB:g} dBTP"
        )
    if reading.clip_runs:
        first = (reading.first_clip or 0) / reading.rate
        reasons.append(
            f"{reading.clip_runs} run(s) of {CLIP_RUN} or more samples sit at full scale, "
            f"the first at {first:.3f} s"
        )
    if not reasons:
        return None
    message = "; ".join(reasons)
    LOG.info("master sound: clipping: %s", message)
    return QcFinding("warn", "clipping", message)


def _fail(code: str, message: str) -> QcFinding:
    LOG.warning("master sound: %s: %s", code, message)
    return QcFinding("fail", code, message)
