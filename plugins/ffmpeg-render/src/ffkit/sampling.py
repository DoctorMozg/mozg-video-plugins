"""Reads a few frames of a file through ffmpeg, as small raw RGB pictures, and the signal
statistics of chosen frames. All the colour maths is elsewhere; this is only the ffmpeg side."""

from __future__ import annotations

import logging
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ffkit.colour import Rgb
from ffkit.errors import FfkitError
from ffkit.graph import DEFAULT_MATRIX, MATRICES
from ffkit.mediarun import ToolError, run_tool
from ffkit.probe import MediaFacts

LOG = logging.getLogger(__name__)

SAMPLE_TIMEOUT_S = 300.0
# The size frames are cut down to: enough pixels for statistics, few enough for pure Python.
SAMPLE_SIZE = (96, 54)
_STAT = re.compile(r"lavfi\.signalstats\.(?P<key>BRNG|SATAVG)=(?P<value>[-\d.eE+]+)")
_LUMA = re.compile(r"lavfi\.signalstats\.(?P<key>YMIN|YMAX)=(?P<value>[-\d.eE+]+)")
_FRAME = re.compile(r"^frame:(\d+)\s", re.MULTILINE)


@dataclass(frozen=True)
class FrameSignal:
    """What `signalstats` says of one frame: the share of pixels outside broadcast range (as a
    percentage) and the average chroma saturation."""

    brng_pct: float
    satavg: float


def rgb_pixels(data: bytes) -> list[Rgb]:
    return [
        (data[i] / 255, data[i + 1] / 255, data[i + 2] / 255) for i in range(0, len(data) - 2, 3)
    ]


def _source_scale(facts: MediaFacts) -> str:
    matrix = MATRICES.get(facts.color_space or "", DEFAULT_MATRIX)
    full = facts.color_range in ("pc", "jpeg") or (facts.pix_fmt or "").startswith("yuvj")
    return f"in_color_matrix={matrix}:in_range={'pc' if full else 'tv'}"


