"""Frames and clips for the scan tests: tiny rasters for the detectors, real files for ffmpeg."""

from __future__ import annotations

import atexit
import random
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from falkit.fetch_process import ProcessResult
from falkit.judge_raster import Frame
from falkit.motion_thresholds import MotionThresholds, shipped_thresholds

TINY = 64
WIDE, HIGH = 160, 90
RATE = 24


def ramp(drift: int = 0) -> bytes:
    """One shot as a tiny raster; a larger drift is the same shot a little later."""
    return bytes(min(255, step * 4 + drift) for step in range(TINY))


def inverse(drift: int = 0) -> bytes:
    """Another shot, about 127 grey levels away from `ramp`."""
    return bytes(255 - level for level in ramp(drift))


def solid(level: int) -> bytes:
    return bytes([level]) * TINY


def noise(seed: int) -> bytes:
    """A garbled frame: pixels of no picture at all."""
    generator = random.Random(seed)
    return bytes(generator.randrange(256) for _ in range(TINY))


def timed(pictures: Sequence[bytes], rate: float = RATE) -> list[Frame]:
    """Frames of the pictures at an even rate, numbered from 1, the first at 0 s."""
    return [Frame(place + 1, round(place / rate, 6), each) for place, each in enumerate(pictures)]


def at_times(pictures: Sequence[bytes], seconds: Sequence[float]) -> list[Frame]:
    """Frames of the pictures at the given times, for a take that is not at an even rate."""
    return [
        Frame(place + 1, when, each)
        for place, (each, when) in enumerate(zip(pictures, seconds, strict=True))
    ]


def shot(length: int, start: int = 0, *, picture: Callable[[int], bytes] = ramp) -> list[bytes]:
    """`length` frames of a calm shot that drifts by one grey level a frame."""
    return [picture(start + place) for place in range(length)]


def limits(**changes: float) -> MotionThresholds:
    """The shipped thresholds with some replaced, as a test that bends one rule wants them."""
    return replace(shipped_thresholds(), **changes)  # type: ignore[arg-type]


def _scene(kind: str, step: int) -> bytes:
    """One frame of a real-size shot: a ramp across or down, a bar moving a pixel a frame."""
    rows = []
    for y in range(HIGH):
        row = bytearray(
            (x * 255 // WIDE if kind == "across" else y * 255 // HIGH) for x in range(WIDE)
        )
        for x in range(10 + step, 20 + step):
            if x < WIDE:
                row[x] = 255 if row[x] < 128 else 0
        rows.append(bytes(row))
    return b"".join(rows)


def scenes(kind: str, length: int, start: int = 0) -> list[bytes]:
    return [_scene(kind, start + place) for place in range(length)]


def dark(length: int, level: int = 8) -> list[bytes]:
    return [bytes([level]) * (WIDE * HIGH)] * length


def garbled(length: int) -> list[bytes]:
    return [
        bytes(random.Random(place).randrange(256) for _ in range(WIDE * HIGH))
        for place in range(length)
    ]


def white(length: int) -> list[bytes]:
    return [bytes([255]) * (WIDE * HIGH)] * length


def held(picture: bytes, length: int) -> list[bytes]:
    """The same picture again and again, which an encoder repeats exactly."""
    return [picture] * length


def encode(
    path: Path, pictures: Sequence[bytes], *, rate: float = RATE, extra: Sequence[str] = ()
) -> Path:
    """Writes the frames as an H.264 file at high quality, so that what differs stays different."""
    command = [
        *["ffmpeg", "-nostdin", "-v", "error", "-y"],
        *["-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{WIDE}x{HIGH}", "-r", str(rate), "-i", "-"],
        *["-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", *extra, str(path)],
    ]
    done = subprocess.run(command, input=b"".join(pictures), capture_output=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"ffmpeg could not make {path.name}: {done.stderr.decode()}")
    return path


def showinfo(*times: str) -> str:
    """What the showinfo filter logs, among the lines ffmpeg writes about anything else."""
    lines = ["Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'take.mp4':"]
    for number, when in enumerate(times):
        lines.append(
            f"[Parsed_showinfo_2 @ 0x55d0c] n:{number:>4} pts:{number * 512:>6} "
            f"pts_time:{when}  duration:512 fmt:gray"
        )
    return "\n".join(lines)


class PaintingRunner:
    """A runner that writes the raster ffmpeg is asked for and reports the given log."""

    def __init__(
        self,
        data: bytes | None = b"",
        stderr: str = "",
        returncode: int = 0,
    ) -> None:
        self.calls: list[tuple[tuple[str, ...], float]] = []
        self._data = data
        self._result = ProcessResult(returncode, "", stderr)

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        if self._data is not None:
            Path(args[-1]).write_bytes(self._data)
        return self._result


def painting(pictures: Sequence[bytes], rate: float = RATE) -> PaintingRunner:
    """A runner that hands over the pictures as the decoded frames of a take at an even rate."""
    times = [str(place / rate) for place in range(len(pictures))]
    return PaintingRunner(b"".join(pictures), showinfo(*times))


@dataclass(frozen=True)
class Clips:
    """Real files of known content, made once for the whole test run; tests only read them."""

    folder: Path
    calm: Path
    cut: Path
    flash: Path
    black: Path
    freeze: Path
    dark_start: Path
    garbled_start: Path
    uneven: Path
    one_frame: Path
    two_frames: Path


@lru_cache(maxsize=1)
def clips() -> Clips:
    root = Path(tempfile.mkdtemp(prefix="fal-scan-clips-"))
    atexit.register(shutil.rmtree, root, True)
    across, down = scenes("across", 60), scenes("down", 60)
    uneven_times = "setpts='if(lt(N,24),N/24/TB,(24+(N-24)*2)/24/TB)'"
    return Clips(
        folder=root,
        calm=encode(root / "calm.mp4", across[:48]),
        cut=encode(root / "cut.mp4", [*across[:30], *down[:30]]),
        flash=encode(root / "flash.mp4", [*across[:30], *white(1), *across[31:60]]),
        black=encode(root / "black.mp4", [*across[:30], *dark(4, 0), *across[34:60]]),
        freeze=encode(root / "freeze.mp4", [*across[:24], *held(across[24], 16), *across[41:60]]),
        dark_start=encode(root / "dark_start.mp4", [*dark(8), *across[8:48]]),
        garbled_start=encode(root / "garbled_start.mp4", [*garbled(8), *across[8:48]]),
        uneven=encode(
            root / "uneven.mp4", across[:48], extra=["-vf", uneven_times, "-fps_mode", "vfr"]
        ),
        one_frame=encode(root / "one.mp4", across[:1]),
        two_frames=encode(root / "two.mp4", [across[0], down[0]]),
    )
