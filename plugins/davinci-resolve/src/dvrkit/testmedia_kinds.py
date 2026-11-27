"""The clip kinds of dvr-testmedia: what each one is, what it claims about itself, how big it comes.

Every kind imitates a defect measured on 226 real generator files, so the tools that read such
files (probe, bind, prepare, verify, conform) can be run without paying for generation.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar

from dvrkit.errors import ResolveError
from dvrkit.report import clipped
from dvrkit.validate import (
    is_number,
    is_whole,
    require_positive,
    require_size,
    require_text,
    require_whole,
)

LOG = logging.getLogger(__name__)
_T = TypeVar("_T")

MIN_SECONDS = 0.5
MAX_SECONDS = 120.0
# One AAC frame is about 21 ms, so a measured offset is trusted to that much and no more.
AUDIO_OFFSET_TOLERANCE_S = 0.025
DRIFT_TARGET_FPS = 23.94
# What the 44 drifting files of the survey measured; the target sits inside it.
DRIFT_FPS_RANGE = (23.87, 23.97)
# Kling writes a JSON object under this container key; this value is synthetic.
AIGC_KEY = "AIGC"
AIGC_VALUE = '{"Label":"1","ContentProducer":"dvr-testmedia","ProduceID":"dvr-testmedia-aigc"}'
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_COLOUR = re.compile(r"0x[0-9a-fA-F]{6}")


class ClipError(ResolveError):
    """A test clip could not be planned, made or checked; the message says which and why."""


def require_instance(value: object, kind: type[_T], name: str) -> _T:
    """The value itself when it is a `kind`; every testmedia module checks its inputs with this."""
    if not isinstance(value, kind):
        raise ValueError(f"{name} must be a {kind.__name__}, got {clipped(repr(value))}")
    return value


class UnknownKindError(ClipError):
    """The name is no clip kind; the message lists the ones that exist."""

    def __init__(self, name: str, known: Sequence[str]) -> None:
        super().__init__(
            f"unknown clip kind {clipped(repr(name))}; the kinds are: {', '.join(known)}"
        )
        self.name = name


class Scale(StrEnum):
    FULL = "full"
    SMALL = "small"

    @property
    def default_seconds(self) -> float:
        return 4.0 if self is Scale.FULL else 1.0


class Codec(StrEnum):
    """The two video codecs the survey found, spelled as ffprobe names them."""

    H264 = "h264"
    HEVC = "hevc"


@dataclass(frozen=True)
class Palette:
    """The two ends of the background gradient, as ffmpeg takes colours."""

    start: str
    end: str

    def __post_init__(self) -> None:
        for name, colour in (("start", self.start), ("end", self.end)):
            if not _COLOUR.fullmatch(colour):
                raise ValueError(f"palette {name} must look like 0x1b3b46, got {colour!r}")


@dataclass(frozen=True)
class AudioTrack:
    """The sound of a kind; `offset_s` is audio length minus picture length."""

    rate: int
    channels: int
    offset_s: float = 0.0

    def __post_init__(self) -> None:
        require_whole(self.rate, "audio rate", 8000)
        if not is_whole(self.channels) or self.channels not in (1, 2):
            raise ValueError(f"audio channels must be 1 or 2, got {self.channels!r}")
        if not is_number(self.offset_s) or abs(self.offset_s) >= 1:
            raise ValueError(f"audio offset must be under a second, got {self.offset_s!r}")


@dataclass(frozen=True)
class ClipKind:
    """One kind of clip: its words, its look and the traits its recipe and its claims follow."""

    name: str
    title: str
    # What the clip is for, shown under the title; {size} becomes the picture size of the plan.
    tests: str
    palette: Palette
    audio: AudioTrack | None = AudioTrack(48000, 2)
    codec: Codec = Codec.H264
    fps: int = 24
    full_size: tuple[int, int] = (720, 1280)
    small_size: tuple[int, int] = (144, 256)
    # Generators write 24N+1 frames; a camera writes whole seconds.
    extra_frame: bool = True
    drift: bool = False
    container_tag: tuple[str, str] | None = None
    truncated: bool = False
    handheld: bool = False

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"a kind name is lowercase words joined by dashes, got {self.name!r}")
        require_text(self.title, "title")
        require_text(self.tests, "tests")
        require_whole(self.fps, "fps", 1)
        for label, size in (("full_size", self.full_size), ("small_size", self.small_size)):
            width, height = require_size(size, label)
            if width % 2 or height % 2:
                raise ValueError(f"{label} needs even sides for yuv420p, got {size!r}")
        if self.container_tag is not None:
            require_text(self.container_tag[0], "container tag key")
            require_text(self.container_tag[1], "container tag value")


@dataclass(frozen=True)
class ExpectedAudio:
    codec: str
    rate: int
    channels: int
    offset_s: float


@dataclass(frozen=True)
class Expected:
    """What ffprobe must say about the finished file; the tests and the maker both check it."""

    video_codec: str
    profile: str
    pix_fmt: str
    width: int
    height: int
    # The count the container claims; a damaged file decodes fewer.
    frames: int
    r_frame_rate: str
    avg_frame_rate: str | None
    avg_fps_range: tuple[float, float] | None
    # (range, space, transfer, primaries) as ffprobe spells them; None is a file with no tags.
    colour: tuple[str, str, str, str] | None
    audio: ExpectedAudio | None
    tags: tuple[tuple[str, str], ...]
    decodes_fully: bool

    def as_mapping(self) -> dict[str, object]:
        """The claims as plain JSON values, for the dataset files and the index."""
        colour = None
        if self.colour is not None:
            colour = dict(
                zip(("range", "space", "transfer", "primaries"), self.colour, strict=True)
            )
        audio = None
        if self.audio is not None:
            audio = {
                "codec": self.audio.codec,
                "sample_rate": self.audio.rate,
                "channels": self.audio.channels,
                "offset_s": self.audio.offset_s,
                "offset_tolerance_s": AUDIO_OFFSET_TOLERANCE_S,
            }
        return {
            "video": {
                "codec": self.video_codec,
                "profile": self.profile,
                "pix_fmt": self.pix_fmt,
                "width": self.width,
                "height": self.height,
                "frames": self.frames,
                "r_frame_rate": self.r_frame_rate,
                "avg_frame_rate": self.avg_frame_rate,
                "avg_frame_rate_range": None
                if self.avg_fps_range is None
                else list(self.avg_fps_range),
                "colour": colour,
            },
            "audio": audio,
            "tags": dict(self.tags),
            "decodes_fully": self.decodes_fully,
        }


@dataclass(frozen=True)
class ClipPlan:
    """One clip to make: a kind, a scale and a length, with the numbers that follow from them."""

    kind: ClipKind
    scale: Scale
    seconds: float

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ClipKind):
            raise ValueError(f"kind must be a ClipKind, got {self.kind!r}")
        if not isinstance(self.scale, Scale):
            raise ValueError(f"scale must be a Scale, got {self.scale!r}")
        require_positive(self.seconds, "seconds")
        if not MIN_SECONDS <= self.seconds <= MAX_SECONDS:
            raise ValueError(
                f"seconds must be between {MIN_SECONDS:g} and {MAX_SECONDS:g}, got {self.seconds:g}"
            )

    @property
    def size(self) -> tuple[int, int]:
        return self.kind.full_size if self.scale is Scale.FULL else self.kind.small_size

    @property
    def frames(self) -> int:
        return round(self.seconds * self.kind.fps) + (1 if self.kind.extra_frame else 0)

    @property
    def video_seconds(self) -> float:
        return self.frames / self.kind.fps

    @property
    def audio_seconds(self) -> float:
        """Length of the sound; a kind with none has no sound to measure."""
        if self.kind.audio is None:
            raise ValueError(f"the kind {self.kind.name} has no audio")
        return round(self.video_seconds + self.kind.audio.offset_s, 6)

    @property
    def caption(self) -> str:
        return self.kind.tests.format(size="x".join(str(side) for side in self.size))

    def expected(self) -> Expected:
        kind = self.kind
        width, height = self.size
        hevc = kind.codec is Codec.HEVC
        rate = f"{kind.fps}/1"
        audio = None
        if kind.audio is not None:
            audio = ExpectedAudio("aac", kind.audio.rate, kind.audio.channels, kind.audio.offset_s)
        return Expected(
            video_codec=kind.codec.value,
            profile="Main 10" if hevc else "High",
            pix_fmt="yuv420p10le" if hevc else "yuv420p",
            width=width,
            height=height,
            frames=self.frames,
            r_frame_rate=rate,
            avg_frame_rate=None if kind.drift else rate,
            avg_fps_range=DRIFT_FPS_RANGE if kind.drift else None,
            colour=("tv", "bt709", "bt709", "bt709") if hevc else None,
            audio=audio,
            tags=() if kind.container_tag is None else (kind.container_tag,),
            decodes_fully=not kind.truncated,
        )


KINDS: tuple[ClipKind, ...] = (
    ClipKind(
        name="plain-24n1",
        title="Plain generator clip",
        tests="24N+1 frames at 24 fps, H.264 8-bit, no colour tags, AAC 48 kHz stereo",
        palette=Palette("0x1b3b46", "0x4f8296"),
    ),
    ClipKind(
        name="aac-32k-mono",
        title="AAC 32 kHz mono",
        tests="Audio at 32 kHz with a single channel, a rate some generators write",
        palette=Palette("0x2d2a4a", "0x6a5f97"),
        audio=AudioTrack(32000, 1),
    ),
    ClipKind(
        name="aac-44k-stereo",
        title="AAC 44.1 kHz stereo",
        tests="Audio at 44.1 kHz with two channels, the rate of a music file",
        palette=Palette("0x3a2f45", "0x8a5d7a"),
        audio=AudioTrack(44100, 2),
    ),
    ClipKind(
        name="silent",
        title="No audio stream",
        tests="A picture with no audio track at all, as 49 of 226 generator files are",
        palette=Palette("0x2b2f36", "0x6b7480"),
        audio=None,
    ),
    ClipKind(
        name="drift",
        title="Timestamp drift",
        tests="Average 23.94 fps, container says 24",
        palette=Palette("0x4a3a1f", "0x9a7a3c"),
        drift=True,
    ),
    ClipKind(
        name="odd-size",
        title="Odd frame size",
        tests="{size}: even sides, but no standard format",
        palette=Palette("0x1f3d33", "0x4f9a7a"),
        full_size=(846, 484),
        small_size=(170, 98),
    ),
    ClipKind(
        name="hevc-10bit",
        title="HEVC 10-bit",
        tests="HEVC Main 10 tagged tv and bt709, like a Seedance 1080p file",
        palette=Palette("0x1d2f4d", "0x4a78b5"),
        codec=Codec.HEVC,
    ),
    ClipKind(
        name="aigc-tag",
        title="AIGC container tag",
        tests="The container tag AIGC that Kling writes and a plain remux drops",
        palette=Palette("0x4a2c33", "0xa0565e"),
        container_tag=(AIGC_KEY, AIGC_VALUE),
    ),
    ClipKind(
        name="audio-long",
        title="Audio runs long",
        tests="The audio is 199 ms longer than the picture",
        palette=Palette("0x23403f", "0x5aa09a"),
        audio=AudioTrack(48000, 2, 0.199),
    ),
    ClipKind(
        name="audio-short",
        title="Audio runs short",
        tests="The audio is 87 ms shorter than the picture",
        palette=Palette("0x3d3a22", "0x8c8850"),
        audio=AudioTrack(48000, 2, -0.087),
    ),
    ClipKind(
        name="footage-like",
        title="Camera footage look",
        tests="30 fps, {size}, AAC, a still card with slow handheld drift",
        palette=Palette("0x4a4338", "0x8c7a5e"),
        fps=30,
        full_size=(1080, 1920),
        extra_frame=False,
        handheld=True,
    ),
    ClipKind(
        name="damaged",
        title="Deliberately damaged",
        tests="A truncated copy of the plain clip: the container opens, the picture stops early",
        palette=Palette("0x3b2a2c", "0x7a4a4a"),
        truncated=True,
    ),
)


def kind_names() -> tuple[str, ...]:
    return tuple(kind.name for kind in KINDS)


def kind_named(name: str) -> ClipKind:
    """The kind of that name; an unknown one is refused with the list of the known ones."""
    require_text(name, "kind")
    for kind in KINDS:
        if kind.name == name:
            return kind
    LOG.warning("no clip kind named %s", clipped(repr(name)))
    raise UnknownKindError(name, kind_names())


def require_scale(scale: Scale | str) -> Scale:
    """The scale itself or the one a name stands for; anything else is refused with the list."""
    try:
        return Scale(scale)
    except ValueError:
        known = ", ".join(item.value for item in Scale)
        raise ValueError(f"scale must be one of {known}, got {clipped(repr(scale))}") from None


def plan_clip(
    kind: ClipKind, scale: Scale | str = Scale.FULL, seconds: float | None = None
) -> ClipPlan:
    """The plan for one clip; without `seconds` the scale decides the length."""
    chosen = require_scale(scale)
    plan = ClipPlan(kind, chosen, chosen.default_seconds if seconds is None else seconds)
    LOG.debug(
        "planned %s: %dx%d, %d frames at %d fps", kind.name, *plan.size, plan.frames, kind.fps
    )
    return plan
