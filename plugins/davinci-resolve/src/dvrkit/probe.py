"""Facts about one media file from a single ffprobe call, with its odd values made safe."""

from __future__ import annotations

import logging
import math
import os
import re
import shlex
import stat
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Literal, Protocol

from dvrkit.commands import REASON_LINES
from dvrkit.errors import ResolveError
from dvrkit.report import MAX_MESSAGE, clipped
from dvrkit.strict_json import NonFiniteNumberError, RepeatedKeyError, loads_strict
from dvrkit.validate import require_positive, require_text, require_whole

logger = logging.getLogger(__name__)

Kind = Literal["video", "image", "audio", "none"]

DEFAULT_TIMEOUT_S = 60.0
# ffprobe keeps both parts of a rate in 32 bits, so a larger number is not a rate it printed.
MAX_RATE_PART = 2**31 - 1
# Other languages read JSON integers as doubles, which are exact up to 2**53 only.
MAX_WHOLE = 2**53 - 1
MAX_BIT_DEPTH = 32
# What ffprobe prints ends up in messages, so each piece is cut to what a line can hold.
FIELD_LIMIT = 120
TAG_LIMIT = 1000
MAX_TAGS = 64
# Codecs of picture files; one frame or fewer in such a codec makes the file a still, not a clip.
STILL_CODECS = frozenset(
    [
        "png",
        "apng",
        "mjpeg",
        "jpeg2000",
        "jpegls",
        "jpegxl",
        "webp",
        "bmp",
        "tiff",
        "targa",
        "gif",
        "exr",
        "dpx",
        "qoi",
        "psd",
    ]
)

# ffmpeg names every uncompressed sound codec with this prefix, whatever the sample format.
PCM_PREFIX = "pcm_"

# ffprobe prints these for a value the file does not state.
_NOT_STATED = frozenset({"", "n/a", "unknown", "unspecified"})
_RATE = re.compile(r"([0-9]{1,10})(?:[/:]([0-9]{1,10}))?")
_WHOLE = re.compile(r"[0-9]{1,20}")
_CLOCK = re.compile(r"([0-9]{1,6}):([0-5]?[0-9]):([0-5]?[0-9](?:\.[0-9]{1,9})?)")
# Pixel formats name their depth only when it is not 8: yuv420p10le, gbrp12le, gray16be.
_DEEP_FORMAT = re.compile(r"(?:^|[a-z])(9|10|12|14|16)(?:le|be)$")
_PLAIN_FORMAT = re.compile(r"yuvj?a?4[024]{2}p|nv12|nv21|(?:rgb|bgr)(?:a|24)|argb|abgr|gray|pal8")


class ProbeError(ResolveError):
    """A file could not be probed: it is missing, unreadable or ffprobe made nothing of it."""


class FfprobeUnavailableError(ProbeError):
    """ffprobe itself could not be started, so no file can be probed until it is installed."""


