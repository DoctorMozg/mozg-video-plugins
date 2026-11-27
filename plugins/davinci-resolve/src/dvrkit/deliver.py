"""The values of a delivery: the spec, the facts of a file, loudness and the report."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from dvrkit.errors import ResolveError
from dvrkit.validate import require_non_negative, require_number, require_positive, require_whole

# A spec may say 29.97 where ffprobe prints 30000/1001, so frame rates are compared loosely.
FPS_TOLERANCE = 0.01
# alimiter refuses a limit under 0.0625 (ffmpeg 6.1.1: "Numerical result out of range").
MIN_LIMITER_CEILING_DB = 20 * math.log10(0.0625)
# 1.16 s at 25 fps is 28.999999999999996 in floating point and must still count as 29 frames.
_FRAME_EPSILON = 1e-6

_WORD = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_LEVEL = re.compile(r"[1-6]\.[0-9]")
_RATE = re.compile(r"[0-9]+(?:\.[0-9]+)?[kKMG]?")


class DeliveryError(ResolveError):
    """An input is unusable or a step of the delivery failed; the message says what to fix."""


class MasterFormatError(DeliveryError):
    """The master's size, rate or sound is not what the spec delivers."""


class ColourTags(NamedTuple):
    """Matrix, transfer, primaries and range, spelled the way ffprobe prints them."""

    matrix: str
    transfer: str
    primaries: str
    range: str


UNSET_COLOUR = ColourTags("", "", "", "")


def _matches(name: str, value: object, pattern: re.Pattern[str], example: str) -> None:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError(f"{name} must look like {example}, got {value!r}")


@dataclass(frozen=True, kw_only=True)
class X264Settings:
    """The libx264 settings of the picture; each one is a single ffmpeg word or bitrate."""

    preset: str
    profile: str
    pix_fmt: str
    bitrate: str
    max_rate: str
    buffer_size: str
    fps_mode: str

    def __post_init__(self) -> None:
        _matches("video preset", self.preset, _WORD, "slow")
        _matches("video profile", self.profile, _WORD, "high")
        _matches("pixel format", self.pix_fmt, _WORD, "yuv420p")
        _matches("frame rate mode", self.fps_mode, _WORD, "cfr")
        _matches("video bitrate", self.bitrate, _RATE, "10M")
        _matches("video max rate", self.max_rate, _RATE, "12M")
        _matches("video buffer size", self.buffer_size, _RATE, "24M")


_SPEC_COUNTS = ("width", "height", "sample_rate", "channels", "max_finish_passes")
_SPEC_NUMBERS = (
    "fps",
    "target_lufs",
    "lufs_tolerance",
    "max_true_peak",
    "limiter_ceiling_db",
    "max_finish_gain_db",
    "finish_tolerance_lu",
    "duration_tolerance",
    "cover_at",
)


