"""Helpers shared by the ffkit tests: manifest builders, a prober that needs no files, and tiny
real clips for the tests that run ffmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any, cast

import pytest
from ffkit.errors import ProbeError
from ffkit.manifest import Manifest
from ffkit.probe import MediaFacts

requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are needed to run the real programs",
)

requires_chrome = pytest.mark.skipif(
    not any(
        shutil.which(name)
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    )
    and not os.environ.get("FFKIT_CHROME"),
    reason="Chrome or Chromium is needed to render graphics pages",
)

Document = dict[str, Any]
Write = Callable[[Document], Manifest]


def facts(
    path: str | Path,
    *,
    seconds: float = 4.0,
    audio: bool = True,
    size: tuple[int, int] = (64, 36),
    **fields: object,
) -> MediaFacts:
    base = MediaFacts(
        path=Path(path),
        duration_s=seconds,
        is_image=False,
        video_codec="h264",
        width=size[0],
        height=size[1],
        fps=Fraction(24),
        pix_fmt="yuv420p",
        audio_codec="aac" if audio else None,
        sample_rate=48000 if audio else None,
        channels=2 if audio else None,
    )
    return replace(base, **cast("dict[str, Any]", fields))


class FakeProber:
    """Answers from a table; a path it does not know is a missing file."""

    def __init__(self, *known: MediaFacts) -> None:
        self.table = {each.path: each for each in known}

    def probe(self, path: Path) -> MediaFacts:
        if path not in self.table:
            raise ProbeError(f"the file is not there: {path}")
        return self.table[path]


def shot(shot_id: str, order: int, **fields: object) -> Document:
    entry: Document = {
        "shot_id": shot_id,
        "scene_id": fields.pop("scene_id", "sc1"),
        "order": order,
        "origin": "generated",
        "status": "ok",
        "planned_s": 1,
        "file": f"/media/{shot_id}.mp4",
        "audio_content": "sync_sfx",
    }
    entry.update(fields)
    return entry


def document(
    shots: list[Document], stems: list[Document] | None = None, /, **project: object
) -> Document:
    block: Document = {"timeline_fps": 24, "width": 64, "height": 36}
    block.update(project)
    found: Document = {
        "contract_version": "1.5.0",
        "manifest_id": "test-manifest",
        "created_at": "2026-01-01T00:00:00Z",
        "project": block,
        "shots": shots,
    }
    if stems is not None:
        found["stems"] = stems
    return found


def stem(stem_id: str, **fields: object) -> Document:
    entry: Document = {
        "stem_id": stem_id,
        "kind": "music",
        "status": "ok",
        "file": f"/media/{stem_id}.wav",
    }
    entry.update(fields)
    return entry


def make_clip(
    path: Path,
    *,
    frames: int = 48,
    size: tuple[int, int] = (64, 36),
    tone: float | None = 440.0,
    rate: int = 24,
    extra: tuple[str, ...] = (),
    pattern: str = "testsrc2",
    pattern_args: str = "",
) -> Path:
    """A tiny clip of the testsrc2 picture, with a sine for sound when `tone` is given."""
    seconds = frames / rate
    source = f"{pattern}=size={size[0]}x{size[1]}:rate={rate}" + (
        f":{pattern_args}" if pattern_args else ""
    )
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    command += ["-f", "lavfi", "-i", source]
    if tone is not None:
        command += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={tone}:sample_rate=48000:duration={seconds}",
        ]
    command += ["-frames:v", str(frames), "-c:v", "libx264", "-pix_fmt", "yuv420p", *extra]
    command += ["-c:a", "aac", "-ac", "2"] if tone is not None else ["-an"]
    command.append(str(path))
    subprocess.run(command, check=True, timeout=60)
    return path


def make_wav(path: Path, *, seconds: float = 3.0, tone: float = 220.0, volume: float = 0.5) -> Path:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i"]
    command += [
        f"sine=frequency={tone}:sample_rate=48000:duration={seconds}",
        "-af",
        f"volume={volume}",
    ]
    subprocess.run([*command, str(path)], check=True, timeout=60)
    return path
