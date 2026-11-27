"""Clips, cut points and file facts for the footage tests, to edit the kitchen example."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main
from dramakit.footage_files import FileFacts
from dramakit.subject import Subject

Json = dict[str, Any]
PutFile = Callable[[str, str], Path]
RunFootage = Callable[..., tuple[int, str, str]]


@pytest.fixture
def put_file(tmp_path: Path) -> PutFile:
    """Writes a text file of this name into the folder of the test; gives its path."""

    def put(name: str, text: str) -> Path:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        return path

    return put


@pytest.fixture
def run_footage() -> RunFootage:
    """Runs `dramakit footage` with the arguments; gives the status, the answer and the refusal."""

    def run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["footage", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def cut(shot: int, in_s: object, out_s: object) -> dict[str, object]:
    """The edit that gives a shot of the kitchen example these points; None unsets one."""
    return {f"shots[{shot}].in_s": in_s, f"shots[{shot}].out_s": out_s}


def lasting(clip: int, seconds: object) -> dict[str, object]:
    """The edit that gives a clip of the kitchen example this duration."""
    return {f"footage[{clip}].duration_s": seconds}


def looked_at(subject: Subject, problems: Mapping[str, str] | None = None) -> Subject:
    """The subject after the file system was asked: these files, by name, have these problems."""
    return replace(subject, files=FileFacts(problems or {}))


def put_clips(folder: Path, *names: str) -> Path:
    """Creates these clip files in the folder, and gives the folder."""
    for name in names:
        (folder / name).write_bytes(b"clip")
    return folder


def _rate(value: float) -> Json:
    fraction = Fraction(value).limit_denominator(1001)
    return {
        "num": fraction.numerator,
        "den": fraction.denominator,
        "text": f"{fraction.numerator}/{fraction.denominator}",
        "value": value,
    }


@dataclass(frozen=True)
class Media:
    """A file as the probe finds it; `entry` is its record in `dvr-probe --json` output."""

    path: str
    kind: str = "video"
    duration_s: float | None = 41.2
    fps: float | None = 30.0
    avg_fps: float | None = 30.0
    stream_s: float | None = None
    audio: bool = True
    tags: Mapping[str, str] = field(default_factory=dict)

    def facts(self) -> Json:
        """The facts in the keys `MediaFacts.as_dict` writes, as a run of the probe printed them."""
        has_picture = self.kind in ("video", "image")
        picture = {
            "codec": "h264",
            "profile": "High",
            "level": 40,
            "width": 1920,
            "height": 1080,
            "sample_aspect_ratio": _rate(1),
            "pix_fmt": "yuv420p",
            "bit_depth": 8,
            "r_frame_rate": None if self.fps is None else _rate(self.fps),
            "avg_frame_rate": None if self.avg_fps is None else _rate(self.avg_fps),
            "frames": 1236,
            "frames_counted": True,
            "frames_claimed": 1236,
            "duration_s": self.stream_s,
            "bit_rate": 20_000_000,
            "colour_range": "tv",
            "colour_primaries": "bt709",
            "colour_transfer": "bt709",
            "colour_space": "bt709",
            "field_order": "progressive",
            "rotation": 0,
            "start_s": 0.0,
        }
        sound = {
            "codec": "pcm_s16le",
            "profile": None,
            "sample_rate": 48000,
            "channels": 2,
            "channel_layout": "stereo",
            "bit_rate": 1_536_000,
            "duration_s": self.duration_s,
            "start_s": 0.0,
            "samples": 1_977_600,
        }
        return {
            "path": self.path,
            "kind": self.kind,
            "container": "mov,mp4,m4a,3gp,3g2,mj2",
            "duration_s": self.duration_s,
            "size_bytes": 103_000_000,
            "video": picture if has_picture else None,
            "audio": sound if self.audio else None,
            "video_streams": 1 if has_picture else 0,
            "audio_streams": 1 if self.audio else 0,
            "tags": dict(self.tags),
        }

    def entry(self) -> Json:
        return {"path": self.path, "ok": True, "facts": self.facts(), "findings": []}


def unprobed(path: str, *notes: str) -> Json:
    """The record of a file the probe could not read, with what it said about it."""
    return {
        "path": path,
        "ok": False,
        "facts": None,
        "findings": [{"level": "fail", "code": "unreadable", "message": note} for note in notes],
    }


def probe_text(*entries: Json) -> str:
    """The text `dvr-probe --json` prints for these file records."""
    return json.dumps({"tool": "dvr-probe", "files": list(entries), "skipped": []}, indent=2)


def word_json(text: str, start: float, end: float, probability: object = 0.9) -> Json:
    """A word as `dvr-transcribe` writes it; a probability of None leaves the member out."""
    word: Json = {"text": text, "start": start, "end": end}
    if probability is not None:
        word["probability"] = probability
    return word


def segment_json(start: float, end: float, text: str, *words: Json) -> Json:
    """A segment as `dvr-transcribe` writes it."""
    return {"start": start, "end": end, "text": text, "words": list(words)}
