"""ffprobe readings, drawn frames and tiny real clips for the dvr-testmedia tests.

The readers here are written apart from the code under test, so a clip is judged by a second
opinion and not by the module that made it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit.frame_match import frame_filter
from dvrkit.testmedia_kinds import ClipPlan, Scale, kind_named, plan_clip
from dvrkit.testmedia_recipe import (
    DEFAULT_FONTS,
    CardLayout,
    FontPaths,
    background_source,
    bar_source,
    build_command,
    escape_option,
    ffmpeg_timeout,
    plan_layout,
    truncate_clip,
    video_graph,
)

PROGRAM_TIMEOUT_S = 120


@contextmanager
def sealed_folder(path: Path) -> Iterator[Path]:
    """A new folder nobody can write into until the block ends; it is writable again after."""
    path.mkdir()
    path.chmod(0o500)
    try:
        yield path
    finally:
        path.chmod(0o700)


def leftovers(folder: Path) -> list[str]:
    """What a folder holds, by name, so a test sees a stray staging file at once."""
    return sorted(path.name for path in folder.iterdir())


requires_render = pytest.mark.skipif(
    shutil.which("ffmpeg") is None
    or shutil.which("ffprobe") is None
    or not DEFAULT_FONTS.bold.is_file()
    or not DEFAULT_FONTS.regular.is_file(),
    reason="ffmpeg, ffprobe and the DejaVu Sans fonts are needed to render the cards",
)
TASK_KINDS = (
    "plain-24n1",
    "aac-32k-mono",
    "aac-44k-stereo",
    "silent",
    "drift",
    "odd-size",
    "hevc-10bit",
    "aigc-tag",
    "audio-long",
    "audio-short",
    "footage-like",
    "damaged",
)
# (rate, channels, audio length minus picture length) of each kind; None is a silent file.
AUDIO_CLAIMS = {
    "plain-24n1": (48000, 2, 0.0),
    "aac-32k-mono": (32000, 1, 0.0),
    "aac-44k-stereo": (44100, 2, 0.0),
    "silent": None,
    "drift": (48000, 2, 0.0),
    "odd-size": (48000, 2, 0.0),
    "hevc-10bit": (48000, 2, 0.0),
    "aigc-tag": (48000, 2, 0.0),
    "audio-long": (48000, 2, 0.199),
    "audio-short": (48000, 2, -0.087),
    "footage-like": (48000, 2, 0.0),
    "damaged": (48000, 2, 0.0),
}
# Strings that break a filter graph when they are pasted into it as they are.
HOSTILE_TEXTS = (
    "a:b",
    "it's",
    "100%",
    "%{n}",
    "%{pts}",
    "back\\slash",
    "a,b;c",
    "[x]",
    "x=y",
    "mix: it's 100% \\ done, ok; [1]=2",
    "'",
    "\\",
    ":",
    "''",
    "\\\\",
    "a\\'b",
    "\\:",
    "':'",
    "x\\",
    "\\x",
    "ünïcödé Привет",
    "a b  c",
    '"quoted"',
    "@#$&*()_+-~`|<>?/",
    "{}",
)


def plan_of(name: str, scale: Scale = Scale.FULL, seconds: float | None = None) -> ClipPlan:
    return plan_clip(kind_named(name), scale, seconds)


def values_after(command: list[str], flag: str) -> list[str]:
    """Every word that follows `flag`, one per occurrence."""
    return [command[index + 1] for index, word in enumerate(command) if word == flag]


@dataclass(frozen=True)
class Probed:
    """What ffprobe says about a clip, with every frame decoded and counted."""

    returncode: int
    stderr: str
    video: dict[str, Any]
    audio: dict[str, Any] | None
    tags: dict[str, str]

    @property
    def audio_offset_s(self) -> float:
        """Audio length minus picture length, as the container states them."""
        assert self.audio is not None
        return float(self.audio["duration"]) - float(self.video["duration"])


def probe_clip(path: Path) -> Probed:
    command = ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format"]
    command += ["-of", "json", str(path)]
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=PROGRAM_TIMEOUT_S,
        check=False,
        cwd=path.parent,
    )
    document = json.loads(done.stdout)
    streams = document["streams"]
    videos = [stream for stream in streams if stream["codec_type"] == "video"]
    audios = [stream for stream in streams if stream["codec_type"] == "audio"]
    return Probed(
        returncode=done.returncode,
        stderr=done.stderr,
        video=videos[0],
        audio=audios[0] if audios else None,
        tags=document["format"].get("tags", {}),
    )


def render_clip(plan: ClipPlan, output: Path, fonts: FontPaths = DEFAULT_FONTS) -> Path:
    """Runs the recipe the way the maker does; relative output names land in the clip's folder."""
    assert output.is_absolute()
    done = subprocess.run(
        build_command(plan, output, fonts),
        capture_output=True,
        text=True,
        timeout=ffmpeg_timeout(plan),
        check=False,
        cwd=output.parent,
    )
    assert done.returncode == 0, done.stderr
    assert output.is_file()
    if plan.kind.truncated:
        truncate_clip(output)
    return output


