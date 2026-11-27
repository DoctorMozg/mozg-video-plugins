"""Prepared ffprobe documents and a stand-in for subprocess.run, for tests without real media."""

from __future__ import annotations

import copy
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

from dvrkit.testmedia_facts import ClipFacts, claim_problems, parse_facts
from dvrkit.testmedia_kinds import ClipPlan, Scale, kind_named, plan_clip

Document = dict[str, Any]
# What ffprobe printed for the drifting kind: 23.9401 fps against the nominal 24.
DRIFTING_AVERAGE = "9600/401"
CLIP = "clip.mp4"


def plan_for(name: str, scale: Scale = Scale.SMALL) -> ClipPlan:
    return plan_clip(kind_named(name), scale)


def probe_document(plan: ClipPlan) -> Document:
    """What ffprobe prints for a clip that keeps every claim of the plan's kind."""
    expected = plan.expected()
    seconds = expected.frames / Fraction(expected.r_frame_rate)
    video: Document = {
        "index": 0,
        "codec_type": "video",
        "codec_name": expected.video_codec,
        "profile": expected.profile,
        "width": expected.width,
        "height": expected.height,
        "pix_fmt": expected.pix_fmt,
        "sample_aspect_ratio": "1:1",
        "r_frame_rate": expected.r_frame_rate,
        "avg_frame_rate": expected.avg_frame_rate or DRIFTING_AVERAGE,
        "duration": f"{float(seconds):.6f}",
        "nb_frames": str(expected.frames),
        "nb_read_frames": str(expected.frames if expected.decodes_fully else expected.frames // 2),
    }
    if expected.colour is not None:
        keys = ("color_range", "color_space", "color_transfer", "color_primaries")
        video.update(zip(keys, expected.colour, strict=True))
    streams = [video]
    if expected.audio is not None:
        streams.append(
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": expected.audio.codec,
                "sample_rate": str(expected.audio.rate),
                "channels": expected.audio.channels,
                "duration": f"{float(seconds) + expected.audio.offset_s:.6f}",
            }
        )
    tags = {"major_brand": "isom", "encoder": "Lavf60.16.100", **dict(expected.tags)}
    return {"streams": streams, "format": {"tags": tags}}


def text_of(document: Document) -> str:
    return json.dumps(document)


def facts_of(document: Document, name: str = CLIP) -> ClipFacts:
    return parse_facts(text_of(document), name)


def problems_of(document: Document, kind: str = "plain-24n1") -> list[str]:
    """How a document differs from the claims of `kind`; empty when it keeps them."""
    return claim_problems(facts_of(document), plan_for(kind).expected())


def with_video(document: Document, **fields: object) -> Document:
    changed = copy.deepcopy(document)
    changed["streams"][0].update(fields)
    return changed


def with_audio(document: Document, **fields: object) -> Document:
    changed = copy.deepcopy(document)
    changed["streams"][1].update(fields)
    return changed


def without_video_key(document: Document, key: str) -> Document:
    changed = copy.deepcopy(document)
    del changed["streams"][0][key]
    return changed


def without_audio_key(document: Document, key: str) -> Document:
    changed = copy.deepcopy(document)
    del changed["streams"][1][key]
    return changed


def without_audio(document: Document) -> Document:
    changed = copy.deepcopy(document)
    changed["streams"] = changed["streams"][:1]
    return changed


def with_tags(document: Document, tags: object) -> Document:
    changed = copy.deepcopy(document)
    changed["format"]["tags"] = tags
    return changed


def completed(
    argv: Sequence[str], stdout: bytes = b"", stderr: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(tuple(argv), 0, stdout, stderr)


def failed(argv: Sequence[str], stderr: str, code: int = 1) -> subprocess.CalledProcessError:
    return subprocess.CalledProcessError(code, tuple(argv), output=b"", stderr=stderr.encode())


class FakePrograms:
    """Stands in for subprocess.run: ffmpeg writes prepared bytes, ffprobe prints a document.

    Every path that reaches a program must be absolute and lie under `root`, so a test fails
    loudly when the code under test writes or reads anywhere else.
    """

    def __init__(self, root: Path, plan: ClipPlan | None = None) -> None:
        self.root = root
        self.calls: list[tuple[str, ...]] = []
        self.kwargs: list[Mapping[str, object]] = []
        self.video_bytes = b"\x00" * 4000
        self.document: Document | None = None if plan is None else probe_document(plan)
        self.ffmpeg_error: BaseException | None = None
        self.ffprobe_error: BaseException | None = None
        self.probe_stdout: bytes | None = None
        self.writes_file = True
        # Run with the output path before ffmpeg fails or writes: a test can leave bytes behind.
        self.on_ffmpeg: Callable[[Path], object] | None = None
        self.on_ffprobe: Callable[[Path], object] | None = None

    def __call__(self, argv: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        command = tuple(argv)
        self.calls.append(command)
        self.kwargs.append(kwargs)
        if command[0] == "ffmpeg":
            return self._ffmpeg(command)
        if command[0] == "ffprobe":
            return self._ffprobe(command)
        raise AssertionError(f"the code ran an unexpected program: {command[0]}")

    def programs(self) -> list[str]:
        return [call[0] for call in self.calls]

    def _inside(self, word: str) -> Path:
        path = Path(word)
        assert path.is_absolute(), f"a relative path reached a program: {word}"
        assert self.root in path.parents, (
            f"a path outside the test folder reached a program: {word}"
        )
        return path

    def _ffmpeg(self, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
        output = self._inside(command[-1])
        if self.on_ffmpeg is not None:
            self.on_ffmpeg(output)
        if self.ffmpeg_error is not None:
            raise self.ffmpeg_error
        if self.writes_file:
            output.write_bytes(self.video_bytes)
        return completed(command)

    def _ffprobe(self, command: tuple[str, ...]) -> subprocess.CompletedProcess[bytes]:
        source = self._inside(command[-1])
        if self.on_ffprobe is not None:
            self.on_ffprobe(source)
        if self.ffprobe_error is not None:
            raise self.ffprobe_error
        if self.probe_stdout is not None:
            return completed(command, self.probe_stdout)
        assert self.document is not None, "the test did not prepare an ffprobe document"
        return completed(command, text_of(self.document).encode())
