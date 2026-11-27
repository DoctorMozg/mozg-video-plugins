"""The cheap picture measures taken before the judge looks: exposure, blur, a warm-pixel share and
a hash, from frames sampled twice a second (a still whole) by two ffmpeg calls."""

from __future__ import annotations

import logging
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.estimate_render import JsonObject
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.frame_hash import dhash, mean_picture
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

SAMPLE_STEP_S = 0.5
# One width for every file, so a blur read in pixels means the same on a still and a take.
STATS_WIDTH = 640
RASTER_WIDTH, RASTER_HEIGHT = 64, 36
# UNTESTED: a warm pixel has red as its largest channel, green at least blue (hue 0 to 60
# degrees), red over a fourth of full scale and a chroma of 48 or more, so grey is never warm.
WARM_MIN_RED = 64
WARM_MIN_CHROMA = 48
_FULL = 255
_KEYS = frozenset({"YAVG", "YLOW", "YHIGH", "blur"})
# The metadata filter logs `frame:0 pts:0 pts_time:0`, then `lavfi.signalstats.YAVG=120.842`
# and `lavfi.blur=4.38` among the frame's other keys.
_FRAME = re.compile(r"\bframe:\d+\s+pts:")
_VALUE = re.compile(r"\blavfi\.(?:signalstats\.)?(YAVG|YLOW|YHIGH|blur)=(\S+)")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_BLUR = "blur"
_NO_EDGE = frozenset({"nan", "-nan"})
_RASTER_NAME = "raster.rgb"


class PrefilterError(FalError):
    """ffmpeg could not measure the file, or gave something that is no measure."""


@dataclass(frozen=True)
class PrefilterValues:
    """Means over the sampled frames (luma 0 to 1, blur 0 for sharp, warm share 0 to 1), and the
    brightest frame's luma and the widest spread of grey in a frame, which tell black or flat."""

    frames: int
    exposure: float
    brightest: float
    widest_spread: float
    blur: float
    warm_share: float
    hash: str

    def as_document(self) -> JsonObject:
        """The fields the metrics file and the ledger keep; the brightest and widest stay out."""
        return {
            "exposure": self.exposure,
            "blur": self.blur,
            "warm_share": self.warm_share,
            "hash": self.hash,
        }


def _sampled() -> str:
    # The first frame, then the first frame half a second or more after the last one taken.
    return f"select='isnan(prev_selected_t)+gte(t-prev_selected_t\\,{SAMPLE_STEP_S - 0.001})'"


def _run(runner: ProcessRunner, file: Path, chain: str, target: str, form: str) -> str:
    command = [
        FFMPEG,
        *["-nostdin", "-nostats", "-v", "info", "-protocol_whitelist", "file"],
        *["-i", str(file), "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", chain],
        *["-fps_mode", "passthrough", "-f", form, "-y", target],
    ]
    done = runner.run(command, SCAN_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise PrefilterError(f"ffmpeg could not measure {quoted(file.name)}: {reason}")
    return done.stderr


def frame_stats(file: Path, runner: ProcessRunner) -> list[dict[str, float | None]]:
    """YAVG, YLOW, YHIGH (full range) and blur of each sampled frame, in the order shown.

    A frame with no edge at all has no blur to read, and ffmpeg logs it as `nan`: None here.
    """
    chain = ",".join(
        [
            _sampled(),
            f"scale={STATS_WIDTH}:-2:out_range=full",
            "format=gray",
            "signalstats",
            "blurdetect",
            "metadata=mode=print",
        ]
    )
    frames: list[dict[str, float | None]] = []
    for line in _run(runner, file, chain, "-", "null").splitlines():
        if _FRAME.search(line):
            frames.append({})
            continue
        match = _VALUE.search(line)
        if match is None or not frames:
            continue
        key, text = match[1], match[2]
        if key == _BLUR and text in _NO_EDGE:
            frames[-1][key] = None
        elif _NUMBER.fullmatch(text):
            frames[-1][key] = float(text)
        else:
            raise PrefilterError(f"ffmpeg gave {key} as {quoted(text)}")
    if not frames or any(set(frame) != _KEYS for frame in frames):
        raise PrefilterError(f"ffmpeg measured no whole frame of {quoted(file.name)}")
    return frames


def frame_rasters(file: Path, runner: ProcessRunner) -> list[bytes]:
    """Each sampled frame shrunk to 64x36 RGB, the mean of the pixels it covers."""
    size = RASTER_WIDTH * RASTER_HEIGHT * 3
    chain = f"{_sampled()},scale={RASTER_WIDTH}:{RASTER_HEIGHT}:flags=area,format=rgb24"
    with tempfile.TemporaryDirectory(prefix="falkit-prefilter-") as folder:
        target = Path(folder) / _RASTER_NAME
        _run(runner, file, chain, str(target), "rawvideo")
        data = target.read_bytes() if target.is_file() else b""
    if not data or len(data) % size:
        raise PrefilterError(f"ffmpeg wrote {len(data)} bytes, which is no whole number of frames")
    return [data[start : start + size] for start in range(0, len(data), size)]


def is_warm(red: int, green: int, blue: int) -> bool:
    return red >= max(green, WARM_MIN_RED) and green >= blue and red - blue >= WARM_MIN_CHROMA


def warm_share(rasters: Sequence[bytes]) -> float:
    """The share of warm pixels over every pixel of the rasters; display only."""
    warm = total = 0
    for raster in rasters:
        for place in range(0, len(raster), 3):
            warm += is_warm(raster[place], raster[place + 1], raster[place + 2])
            total += 1
    return warm / total if total else 0.0


def grey_of(raster: bytes) -> bytes:
    """BT.601 luma of each RGB pixel, which is what a grey picture shows."""
    return bytes(
        (299 * raster[place] + 587 * raster[place + 1] + 114 * raster[place + 2] + 500) // 1000
        for place in range(0, len(raster), 3)
    )


def _luma(frame: dict[str, float | None], key: str) -> float:
    value = frame[key]
    if value is None:
        raise PrefilterError(f"ffmpeg gave no {key}")
    return value


def measure_prefilter(file: Path, runner: ProcessRunner) -> PrefilterValues:
    """The prefilter's values of a still or a take; the hash is of its frames' mean grey picture."""
    if not isinstance(file, Path) or not file.is_file():
        raise ValueError(f"file must be a file, got {quoted(file)}")
    stats = frame_stats(file, runner)
    rasters = frame_rasters(file, runner)
    greys = [grey_of(raster) for raster in rasters]
    blurs = [value for frame in stats if (value := frame[_BLUR]) is not None]
    lumas = [_luma(frame, "YAVG") for frame in stats]
    spreads = [_luma(frame, "YHIGH") - _luma(frame, "YLOW") for frame in stats]
    found = PrefilterValues(
        frames=len(stats),
        exposure=round(fmean(lumas) / _FULL, 4),
        brightest=round(max(lumas) / _FULL, 4),
        widest_spread=round(max(spreads) / _FULL, 4),
        # An edgeless picture reads 0 here; its spread of near 0 is what tells it apart.
        blur=round(fmean(blurs), 3) if blurs else 0.0,
        warm_share=round(warm_share(rasters), 4),
        hash=dhash(mean_picture(greys), RASTER_WIDTH, RASTER_HEIGHT),
    )
    LOG.info("prefilter of %s: %s", file.name, found)
    return found