class ClipShelf:
    """Makes each clip once; a test module shares one shelf so the renders are paid for once."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._made: dict[tuple[str, Scale, float | None], Path] = {}

    def clip(self, name: str, scale: Scale = Scale.SMALL, seconds: float | None = None) -> Path:
        key = (name, scale, seconds)
        if key not in self._made:
            stem = f"{name}-{scale.value}-{'default' if seconds is None else seconds}"
            plan = plan_clip(kind_named(name), scale, seconds)
            self._made[key] = render_clip(plan, self.folder / f"{stem}.mp4")
        return self._made[key]


def _gray(raw: bytes, size: tuple[int, int]) -> np.ndarray:
    width, height = size
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width).astype(int)


def gray_frames(path: Path, indices: list[int], size: tuple[int, int]) -> np.ndarray:
    """The chosen frames as grey levels, shaped (frames, height, width)."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path)]
    command += ["-vf", f"{frame_filter(indices)},format=gray", "-f", "rawvideo", "-"]
    done = subprocess.run(
        command, capture_output=True, timeout=PROGRAM_TIMEOUT_S, check=True, cwd=path.parent
    )
    return _gray(done.stdout, size)


def card_frames(
    plan: ClipPlan,
    layout: CardLayout,
    folder: Path,
    count: int = 1,
    fonts: FontPaths = DEFAULT_FONTS,
) -> np.ndarray:
    """The first `count` frames of the card alone, no sound and no encoding in between."""
    return run_card_graph(plan, layout, video_graph(plan, layout, fonts), folder, count)


def run_card_graph(
    plan: ClipPlan, layout: CardLayout, graph: str, folder: Path, count: int = 1
) -> np.ndarray:
    """Like `card_frames` with the graph given, so a test can feed a variant of it."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", background_source(plan)]
    command += ["-f", "lavfi", "-i", bar_source(plan, layout)]
    command += ["-filter_complex", graph]
    command += ["-map", "[v]", "-frames:v", str(count), "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    done = subprocess.run(
        command, capture_output=True, timeout=PROGRAM_TIMEOUT_S, check=False, cwd=folder
    )
    assert done.returncode == 0, done.stderr.decode(errors="replace")
    return _gray(done.stdout, plan.size)


def integrated_lufs(path: Path) -> float:
    """Integrated loudness of the first audio stream, as ffmpeg's ebur128 filter measures it."""
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0"]
    command += ["-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"]
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=PROGRAM_TIMEOUT_S,
        check=False,
        cwd=path.parent,
    )
    found = re.search(r"I:\s+(-?[0-9.]+)\s+LUFS", done.stderr.rpartition("Summary:")[2])
    assert found is not None, done.stderr
    return float(found.group(1))


def drawn_md5(text_option: str, folder: Path, fonts: FontPaths = DEFAULT_FONTS) -> str:
    """MD5 of one frame with `text=...` or `textfile=...` drawn on it; compare two of them."""
    font = escape_option(str(fonts.regular))
    drawing = f"drawtext=fontfile={font}:{text_option}:expansion=none:fontsize=24"
    drawing += ":fontcolor=white:x=8:y=16"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i"]
    command += ["color=c=0x202830:s=320x64:r=1:d=1", "-vf", drawing, "-frames:v", "1"]
    command += ["-f", "md5", "-"]
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=PROGRAM_TIMEOUT_S,
        check=False,
        cwd=folder,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


class BoxShelf:
    """Where the text of each kind lands, measured once per kind and scale."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._boxes: dict[tuple[str, Scale], tuple[float, float, float, float]] = {}

    def box(self, name: str, scale: Scale) -> tuple[float, float, float, float]:
        if (name, scale) not in self._boxes:
            plan = plan_clip(kind_named(name), scale)
            layout = plan_layout(plan)
            # The camera kind sways, so its text is followed for a second to catch the extremes.
            count = 30 if plan.kind.handheld and scale is Scale.SMALL else 1
            with_text = card_frames(plan, layout, self.folder, count)
            bare = card_frames(plan, replace(layout, lines=()), self.folder, count)
            self._boxes[(name, scale)] = changed_box(with_text, bare)
        return self._boxes[(name, scale)]


def changed_box(with_text: np.ndarray, bare: np.ndarray) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) of everything that differs, as fractions of the frame."""
    _, height, width = with_text.shape
    rows, columns = np.nonzero((with_text != bare).any(axis=0))
    return (
        float(columns.min()) / width,
        float(rows.min()) / height,
        float(columns.max() + 1) / width,
        float(rows.max() + 1) / height,
    )