class FrameSampler:
    """Cuts small RGB frames out of files with ffmpeg."""

    def __init__(self, program: str | None = None) -> None:
        self._program = program or shutil.which("ffmpeg")

    def _run(self, argv: list[str], what: str) -> bytes:
        if self._program is None:
            raise FfkitError("ffmpeg is not on the PATH of this run")
        command = [self._program, "-nostdin", "-hide_banner", "-v", "error", *argv]
        LOG.debug("sampling: %s", " ".join(command))
        try:
            return run_tool(command, SAMPLE_TIMEOUT_S).stdout
        except ToolError as error:
            raise FfkitError(f"ffmpeg cannot sample {what}: {error}") from error

    def take_frames(
        self, facts: MediaFacts, start_s: float, length_s: float, count: int
    ) -> list[list[Rgb]]:
        """`count` frames spread evenly over `length_s` seconds from `start_s`, each as pixels
        in 0..1 with the gamma of the file, decoded with the file's own matrix and range."""
        if count < 1 or length_s <= 0:
            raise ValueError(f"sampling needs a frame and a stretch, got {count} and {length_s}")
        width, height = SAMPLE_SIZE
        size = f"scale={width}:{height}:{_source_scale(facts)}:out_range=pc:flags=area"
        frames = []
        for step in range(count):
            moment = 0.0 if facts.is_image else start_s + length_s * (step + 0.5) / count
            data = self._run(
                [
                    "-ss",
                    f"{moment:.6f}",
                    "-i",
                    str(facts.path),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"{size},format=rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ],
                f"{facts.path.name} at {moment:.2f} s",
            )
            if len(data) != width * height * 3:
                raise FfkitError(f"{facts.path.name} gave no picture at {moment:.2f} s")
            frames.append(rgb_pixels(data))
        return frames

    def take_run(self, path: Path, start_s: float, count: int, fps: float, side: int) -> bytes:
        """Up to `count` consecutive frames at `fps` from `start_s`, each squashed to `side` by
        `side` pixels (the aspect does not matter to the statistics), as raw bgr24."""
        return self._run(
            [
                *("-ss", f"{max(start_s, 0.0):.6f}", "-i", str(path)),
                *("-vf", f"fps={fps:g},scale={side}:{side}:flags=area"),
                *("-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"),
            ],
            f"{path.name} at {start_s:.2f} s",
        )

    @staticmethod
    def _select(numbers: Sequence[int]) -> str:
        return "select='" + "+".join(f"eq(n\\,{each})" for each in numbers) + "'"

    def output_frames(self, path: Path, numbers: Sequence[int]) -> dict[int, list[Rgb]]:
        """The frames of a rendered file (bt709 limited range) by frame number."""
        wanted = sorted(set(numbers))
        width, height = SAMPLE_SIZE
        size = f"scale={width}:{height}:in_color_matrix=bt709:in_range=tv:out_range=pc:flags=area"
        data = self._run(
            [
                "-i",
                str(path),
                "-vf",
                f"{self._select(wanted)},{size},format=rgb24",
                "-fps_mode",
                "passthrough",
                "-f",
                "rawvideo",
                "-",
            ],
            path.name,
        )
        each = width * height * 3
        if len(data) != each * len(wanted):
            raise FfkitError(
                f"{path.name} gave {len(data) // each} of the {len(wanted)} frames asked for"
            )
        return {n: rgb_pixels(data[i * each : (i + 1) * each]) for i, n in enumerate(wanted)}

    def source_brng(self, path: Path, moments_s: Sequence[float]) -> float:
        """The mean share (percent) of pixels outside broadcast range in frames of a source file."""
        shares = []
        for moment in moments_s:
            text = self._run(
                [
                    *("-ss", f"{max(moment, 0.0):.6f}", "-i", str(path), "-frames:v", "1"),
                    *("-vf", "signalstats=stat=brng,metadata=print:file=-", "-f", "null", "-"),
                ],
                f"{path.name} at {moment:.2f} s",
            ).decode(errors="replace")
            found = re.search(r"lavfi\.signalstats\.BRNG=(?P<value>[-\d.eE+]+)", text)
            if found is None:
                raise FfkitError(f"{path.name} gave no range statistics at {moment:.2f} s")
            shares.append(float(found["value"]) * 100)
        return sum(shares) / len(shares)

    def first_frame_luma_range(self, path: Path) -> int:
        """YMAX minus YMIN of the first frame of a file, in 8-bit luma steps."""
        text = self._run(
            [
                *("-i", str(path)),
                *("-vf", "select=eq(n\\,0),signalstats,metadata=print:file=-"),
                *("-frames:v", "1", "-f", "null", "-"),
            ],
            f"{path.name} at its first frame",
        ).decode(errors="replace")
        values = {m["key"]: float(m["value"]) for m in _LUMA.finditer(text)}
        if {"YMIN", "YMAX"} - values.keys():
            raise FfkitError(f"{path.name} gave no luma statistics for its first frame")
        return round(values["YMAX"] - values["YMIN"])

    def output_signals(self, path: Path, numbers: Sequence[int]) -> dict[int, FrameSignal]:
        """`signalstats` of full-size frames of a rendered file by frame number."""
        wanted = sorted(set(numbers))
        graph = f"{self._select(wanted)},signalstats=stat=brng,metadata=print:file=-"
        text = self._run(
            ["-i", str(path), "-vf", graph, "-fps_mode", "passthrough", "-f", "null", "-"],
            path.name,
        ).decode(errors="replace")
        records = [
            chunk
            for chunk in re.split(r"(?=^frame:\d+\s)", text, flags=re.MULTILINE)
            if chunk.strip()
        ]
        found: dict[int, FrameSignal] = {}
        for number, chunk in zip(wanted, records, strict=False):
            values = {m["key"]: float(m["value"]) for m in _STAT.finditer(chunk)}
            if {"BRNG", "SATAVG"} <= values.keys():
                # signalstats states BRNG as a fraction of the pixels.
                found[number] = FrameSignal(values["BRNG"] * 100, values["SATAVG"])
        if len(found) != len(wanted):
            raise FfkitError(
                f"signalstats gave {len(found)} of {len(wanted)} frames of {path.name}"
            )
        return found