@dataclass(frozen=True, kw_only=True)
class DeliverySpec:
    """One delivery target: the file's shape, its loudness limits and the encoder settings."""

    width: int
    height: int
    fps: float
    sample_rate: int
    channels: int
    target_lufs: float
    lufs_tolerance: float
    max_true_peak: float
    limiter_ceiling_db: float
    max_finish_gain_db: float
    finish_tolerance_lu: float
    max_finish_passes: int
    duration_tolerance: float
    colour: ColourTags
    video: X264Settings
    audio_bitrate: str
    cover_at: float
    # None leaves the keyframe spacing to the encoder; a number fixes the gap in seconds.
    gop_seconds: float | None = None
    closed_gop: bool = False
    # The H.264 level tag such as "4.2"; None leaves it to libx264.
    level: str | None = None
    # An mp4 without edit list, timecode, chapters or the master's tags.
    plain_container: bool = False
    # The limiter runs at 192 kHz so that it also holds the peaks between the samples.
    oversampled_limiter: bool = False
    # The tags above replace the master's on purpose, so a master tagged otherwise is no problem.
    retag_colour: bool = False

    def __post_init__(self) -> None:
        self._check_format()
        self._check_loudness()
        self._check_finish()
        self._check_recipe()
        self._store_plain_numbers()

    def _store_plain_numbers(self) -> None:
        # The checks take numpy scalars too, whose repr is no plain number in a message.
        for name in _SPEC_COUNTS:
            object.__setattr__(self, name, int(getattr(self, name)))
        for name in _SPEC_NUMBERS:
            object.__setattr__(self, name, float(getattr(self, name)))
        if self.gop_seconds is not None:
            object.__setattr__(self, "gop_seconds", float(self.gop_seconds))

    def _check_format(self) -> None:
        require_whole(self.width, "width", least=1)
        require_whole(self.height, "height", least=1)
        require_positive(self.fps, "fps")
        require_whole(self.sample_rate, "sample_rate", least=1)
        require_whole(self.channels, "channels", least=1)
        require_positive(self.duration_tolerance, "duration_tolerance")
        _matches("audio bitrate", self.audio_bitrate, _RATE, "192k")
        require_non_negative(self.cover_at, "cover_at")
        if not isinstance(self.colour, ColourTags):
            raise ValueError(f"colour must be ColourTags(matrix, ...), got {self.colour!r}")
        for name in ColourTags._fields[:3]:
            _matches(f"colour {name}", getattr(self.colour, name), _WORD, "bt709")
        if self.colour.range not in ("tv", "pc"):
            raise ValueError(f"colour range must be tv or pc, got {self.colour.range!r}")

    def _check_loudness(self) -> None:
        if require_number(self.target_lufs, "target_lufs") >= 0:
            raise ValueError(f"target_lufs must be below 0 LUFS, got {self.target_lufs!r}")
        require_positive(self.lufs_tolerance, "lufs_tolerance")
        if require_number(self.max_true_peak, "max_true_peak") > 0:
            raise ValueError(f"max_true_peak must not be above 0 dBTP, got {self.max_true_peak!r}")

    def _check_finish(self) -> None:
        ceiling = require_number(self.limiter_ceiling_db, "limiter_ceiling_db")
        if not MIN_LIMITER_CEILING_DB <= ceiling <= 0:
            raise ValueError(
                f"limiter_ceiling_db must be between {MIN_LIMITER_CEILING_DB:.2f} and 0 dBFS, "
                f"got {self.limiter_ceiling_db!r}"
            )
        cap = require_positive(self.max_finish_gain_db, "max_finish_gain_db")
        # The gain is rounded to two decimals, so a finer cap could be exceeded by the rounding.
        if round(cap, 2) != cap:
            raise ValueError(f"max_finish_gain_db must have at most two decimals, got {cap!r}")
        require_positive(self.finish_tolerance_lu, "finish_tolerance_lu")
        require_whole(self.max_finish_passes, "max_finish_passes", least=1)

    def _check_recipe(self) -> None:
        for name in ("closed_gop", "plain_container", "oversampled_limiter", "retag_colour"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be True or False, got {getattr(self, name)!r}")
        if self.level is not None:
            _matches("level", self.level, _LEVEL, "4.2")
        if self.gop_seconds is not None:
            gap = require_positive(self.gop_seconds, "gop_seconds")
            if gap * self.fps + _FRAME_EPSILON < 1:
                raise ValueError(
                    f"gop_seconds {gap!r} is shorter than one frame at {self.fps:g} fps"
                )


VERTICAL_1080X1920_30 = DeliverySpec(
    width=1080,
    height=1920,
    fps=30,
    sample_rate=48000,
    channels=2,
    target_lufs=-14.0,
    # Third-party guides disagree on the right loudness for short-form video, so a whole LU passes.
    lufs_tolerance=1.0,
    max_true_peak=-1.0,
    # A sample-peak limiter overshoots the true peak by about half a dB, so its ceiling sits lower.
    limiter_ceiling_db=-2.0,
    # A faint master measured at -27.8 LUFS needs +13.8 dB, so the cap sits well above that; past
    # NOISE_NOTE_GAIN_DB the report says that the noise floor rose with the speech.
    max_finish_gain_db=24.0,
    finish_tolerance_lu=0.2,
    # With a limiter biting, loudness grows at about half the gain: two pilot masters (-25.8 and
    # -21.8 LUFS) needed 5 and 8 passes to land; 4 stopped 0.3 and 1.1 LU short of the target.
    max_finish_passes=8,
    # AAC adds a few tens of milliseconds of priming and padding to the audio.
    duration_tolerance=0.1,
    # Resolve's Rec.709 Gamma 2.2 output is transfer code 4, which ffprobe prints as bt470m.
    colour=ColourTags("bt709", "bt470m", "bt709", "tv"),
    video=X264Settings(
        preset="slow",
        profile="high",
        pix_fmt="yuv420p",
        bitrate="10M",
        max_rate="12M",
        buffer_size="24M",
        fps_mode="cfr",
    ),
    audio_bitrate="192k",
    # A 48 kHz limiter let a pilot master through at -0.8 dBTP after AAC; 192 kHz held -1.8.
    oversampled_limiter=True,
    # The opening title has settled by then and is still on screen.
    cover_at=1.0,
)


@dataclass(frozen=True, kw_only=True)
class Timeouts:
    """Seconds each program may run; a long master needs a longer encode than the default."""

    probe: float = 30.0
    loudness: float = 300.0
    encode: float = 1800.0
    cover: float = 60.0

    def __post_init__(self) -> None:
        require_positive(self.probe, "probe time limit")
        require_positive(self.loudness, "loudness time limit")
        require_positive(self.encode, "encode time limit")
        require_positive(self.cover, "cover time limit")


DEFAULT_TIMEOUTS = Timeouts()


@dataclass(frozen=True)
class MediaFacts:
    width: int
    height: int
    fps: float
    duration: float
    video_codec: str
    audio_codec: str
    sample_rate: int
    channels: int
    # 0 or "" when the container does not say.
    video_profile: str = ""
    pix_fmt: str = ""
    frames: int = 0
    audio_samples: int = 0
    colour: ColourTags = UNSET_COLOUR


@dataclass(frozen=True)
class Loudness:
    integrated: float
    true_peak: float


@dataclass(frozen=True)
class Finish:
    gain_db: float
    chain: str
    result: Loudness


@dataclass(frozen=True)
class Report:
    spec: DeliverySpec
    master: MediaFacts
    master_loudness: Loudness
    finish: Finish
    delivered: MediaFacts
    delivered_loudness: Loudness
    size_bytes: int
    cover: Path
    problems: list[str]


def _own_colour(said: ColourTags) -> ColourTags:
    """The master's tags when it names all three; an untagged master gets the preset's, as now."""
    named = all(isinstance(tag, str) and _WORD.fullmatch(tag) for tag in said[:3])
    if not named:
        return VERTICAL_1080X1920_30.colour
    # A container may say no range; Resolve's ProRes masters are limited range.
    return said._replace(range=said.range if said.range in ("tv", "pc") else "tv")


def review_spec(master: MediaFacts) -> DeliverySpec:
    """The vertical preset at the master's own size, rate, sound and colour: a copy to watch."""
    if not isinstance(master, MediaFacts):
        raise ValueError(f"the master facts must be MediaFacts, got {master!r}")
    if master.width % 2 or master.height % 2:
        # libx264 cannot write 4:2:0 at an odd size, and a scaled copy would not be the master.
        raise MasterFormatError(
            f"master is {master.width}x{master.height}: the review profile needs an even "
            "width and height"
        )
    if not master.sample_rate or not master.channels:
        raise MasterFormatError("master has no sound, so it has no review copy to deliver")
    return replace(
        VERTICAL_1080X1920_30,
        width=master.width,
        height=master.height,
        fps=master.fps,
        sample_rate=master.sample_rate,
        channels=master.channels,
        colour=_own_colour(master.colour),
    )


def gop_frames(spec: DeliverySpec) -> int | None:
    """Frames between keyframes; rounded down, so the gap never runs past the seconds asked for."""
    if spec.gop_seconds is None:
        return None
    return math.floor(spec.gop_seconds * spec.fps + _FRAME_EPSILON)
