"""The ffmpeg side of `ffkit scan`: one low-resolution video pass, one audio pass, contact sheets.
Every subprocess runs under a time limit and without a shell."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import IO

import numpy as np
from numpy.typing import NDArray

from ffkit.mediarun import ToolError, run_tool
from ffkit.scandata import ScanError
from ffkit.silences import parse_silences

LOG = logging.getLogger(__name__)

SIDE = 160
CHANGED_LEVELS = 12
READ_FRAMES = 128
AUDIO_RATE = 16000
STDERR_SHOWN = 400
SHEET_TIMEOUT_S = 60.0
SHEET_FRAMES = 6
SHEET_SIDE = 200

_CUT = re.compile(r"lavfi\.scd\.score:\s*([\d.]+),\s*lavfi\.scd\.time:\s*([\d.]+)")


@dataclass(frozen=True)
class VideoProfile:
    motion: NDArray[np.float64]
    spread: NDArray[np.float64]
    cuts: list[tuple[float, float]]


@dataclass(frozen=True)
class AudioProfile:
    samples: NDArray[np.float32]
    silences: list[tuple[float, float]]


def _tail(text: str) -> str:
    return text.strip()[-STDERR_SHOWN:] or "no message"


class MediaScanner:
    def __init__(self, timeout_s: float, program: str = "ffmpeg") -> None:
        self._timeout_s = timeout_s
        self._program = program

    def video_pass(self, path: Path, step: float, cut_threshold: float) -> VideoProfile:
        """Mean absolute change between the frames `step` apart on a 160 px grey copy, the share of
        the frame that changed, and the shot cuts `scdet` sees at the full frame rate."""
        chain = (
            f"scale={SIDE}:{SIDE}:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
            f"pad={SIDE}:{SIDE}:(ow-iw)/2:(oh-ih)/2,format=gray,"
            f"scdet=threshold={cut_threshold:g}:sc_pass=0,fps={1 / step:.6g}"
        )
        argv = [self._program, "-nostdin", "-nostats", "-v", "info", "-threads"]
        argv += [str(min(os.cpu_count() or 1, 16)), "-i", str(path), "-an", "-sn", "-map", "0:v:0"]
        argv += ["-vf", chain, "-f", "rawvideo", "-pix_fmt", "gray", "-"]
        LOG.debug("video pass: %s", argv)
        with tempfile.TemporaryFile() as log:
            motion, spread = self._stream_frames(argv, log)
            log.seek(0)
            text = log.read().decode("utf-8", errors="replace")
        cuts = [(float(t), float(score)) for score, t in _CUT.findall(text)]
        return VideoProfile(np.array(motion), np.array(spread), cuts)

    def _stream_frames(self, argv: list[str], log: IO[bytes]) -> tuple[list[float], list[float]]:
        frame_bytes = SIDE * SIDE
        motion: list[float] = []
        spread: list[float] = []
        previous: NDArray[np.int16] | None = None
        try:
            process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=log)
        except OSError as error:
            raise ScanError(f"ffmpeg cannot be run: {error}") from error
        assert process.stdout is not None
        expired = threading.Event()

        def stop() -> None:
            expired.set()
            process.kill()

        timer = threading.Timer(self._timeout_s, stop)
        timer.start()
        try:
            while True:
                data = process.stdout.read(READ_FRAMES * frame_bytes)
                count = len(data) // frame_bytes
                if count == 0:
                    break
                frames = np.frombuffer(data[: count * frame_bytes], np.uint8)
                frames = frames.reshape(count, SIDE, SIDE).astype(np.int16)
                if previous is None:
                    motion.append(0.0)
                    spread.append(0.0)
                    stack = frames
                else:
                    stack = np.concatenate([previous[None], frames])
                change = np.abs(np.diff(stack, axis=0))
                motion.extend(change.mean(axis=(1, 2)).tolist())
                spread.extend((change > CHANGED_LEVELS).mean(axis=(1, 2)).tolist())
                previous = frames[-1]
            process.wait()
        finally:
            timer.cancel()
            process.stdout.close()
            if process.poll() is None:
                process.kill()
                process.wait()
        if expired.is_set():
            raise ScanError(f"ffmpeg did not finish the video pass in {self._timeout_s:g} s")
        if process.returncode != 0:
            log.seek(0)
            reason = _tail(log.read().decode("utf-8", errors="replace"))
            raise ScanError(
                f"ffmpeg failed reading the video (exit {process.returncode}): {reason}"
            )
        return motion, spread

    def audio_pass(
        self,
        path: Path,
        silence_db: float,
        silence_s: float,
        duration: float,
        highpass_hz: float | None = None,
    ) -> AudioProfile:
        """The first audio stream as 16 kHz mono, and the silences `silencedetect` finds. A
        highpass, when asked for, sits ahead of both the samples and the detector."""
        argv = [self._program, "-nostdin", "-nostats", "-v", "info", "-i", str(path), "-vn"]
        argv += ["-map", "0:a:0", "-ac", "1", "-ar", str(AUDIO_RATE)]
        chain = f"silencedetect=noise={silence_db:g}dB:d={silence_s:g}"
        if highpass_hz:
            chain = f"highpass=f={highpass_hz:g},{chain}"
        argv += ["-af", chain]
        argv += ["-f", "f32le", "-"]
        LOG.debug("audio pass: %s", argv)
        try:
            done = run_tool(argv, self._timeout_s)
        except ToolError as error:
            reason = _tail(error.stderr) if error.kind == "exit" else str(error)
            raise ScanError(f"ffmpeg failed reading the sound: {reason}") from error
        text = done.stderr_text
        samples = np.frombuffer(done.stdout[: len(done.stdout) // 4 * 4], np.float32)
        return AudioProfile(samples, parse_silences(text, duration))

    def contact_sheet(self, path: Path, start: float, end: float, out: Path) -> None:
        """Six frames across the window, side by side, in a new JPEG that must not exist."""
        length = max(end - start, 0.1)
        chain = (
            f"fps={SHEET_FRAMES / length:.6g},"
            f"scale={SHEET_SIDE}:{SHEET_SIDE}:force_original_aspect_ratio=decrease,"
            f"tile={SHEET_FRAMES}x1:padding=2:color=black"
        )
        argv = [self._program, "-nostdin", "-v", "error", "-n", "-ss", f"{start:.3f}"]
        argv += ["-t", f"{length:.3f}", "-i", str(path), "-an", "-map_metadata", "-1"]
        argv += ["-vf", chain, "-frames:v", "1", "-q:v", "4", str(out)]
        try:
            done = run_tool(argv, SHEET_TIMEOUT_S)
        except ToolError as error:
            reason = _tail(error.stderr) if error.kind == "exit" else str(error)
            raise ScanError(f"no contact sheet {out.name}: {reason}") from error
        if not out.is_file():
            raise ScanError(f"no contact sheet {out.name}: {_tail(done.stderr_text)}")