@dataclass(frozen=True)
class Rate:
    """A frame rate or pixel shape as the exact fraction ffprobe prints (30000/1001), reduced."""

    num: int
    den: int

    def __post_init__(self) -> None:
        num = require_whole(self.num, "num", least=1)
        den = require_whole(self.den, "den", least=1)
        if max(num, den) > MAX_RATE_PART:
            raise ValueError(f"a rate has parts of at most {MAX_RATE_PART}, got {num}/{den}")
        divisor = math.gcd(num, den)
        object.__setattr__(self, "num", num // divisor)
        object.__setattr__(self, "den", den // divisor)

    @classmethod
    def parse(cls, text: object) -> Rate | None:
        """The rate written in `text`; None for what means no rate: 0/0, N/A, empty or negative."""
        if isinstance(text, int) and not isinstance(text, bool):
            return cls(text, 1) if 0 < text <= MAX_RATE_PART else None
        if not isinstance(text, str):
            return None
        found = _RATE.fullmatch(text.strip())
        if found is None:
            return None
        num, den = int(found.group(1)), int(found.group(2) or 1)
        if not (0 < num <= MAX_RATE_PART and 0 < den <= MAX_RATE_PART):
            return None
        return cls(num, den)

    @property
    def value(self) -> float:
        return self.num / self.den

    @property
    def text(self) -> str:
        return f"{self.num}/{self.den}"

    def as_dict(self) -> dict[str, object]:
        return {"num": self.num, "den": self.den, "text": self.text, "value": self.value}


def _plain(value: object) -> object:
    return value.as_dict() if isinstance(value, Rate) else value


@dataclass(frozen=True, kw_only=True)
class VideoFacts:
    """The first real picture stream; a value the file does not state is None."""

    codec: str | None = None
    profile: str | None = None
    level: int | None = None
    width: int | None = None
    height: int | None = None
    sample_aspect_ratio: Rate | None = None
    pix_fmt: str | None = None
    bit_depth: int | None = None
    r_frame_rate: Rate | None = None
    avg_frame_rate: Rate | None = None
    # Packets counted by ffprobe; the header claim stands in only when counting gave nothing.
    frames: int | None = None
    frames_counted: bool = False
    frames_claimed: int | None = None
    duration_s: float | None = None
    bit_rate: int | None = None
    colour_range: str | None = None
    colour_primaries: str | None = None
    colour_transfer: str | None = None
    colour_space: str | None = None
    field_order: str | None = None
    # Degrees clockwise the picture is turned for display, 0 to 359.
    rotation: int = 0
    start_s: float | None = None
    # Longest stretch in which the picture does not change; None where it was not measured.
    longest_hold_s: float | None = None

    @property
    def turned(self) -> bool:
        """A quarter turn swaps the picture's width and height on screen."""
        return self.rotation in (90, 270)

    @property
    def display_size(self) -> tuple[int, int] | None:
        """(width, height) as the picture shows after the display rotation."""
        if self.width is None or self.height is None:
            return None
        return (self.height, self.width) if self.turned else (self.width, self.height)

    @property
    def display_aspect(self) -> tuple[int, int] | None:
        """Width over height as shown, pixel shape included, as (numerator, denominator)."""
        if self.width is None or self.height is None:
            return None
        shape = self.sample_aspect_ratio or Rate(1, 1)
        wide, high = self.width * shape.num, self.height * shape.den
        return (high, wide) if self.turned else (wide, high)

    def as_dict(self) -> dict[str, object]:
        return {item.name: _plain(getattr(self, item.name)) for item in fields(self)}


@dataclass(frozen=True, kw_only=True)
class AudioFacts:
    """The first sound stream; a value the file does not state is None."""

    codec: str | None = None
    profile: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    channel_layout: str | None = None
    bit_rate: int | None = None
    duration_s: float | None = None
    start_s: float | None = None
    # nb_frames of an uncompressed track counts its samples (MOV, MP4 and AVI, measured 2026-10-24);
    # other codecs count packets there, so only PCM states this.
    samples: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {item.name: _plain(getattr(self, item.name)) for item in fields(self)}


@dataclass(frozen=True, kw_only=True)
class MediaFacts:
    """What one file is: its first picture and first sound, and how many of each it holds."""

    path: Path
    kind: Kind
    container: str | None = None
    duration_s: float | None = None
    size_bytes: int = 0
    video: VideoFacts | None = None
    audio: AudioFacts | None = None
    video_streams: int = 0
    audio_streams: int = 0
    tags: Mapping[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "kind": self.kind,
            "container": self.container,
            "duration_s": self.duration_s,
            "size_bytes": self.size_bytes,
            "video": self.video.as_dict() if self.video else None,
            "audio": self.audio.as_dict() if self.audio else None,
            "video_streams": self.video_streams,
            "audio_streams": self.audio_streams,
            "tags": dict(self.tags),
        }


class FfprobeRunner(Protocol):
    """Runs ffprobe; it may raise OSError when the program cannot start or TimeoutExpired."""

    def __call__(
        self, argv: Sequence[str], timeout_s: float
    ) -> subprocess.CompletedProcess[str]: ...


class HoldReader(Protocol):
    """Measures the longest held stretch of a clip; `probe_hold.FreezeReader` is the real one."""

    def longest_hold_s(self, path: Path, clip_s: float | None) -> float | None: ...


def run_ffprobe(argv: Sequence[str], timeout_s: float) -> subprocess.CompletedProcess[str]:
    """The real runner: text out, bad bytes replaced, stdin closed so nothing can wait on it."""
    return subprocess.run(
        list(argv),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def _whole(value: object, least: int = 0) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        number = int(value) if value.is_integer() else None
    elif isinstance(value, int):
        number = value
    elif isinstance(value, str) and _WHOLE.fullmatch(value.strip()):
        number = int(value)
    else:
        number = None
    return number if number is not None and least <= number <= MAX_WHOLE else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _clock_seconds(text: str) -> float | None:
    found = _CLOCK.fullmatch(text.strip())
    if found is None:
        return None
    hours, minutes, seconds = found.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


class _Reader:
    """Typed reads from one ffprobe object; a missing, odd or out-of-range value reads as None."""

    def __init__(self, data: object) -> None:
        self._data: Mapping[str, object] = data if isinstance(data, dict) else {}

    def child(self, key: str) -> _Reader:
        return _Reader(self._data.get(key))

    def children(self, key: str) -> list[_Reader]:
        found = self._data.get(key)
        # An item that is no object reads as an empty one, so it needs no filtering here.
        return [_Reader(item) for item in found] if isinstance(found, list) else []

    def items(self) -> Iterator[tuple[str, object]]:
        return iter(self._data.items())

    def text(self, key: str) -> str | None:
        value = self._data.get(key)
        if not isinstance(value, str) or value.strip().lower() in _NOT_STATED:
            return None
        return clipped(value, FIELD_LIMIT)

    def whole(self, key: str, least: int = 0) -> int | None:
        return _whole(self._data.get(key), least)

    def number(self, key: str) -> float | None:
        return _number(self._data.get(key))

    def rate(self, key: str) -> Rate | None:
        return Rate.parse(self._data.get(key))

    def tag(self, name: str) -> str | None:
        """A tag by name whatever its case; mkvmerge adds the language: DURATION-eng."""
        suffixed: str | None = None
        for key, value in self.child("tags").items():
            lowered = key.lower()
            if not isinstance(value, str):
                continue
            if lowered == name:
                return value
            if lowered.startswith(f"{name}-") and suffixed is None:
                suffixed = value
        return suffixed

    def tags(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for key, value in self.child("tags").items():
            if isinstance(value, str):
                found[clipped(key, FIELD_LIMIT)] = clipped(value, TAG_LIMIT)
        if len(found) > MAX_TAGS:
            logger.debug("kept %d of %d format tags", MAX_TAGS, len(found))
        return dict(list(found.items())[:MAX_TAGS])

    def duration(self) -> float | None:
        """The stream's length: its duration field, else the DURATION tag of matroska and webm."""
        seconds = self.number("duration")
        if seconds is not None:
            return seconds
        tagged = self.tag("duration")
        return _clock_seconds(tagged) if tagged is not None else None

    def attached_picture(self) -> bool:
        return self.child("disposition").whole("attached_pic") == 1


def _bit_depth(stated: int | None, pix_fmt: str | None) -> int | None:
    """Bits per colour sample: the stream's own figure, else what the pixel format name spells."""
    if stated is not None and stated <= MAX_BIT_DEPTH:
        return stated
    if pix_fmt is None:
        return None
    if _PLAIN_FORMAT.fullmatch(pix_fmt):
        return 8
    found = _DEEP_FORMAT.search(pix_fmt)
    return int(found.group(1)) if found else None


def _rotation(stream: _Reader) -> int:
    """Degrees clockwise to turn the picture for display; ffprobe counts them the other way."""
    for entry in stream.children("side_data_list"):
        counter_clockwise = entry.number("rotation")
        if counter_clockwise is not None:
            return round(-counter_clockwise) % 360
    # Files written before display matrices carry the turn as a rotate tag, clockwise.
    legacy = _number(stream.tag("rotate"))
    return round(legacy) % 360 if legacy is not None else 0


def _video_facts(stream: _Reader) -> VideoFacts:
    counted, claimed = stream.whole("nb_read_packets"), stream.whole("nb_frames")
    pix_fmt = stream.text("pix_fmt")
    return VideoFacts(
        codec=stream.text("codec_name"),
        profile=stream.text("profile"),
        level=stream.whole("level"),
        width=stream.whole("width", 1),
        height=stream.whole("height", 1),
        sample_aspect_ratio=stream.rate("sample_aspect_ratio"),
        pix_fmt=pix_fmt,
        bit_depth=_bit_depth(stream.whole("bits_per_raw_sample", 1), pix_fmt),
        r_frame_rate=stream.rate("r_frame_rate"),
        avg_frame_rate=stream.rate("avg_frame_rate"),
        frames=claimed if counted is None else counted,
        frames_counted=counted is not None,
        frames_claimed=claimed,
        duration_s=stream.duration(),
        bit_rate=stream.whole("bit_rate", 1),
        colour_range=stream.text("color_range"),
        colour_primaries=stream.text("color_primaries"),
        colour_transfer=stream.text("color_transfer"),
        colour_space=stream.text("color_space"),
        field_order=stream.text("field_order"),
        rotation=_rotation(stream),
        start_s=stream.number("start_time"),
    )


def is_pcm(codec: str | None) -> bool:
    """True for any uncompressed sound codec (pcm_s16le, pcm_s24le, pcm_f32le, ...)."""
    return codec is not None and codec.startswith(PCM_PREFIX)


def _audio_facts(stream: _Reader) -> AudioFacts:
    codec = stream.text("codec_name")
    return AudioFacts(
        codec=codec,
        profile=stream.text("profile"),
        sample_rate=stream.whole("sample_rate", 1),
        channels=stream.whole("channels", 1),
        channel_layout=stream.text("channel_layout"),
        bit_rate=stream.whole("bit_rate", 1),
        duration_s=stream.duration(),
        start_s=stream.number("start_time"),
        samples=stream.whole("nb_frames", 1) if is_pcm(codec) else None,
    )


def _is_still(picture: _Reader, video: VideoFacts, has_sound: bool) -> bool:
    if picture.attached_picture():
        return True
    # A one-frame picture with a soundtrack is a clip that holds still, not a picture file.
    return not has_sound and video.codec in STILL_CODECS and (video.frames or 0) <= 1


def _pictures(streams: list[_Reader], has_sound: bool) -> list[_Reader]:
    """The picture streams that count: cover art beside sound is the sound's, not a video."""
    video = [stream for stream in streams if stream.text("codec_type") == "video"]
    moving = [stream for stream in video if not stream.attached_picture()]
    return moving if moving or has_sound else video


def _media_facts(path: Path, size_bytes: int, document: Mapping[str, object]) -> MediaFacts:
    root = _Reader(document)
    streams = root.children("streams")
    sounds = [stream for stream in streams if stream.text("codec_type") == "audio"]
    pictures = _pictures(streams, has_sound=bool(sounds))
    video = _video_facts(pictures[0]) if pictures else None
    kind: Kind = "audio" if sounds else "none"
    if video is not None:
        kind = "image" if _is_still(pictures[0], video, has_sound=bool(sounds)) else "video"
    form = root.child("format")
    return MediaFacts(
        path=path,
        kind=kind,
        container=form.text("format_name"),
        duration_s=form.number("duration"),
        size_bytes=size_bytes,
        video=video,
        audio=_audio_facts(sounds[0]) if sounds else None,
        video_streams=len(pictures),
        audio_streams=len(sounds),
        tags=form.tags(),
    )


def _path_of(path: object) -> Path:
    text = os.fspath(path) if isinstance(path, os.PathLike) else path
    if not isinstance(text, str) or not text:
        raise ValueError(f"path must be a non-empty text or a path, got {path!r}")
    return Path(text)


def _refusal(message: str, error: type[ProbeError] = ProbeError) -> ProbeError:
    logger.warning("%s", message)
    return error(message)


class MediaProber:
    """Probes files with one ffprobe call each; `runner` stands in for ffprobe in tests."""

    def __init__(
        self,
        runner: FfprobeRunner = run_ffprobe,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        ffprobe: str = "ffprobe",
        holds: HoldReader | None = None,
    ) -> None:
        self._holds = holds
        self._runner = runner
        self._timeout_s = require_positive(timeout_s, "timeout_s")
        self._ffprobe = require_text(ffprobe, "ffprobe")

    def probe(self, path: str | os.PathLike[str]) -> MediaFacts:
        """The facts of one file; a file that cannot be probed is a ProbeError naming it."""
        target = _path_of(path)
        shown = clipped(repr(target.name), FIELD_LIMIT)
        size = self._size_of(target, shown)
        document = self._document(target, shown)
        facts = self._with_hold(_media_facts(target, size, document))
        logger.info(
            "probed %s: %s, %d video and %d audio stream(s)",
            shown,
            facts.kind,
            facts.video_streams,
            facts.audio_streams,
        )
        return facts

    def _with_hold(self, facts: MediaFacts) -> MediaFacts:
        video = facts.video
        if self._holds is None or facts.kind != "video" or video is None:
            return facts
        held = self._holds.longest_hold_s(facts.path, video.duration_s or facts.duration_s)
        return replace(facts, video=replace(video, longest_hold_s=held))

    def _size_of(self, target: Path, shown: str) -> int:
        try:
            info = target.stat()
        except FileNotFoundError:
            dangling = " (a symbolic link to nothing)" if target.is_symlink() else ""
            raise _refusal(f"{shown} does not exist{dangling}") from None
        except OSError as error:
            raise _refusal(f"{shown} cannot be read ({error.strerror or error})") from error
        except ValueError as error:
            raise _refusal(f"{shown} cannot be read ({error})") from error
        if stat.S_ISDIR(info.st_mode):
            raise _refusal(f"{shown} is a directory, not a media file")
        if not stat.S_ISREG(info.st_mode):
            raise _refusal(f"{shown} is not a regular file; a pipe or device could block ffprobe")
        if info.st_size == 0:
            raise _refusal(f"{shown} is empty (0 bytes)")
        return info.st_size

    def _document(self, target: Path, shown: str) -> Mapping[str, object]:
        # An absolute path cannot pass for an option or a protocol prefix, and only files open.
        argv = [self._ffprobe, "-v", "error", "-protocol_whitelist", "file", "-count_packets"]
        argv += ["-show_format", "-show_streams", "-of", "json", str(target.absolute())]
        logger.debug("running %s", shlex.join(argv))
        try:
            done = self._runner(argv, self._timeout_s)
        except subprocess.TimeoutExpired:
            limit = f"{self._timeout_s:g}"
            raise _refusal(f"ffprobe did not finish {shown} within {limit} s") from None
        except OSError as error:
            note = "install FFmpeg or give the path of ffprobe"
            problem = f"ffprobe could not be started for {shown} ({error}); {note}"
            raise _refusal(problem, FfprobeUnavailableError) from error
        if done.returncode != 0:
            raise _refusal(f"ffprobe could not read {shown}: {self._reason(done, target)}")
        try:
            document = loads_strict(done.stdout)
        except (RepeatedKeyError, NonFiniteNumberError) as error:
            reason = clipped(str(error))
            raise _refusal(f"ffprobe printed JSON that is refused for {shown}: {reason}") from None
        except ValueError:
            raise _refusal(f"ffprobe did not print JSON for {shown}") from None
        if not isinstance(document, dict):
            raise _refusal(f"ffprobe printed JSON that is not an object for {shown}")
        return document

    @staticmethod
    def _reason(done: subprocess.CompletedProcess[str], target: Path) -> str:
        """The last lines ffprobe wrote to stderr, with its long path shortened to the file name."""
        lines = [line for line in str(done.stderr or "").splitlines() if line.strip()]
        reason = " | ".join(lines[-REASON_LINES:]) or f"exit code {done.returncode}"
        return clipped(reason.replace(str(target.absolute()), target.name), MAX_MESSAGE)
