"""What ffprobe sees in a file: length, picture size, frame rate and sound, for the ledger."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_process import ProcessRunner
from falkit.strict_json import StrictJsonError, loads_strict
from falkit.text import clipped, quoted
from falkit.validate import (
    is_number,
    require_non_negative,
    require_positive,
    require_text,
    require_whole,
)

LOG = logging.getLogger(__name__)

_T = TypeVar("_T")
# A tag whose name says where the file was made: `location`, `location-eng`, quicktime's, GPS ones.
_LOCATION_TAG = re.compile(r"(?:^|[.\-_ ])location(?:$|[.\-_ ])|^gps", re.IGNORECASE)

FFPROBE = "ffprobe"
# A playlist or a concat list names other files, and a downloaded one could point ffprobe at them.
REFUSED_FORMATS = frozenset({"hls", "applehttp", "concat", "ffconcat", "dash", "sdp"})
MAX_CODEC_CHARS = 40
# The ledger contract wants a rate above zero, and rounding must not turn a slow one into zero.
MIN_RATE = 0.001


class ProbeError(FalError):
    """A file that ffprobe cannot read, or that is not a media file at all."""


@dataclass(frozen=True)
class Probe:
    """What a media file holds. A still picture has a size and no length or frame rate."""

    format_name: str
    has_video: bool
    has_audio: bool
    duration_s: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    frames: int | None = None
    video_codec: str | None = None
    audio_codec: str | None = None

    def as_record(self) -> dict[str, object]:
        """The `probe` object of a ledger file: what was measured, under the contract's names."""
        measured: dict[str, object] = {
            "duration_s": None if self.duration_s is None else round(self.duration_s, 3),
            "frames": self.frames,
            "width": self.width,
            "height": self.height,
            "fps": None if self.fps is None else max(round(self.fps, 3), MIN_RATE),
            "has_audio": self.has_audio,
            "video_codec": self.video_codec,
            "audio_codec": self.audio_codec,
        }
        return {name: value for name, value in measured.items() if value is not None}

    @classmethod
    def from_record(cls, record: object) -> Probe:
        """Reads a ledger `probe` object back; a record keeps no container name, so it is empty."""
        if not isinstance(record, Mapping):
            raise ValueError(f"probe must be an object, got {quoted(record)}")
        has_audio = record.get("has_audio", False)
        if not isinstance(has_audio, bool):
            raise ValueError(f"has_audio must be true or false, got {quoted(has_audio)}")
        return cls(
            format_name="",
            # The record holds a full size exactly when the file holds a picture.
            has_video=record.get("width") is not None and record.get("height") is not None,
            has_audio=has_audio,
            duration_s=_recorded(record, "duration_s", require_non_negative),
            width=_recorded(record, "width", _size),
            height=_recorded(record, "height", _size),
            fps=_recorded(record, "fps", require_positive),
            frames=_recorded(record, "frames", _frames),
            video_codec=_recorded(record, "video_codec", require_text),
            audio_codec=_recorded(record, "audio_codec", require_text),
        )


@dataclass(frozen=True)
class Inspection:
    """A probe and what only a gate needs: whether the streams decode, and tags that say where."""

    probe: Probe
    sample_rate: int | None = None
    channels: int | None = None
    # Names only, lower case: the place itself is the owner's business and is never shown.
    location_tags: tuple[str, ...] = ()


def probe_file(path: Path, runner: ProcessRunner) -> Probe:
    """Reads a file with ffprobe; a file it cannot read, or a playlist, raises ProbeError."""
    return inspect_file(path, runner).probe


def inspect_file(path: Path, runner: ProcessRunner) -> Inspection:
    """Like probe_file, and keeps the sound's rate and channels and the tags that name a place."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    args = [
        FFPROBE,
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-i",
        str(path),
    ]
    done = runner.run(args, PROBE_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        LOG.info("ffprobe cannot read %s: %s", path.name, reason)
        raise ProbeError(f"ffprobe cannot read {quoted(path.name)}: {reason}")
    found = _read(done.stdout, path)
    LOG.debug("probed %s: %s", path.name, found.probe)
    return found


def _read(output: str, path: Path) -> Inspection:
    try:
        # ffprobe 6.1.1 joined two FLAC comments of one name into one value (2026-11-02), so a
        # repeated key is no real file's output.
        document = loads_strict(output)
    except StrictJsonError as error:
        LOG.warning("ffprobe output for %s is refused: %s", path.name, error)
        raise ProbeError(
            f"ffprobe printed JSON for {quoted(path.name)} that is refused: {clipped(str(error))}"
        ) from error
    except ValueError as error:
        raise ProbeError(f"ffprobe printed no JSON for {quoted(path.name)}") from error
    if not isinstance(document, dict):
        raise ProbeError(f"ffprobe printed no JSON object for {quoted(path.name)}")
    container = _mapping(document.get("format"))
    name = str(container.get("format_name") or "")
    refused = REFUSED_FORMATS.intersection(name.split(","))
    if refused:
        raise ProbeError(
            f"{quoted(path.name)} is a {', '.join(sorted(refused))} list that points at other "
            "files, not a media file"
        )
    streams = [_mapping(item) for item in _items(document.get("streams"))]
    pictures = [s for s in streams if s.get("codec_type") == "video" and not _is_cover(s)]
    sounds = [s for s in streams if s.get("codec_type") == "audio"]
    if not pictures and not sounds:
        raise ProbeError(f"{quoted(path.name)} holds no picture and no sound")
    picture = pictures[0] if pictures else {}
    sound = sounds[0] if sounds else {}
    duration = _first_number(container, picture, sound)
    probe = Probe(
        format_name=clipped(name, MAX_CODEC_CHARS),
        has_video=bool(pictures),
        has_audio=bool(sounds),
        duration_s=duration,
        width=_count(picture.get("width")),
        height=_count(picture.get("height")),
        # A still picture has the frame rate of its reader, not one of its own.
        fps=_frame_rate(picture) if duration is not None else None,
        frames=_count(picture.get("nb_frames"), least=0),
        video_codec=_codec(picture),
        audio_codec=_codec(sound),
    )
    return Inspection(
        probe,
        sample_rate=_count(sound.get("sample_rate")),
        channels=_count(sound.get("channels")),
        location_tags=_location_tags(container, streams),
    )


def _recorded(
    record: Mapping[str, object], name: str, check: Callable[[object, str], _T]
) -> _T | None:
    value = record.get(name)
    return None if value is None else check(value, name)


def _size(value: object, name: str) -> int:
    return require_whole(value, name, least=1)


def _frames(value: object, name: str) -> int:
    return require_whole(value, name)


def _items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _location_tags(
    container: Mapping[str, object], streams: Sequence[Mapping[str, object]]
) -> tuple[str, ...]:
    """The names of the tags that hold a place, from the container and every stream."""
    names: set[str] = set()
    for source in (container, *streams):
        for name, value in _mapping(source.get("tags")).items():
            if isinstance(value, str) and value.strip() and _LOCATION_TAG.search(str(name)):
                names.add(clipped(str(name).lower(), MAX_CODEC_CHARS))
    return tuple(sorted(names))


def _is_cover(stream: Mapping[str, object]) -> bool:
    """The cover art of an audio file is a video stream to ffprobe, but no picture of the clip."""
    return _mapping(stream.get("disposition")).get("attached_pic") == 1


def _number(value: object) -> float | None:
    """A finite number from ffprobe's JSON number or text; `N/A` and anything else is None."""
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    return float(value) if is_number(value) else None


def _count(value: object, least: int = 1) -> int | None:
    number = _number(value)
    if number is None or not number.is_integer() or number < least:
        return None
    return int(number)


def _first_number(*sources: Mapping[str, object]) -> float | None:
    """The first length that is not negative; the container knows it before any stream does."""
    for source in sources:
        number = _number(source.get("duration"))
        if number is not None and number >= 0:
            return number
    return None


def _frame_rate(stream: Mapping[str, object]) -> float | None:
    """The average rate, or the base rate when the average is unknown (`0/0`)."""
    for key in ("avg_frame_rate", "r_frame_rate"):
        rate = _ratio(stream.get(key))
        if rate is not None:
            return rate
    return None


def _ratio(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    top, _, bottom = value.partition("/")
    numerator, denominator = _number(top), _number(bottom)
    if numerator is None or denominator is None or numerator <= 0 or denominator <= 0:
        return None
    return numerator / denominator


def _codec(stream: Mapping[str, object]) -> str | None:
    name = stream.get("codec_name")
    return clipped(name, MAX_CODEC_CHARS) if isinstance(name, str) and name.strip() else None
