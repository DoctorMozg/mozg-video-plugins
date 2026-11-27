"""Statements somebody made about a file, and the measurements that prove or refute them."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeGuard, cast

from dvrkit.deliver import FPS_TOLERANCE
from dvrkit.errors import ResolveError
from dvrkit.probe import AudioFacts, VideoFacts
from dvrkit.report import quoted
from dvrkit.verify_model import (
    ClaimResult,
    ClaimStatus,
    MeasureError,
    Measures,
    Value,
    has_loudness,
    show,
)
from dvrkit.verify_ruling import frame_rate_of

LOG = logging.getLogger(__name__)

ClaimValue = int | float | str | bool | tuple[int, int]

# What a claim may be off by before the file contradicts it: people round the numbers they state.
LOUDNESS_TOLERANCE = 0.5
PEAK_TOLERANCE = 0.5
BITRATE_TOLERANCE = 0.02
# Digits are counted, so that no number given on the command line can be absurdly long.
MAX_NUMBER = 10**9
MAX_NAME = 40
_WHOLE = re.compile(r"[0-9]{1,9}")
_DECIMAL = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})?")
_SIGNED = re.compile(r"[+-]?[0-9]{1,9}(?:\.[0-9]{1,9})?")
_SIZE = re.compile(r"([0-9]{1,6})[xX]([0-9]{1,6})")
# Names people use for the codecs ffprobe calls hevc and h264.
_CODEC_ALIASES = {"h265": "hevc", "avc": "h264"}
_BT709 = "bt709"


class ClaimError(ResolveError):
    """A claim cannot be read: its key is unknown, its value is malformed or it is repeated."""


class Kind(StrEnum):
    WHOLE = "whole"
    POSITIVE = "positive"
    DECIMAL = "decimal"
    SIZE = "size"
    NAME = "name"
    FLAG = "flag"
    CHOICE = "choice"


# A claims file writes these as text; a number or a flag there has to be a JSON number or flag.
_WRITTEN_AS_TEXT = (Kind.SIZE, Kind.NAME, Kind.CHOICE)
_FORMS = {
    Kind.WHOLE: "a whole number of at least 1",
    Kind.POSITIVE: "a positive number",
    Kind.DECIMAL: "a number",
    Kind.SIZE: "WIDTHxHEIGHT",
    Kind.NAME: "a name",
    Kind.FLAG: "true or false",
}


@dataclass(frozen=True)
class ClaimSpec:
    """One claim key: the form of its value, and what it means and how close it must be."""

    key: str
    kind: Kind
    meaning: str
    example: str = ""
    choices: tuple[str, ...] = ()

    @property
    def expects(self) -> str:
        if self.kind is Kind.CHOICE:
            return " or ".join(self.choices)
        form = _FORMS[self.kind]
        return f"{form} such as {self.example}" if self.example else form

    def accepts(self, value: object) -> TypeGuard[ClaimValue]:
        """True when `value` is a claim of this key's kind, as the checker takes it."""
        number = _json_number(value)
        match self.kind:
            case Kind.WHOLE:
                return isinstance(number, int) and 1 <= number <= MAX_NUMBER
            case Kind.POSITIVE:
                return number is not None and 0 < number <= MAX_NUMBER
            case Kind.DECIMAL:
                return number is not None and abs(number) <= MAX_NUMBER
            case Kind.SIZE:
                return isinstance(value, tuple) and len(value) == 2 and all(map(_is_side, value))
            case Kind.NAME:
                return isinstance(value, str) and 0 < len(value) <= MAX_NAME
            case Kind.FLAG:
                return isinstance(value, bool)
            case Kind.CHOICE:
                return isinstance(value, str) and value in self.choices


CLAIM_SPECS = (
    ClaimSpec("width", Kind.WHOLE, "pixels across as displayed, after rotation", "1080"),
    ClaimSpec("height", Kind.WHOLE, "pixels down as displayed, after rotation", "1920"),
    ClaimSpec("size", Kind.SIZE, "width and height as displayed", "1080x1920"),
    ClaimSpec(
        "fps",
        Kind.POSITIVE,
        f"frames per second, within {FPS_TOLERANCE:g}: 29.97 is not 30",
        "29.97",
    ),
    ClaimSpec("duration_s", Kind.POSITIVE, "length in seconds, within one frame", "61.5"),
    ClaimSpec(
        "video_codec", Kind.NAME, "H.264, AVC and H.265 are understood as h264 and hevc", "h264"
    ),
    ClaimSpec("pix_fmt", Kind.NAME, "the pixel format ffprobe prints", "yuv420p"),
    ClaimSpec("audio_codec", Kind.NAME, "the audio codec ffprobe prints", "aac"),
    ClaimSpec("audio_rate", Kind.WHOLE, "audio sample rate in Hz", "48000"),
    ClaimSpec("audio_channels", Kind.WHOLE, "number of audio channels", "2"),
    ClaimSpec(
        "audio_bitrate_kbps", Kind.POSITIVE, "audio bit rate in kbit/s, within 2 percent", "192"
    ),
    ClaimSpec(
        "edit_list", Kind.CHOICE, "whether the file holds an elst box", choices=("none", "present")
    ),
    ClaimSpec("faststart", Kind.FLAG, "the moov box comes before the mdat box"),
    ClaimSpec(
        "closed_gop", Kind.FLAG, "told by the x264 settings text; other encoders: unverified"
    ),
    ClaimSpec(
        "lufs", Kind.DECIMAL, f"integrated loudness, within {LOUDNESS_TOLERANCE:g} LU", "-14"
    ),
    ClaimSpec("true_peak_dbtp", Kind.DECIMAL, f"true peak, within {PEAK_TOLERANCE:g} dB", "-1.5"),
    ClaimSpec("has_audio", Kind.FLAG, "the file has an audio stream"),
    ClaimSpec(
        "color_tags",
        Kind.CHOICE,
        "primaries, transfer and matrix are all tagged",
        choices=(_BT709,),
    ),
)
CLAIM_KEYS = tuple(spec.key for spec in CLAIM_SPECS)
SPEC_OF = {spec.key: spec for spec in CLAIM_SPECS}


def claims_help() -> str:
    """The claim keys with the form of their values, as --help lists them."""
    width = max(len(key) for key in CLAIM_KEYS)
    lines = [f"  {spec.key:<{width}}  {spec.expects}; {spec.meaning}" for spec in CLAIM_SPECS]
    return "claim keys:\n" + "\n".join(lines)


def _json_number(raw: object) -> int | float | None:
    """The number a JSON value is; a flag is not one, and nor are NaN and infinity."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    return raw if isinstance(raw, int) or math.isfinite(raw) else None


def _is_side(side: object) -> bool:
    return isinstance(side, int) and not isinstance(side, bool) and side >= 1


def _read_whole(text: str) -> int | None:
    return int(text) if _WHOLE.fullmatch(text) and int(text) >= 1 else None


def _read_positive(text: str) -> float | None:
    return float(text) if _DECIMAL.fullmatch(text) and float(text) > 0 else None


def _read_decimal(text: str) -> float | None:
    return float(text) if _SIGNED.fullmatch(text) else None


def _read_size(text: str) -> tuple[int, int] | None:
    found = _SIZE.fullmatch(text)
    if found is None or int(found[1]) < 1 or int(found[2]) < 1:
        return None
    return int(found[1]), int(found[2])


def _read_name(text: str) -> str | None:
    return text if text and len(text) <= MAX_NAME else None


def _read_flag(text: str) -> bool | None:
    return {"true": True, "false": False}.get(text.lower())


def _read_choice(spec: ClaimSpec, text: str) -> str | None:
    return text.lower() if text.lower() in spec.choices else None


def _from_text(spec: ClaimSpec, raw: str) -> ClaimValue | None:
    """The value a --expect text stands for; None when it is not the form the key wants."""
    text = raw.strip()
    match spec.kind:
        case Kind.WHOLE:
            return _read_whole(text)
        case Kind.POSITIVE:
            return _read_positive(text)
        case Kind.DECIMAL:
            return _read_decimal(text)
        case Kind.SIZE:
            return _read_size(text)
        case Kind.NAME:
            return _read_name(text)
        case Kind.FLAG:
            return _read_flag(text)
        case Kind.CHOICE:
            return _read_choice(spec, text)


def _from_json(spec: ClaimSpec, raw: object) -> ClaimValue | None:
    """The value a claims file holds; numbers and flags have to be JSON numbers and flags."""
    if isinstance(raw, str):
        return _from_text(spec, raw) if spec.kind in _WRITTEN_AS_TEXT else None
    return raw if spec.accepts(raw) else None


@dataclass(frozen=True)
class Claims:
    """The claims to check, in the order they were given; every key at most once."""

    items: tuple[tuple[str, ClaimValue], ...] = ()

    @classmethod
    def read(
        cls, pairs: Sequence[str] = (), document: Mapping[str, object] | None = None
    ) -> Claims:
        """Claims from KEY=VALUE texts and from a JSON object; a bad key or value is refused."""
        found: dict[str, ClaimValue] = {}
        for pair in pairs:
            key, separator, text = pair.partition("=")
            if not separator:
                raise ClaimError(f"--expect needs KEY=VALUE, got {quoted(pair)}")
            spec = _spec_for(key.strip(), found)
            found[spec.key] = _valid(spec, "--expect", _from_text(spec, text), text)
        for key, raw in (document or {}).items():
            spec = _spec_for(key, found)
            found[spec.key] = _valid(spec, "claims file", _from_json(spec, raw), raw)
        LOG.debug("%d claim(s) read: %s", len(found), ", ".join(found))
        return cls(tuple(found.items()))


def _spec_for(key: str, found: Mapping[str, ClaimValue]) -> ClaimSpec:
    spec = SPEC_OF.get(key)
    if spec is None:
        raise ClaimError(f"unknown claim key {quoted(key)}; valid keys: {', '.join(CLAIM_KEYS)}")
    if key in found:
        raise ClaimError(f"claim {quoted(key)} is given twice")
    return spec


def _valid(spec: ClaimSpec, where: str, value: ClaimValue | None, raw: object) -> ClaimValue:
    if value is None:
        message = f"claim {quoted(spec.key)} ({where}) must be {spec.expects}, got {quoted(raw)}"
        raise ClaimError(message)
    return value


class _Absent(Exception):
    """The file has no such stream: a measured fact, and it contradicts any claim about it."""


@dataclass(frozen=True)
class _Verdict:
    holds: bool
    measured: Value
    reason: str | None = None


def _name_of(text: str) -> str:
    plain = re.sub(r"[^a-z0-9]", "", text.lower())
    return _CODEC_ALIASES.get(plain, plain)


def _size_text(size: tuple[int, int]) -> str:
    return f"{size[0]}x{size[1]}"


def _shown(claimed: ClaimValue) -> Value:
    return _size_text(claimed) if isinstance(claimed, tuple) else claimed


def _number(claimed: ClaimValue) -> float:
    # Only the keys whose claims are numbers get here, and check() refuses any other value.
    return float(cast("int | float", claimed))


def _within(claimed: ClaimValue, measured: float, tolerance: float) -> bool:
    # Rounded, so that a gap of exactly the tolerance is not lost to float noise.
    return round(abs(measured - _number(claimed)), 6) <= tolerance


def _near(claimed: ClaimValue, measured: float, tolerance: float, reason: str) -> _Verdict:
    return _Verdict(_within(claimed, measured, tolerance), round(measured, 3), reason)


class ClaimChecker:
    """Judges claims against one file; what cannot be measured stays unverified."""

    def __init__(self, measures: Measures) -> None:
        self._measures = measures
        self._judges: dict[str, Callable[[ClaimValue], _Verdict]] = {
            "width": lambda claimed: self._equal(claimed, self._shape()[0]),
            "height": lambda claimed: self._equal(claimed, self._shape()[1]),
            "size": lambda claimed: self._equal(_shown(claimed), _size_text(self._shape())),
            "fps": self._fps,
            "duration_s": self._duration,
            "video_codec": lambda claimed: self._named(claimed, self._video().codec),
            "pix_fmt": lambda claimed: self._named(claimed, self._video().pix_fmt),
            "audio_codec": lambda claimed: self._named(claimed, self._audio().codec),
            "audio_rate": lambda claimed: self._equal(claimed, self._audio().sample_rate),
            "audio_channels": lambda claimed: self._equal(claimed, self._audio().channels),
            "audio_bitrate_kbps": self._audio_bitrate,
            "edit_list": self._edit_list,
            "faststart": self._faststart,
            "closed_gop": self._closed_gop,
            "lufs": self._lufs,
            "true_peak_dbtp": self._true_peak,
            "has_audio": lambda claimed: self._equal(claimed, self._has_audio()),
            "color_tags": self._colour_tags,
        }

    def check_all(self, claims: Claims) -> tuple[ClaimResult, ...]:
        return tuple(self.check(key, claimed) for key, claimed in claims.items)

    def check(self, key: str, claimed: ClaimValue) -> ClaimResult:
        """The verdict on one claim; a measurement that cannot be made leaves it unverified."""
        spec = SPEC_OF.get(key)
        if spec is None:
            raise ValueError(f"key must be one of {', '.join(CLAIM_KEYS)}, got {key!r}")
        if not spec.accepts(claimed):
            raise ValueError(f"claimed for {key} must be {spec.expects}, got {claimed!r}")
        try:
            verdict = self._judges[key](claimed)
        except _Absent as absent:
            verdict = _Verdict(False, str(absent))
        except MeasureError as error:
            LOG.info("claim %s stays unverified: %s", key, error)
            return ClaimResult(key, _shown(claimed), ClaimStatus.UNVERIFIED, reason=str(error))
        status = ClaimStatus.VERIFIED if verdict.holds else ClaimStatus.CONTRADICTED
        LOG.info("claim %s is %s", key, status.value)
        return ClaimResult(key, _shown(claimed), status, verdict.measured, verdict.reason)

    def _video(self) -> VideoFacts:
        video = self._measures.facts().video
        if video is None:
            raise _Absent("no video stream")
        return video

    def _audio(self) -> AudioFacts:
        audio = self._measures.facts().audio
        if audio is None:
            raise _Absent("no audio stream")
        return audio

    def _has_audio(self) -> bool:
        return self._measures.facts().audio is not None

    def _shape(self) -> tuple[int, int]:
        size = self._video().display_size
        if size is None:
            raise MeasureError("the picture reports no width and height")
        return size

    @staticmethod
    def _equal(claimed: Value, measured: Value) -> _Verdict:
        if measured is None:
            raise MeasureError("the file does not report what this claim is about")
        return _Verdict(claimed == measured, measured)

    @staticmethod
    def _named(claimed: ClaimValue, measured: str | None) -> _Verdict:
        if not measured:
            raise MeasureError("the file does not report the name this claim is about")
        return _Verdict(_name_of(str(claimed)) == _name_of(measured), measured)

    def _fps(self, claimed: ClaimValue) -> _Verdict:
        rate = frame_rate_of(self._video())
        if rate is None:
            raise MeasureError("the picture reports no frame rate")
        return _near(claimed, rate, FPS_TOLERANCE, f"tolerance {FPS_TOLERANCE:g} fps")

    def _duration(self, claimed: ClaimValue) -> _Verdict:
        facts = self._measures.facts()
        rate = frame_rate_of(facts.video) if facts.video else None
        if facts.duration_s is None:
            raise MeasureError("the file reports no duration")
        if not rate:
            raise MeasureError("the file reports no frame rate, so one frame has no length")
        frame = 1 / rate
        reason = f"tolerance one frame, {show(round(frame, 3))} s"
        return _near(claimed, facts.duration_s, frame, reason)

    def _audio_bitrate(self, claimed: ClaimValue) -> _Verdict:
        bit_rate = self._audio().bit_rate
        if bit_rate is None:
            raise MeasureError("the audio stream reports no bit rate")
        kbps = bit_rate / 1000
        holds = _within(claimed, kbps, _number(claimed) * BITRATE_TOLERANCE)
        return _Verdict(holds, round(kbps, 1), f"tolerance {BITRATE_TOLERANCE * 100:g} percent")

    def _edit_list(self, claimed: ClaimValue) -> _Verdict:
        layout = self._measures.layout()
        if layout.moov_offset is None:
            raise MeasureError("the file has no moov box, so its edit lists cannot be read")
        count = layout.edit_list_count
        measured = "present" if count else "none"
        return _Verdict(claimed == measured, measured, f"{count} edit list(s)" if count else None)

    def _faststart(self, claimed: ClaimValue) -> _Verdict:
        layout = self._measures.layout()
        if layout.moov_first is None:
            missing = "moov" if layout.moov_offset is None else "mdat"
            raise MeasureError(
                f"the file has no {missing} box, so the order of the boxes is unknown"
            )
        return _Verdict(claimed is layout.moov_first, layout.moov_first)

    def _closed_gop(self, claimed: ClaimValue) -> _Verdict:
        told = self._measures.open_gop()
        if told.open is None:
            raise MeasureError(f"closed GOP cannot be verified: {told.evidence}")
        return _Verdict(claimed is (not told.open), not told.open, told.evidence)

    def _lufs(self, claimed: ClaimValue) -> _Verdict:
        self._audio()
        reading = self._measures.loudness()
        if not has_loudness(reading):
            return _Verdict(False, -math.inf, "silent or shorter than 0.4 s: no reading")
        reason = f"tolerance {LOUDNESS_TOLERANCE:g} LU"
        return _near(claimed, reading.integrated, LOUDNESS_TOLERANCE, reason)

    def _true_peak(self, claimed: ClaimValue) -> _Verdict:
        self._audio()
        peak = self._measures.loudness().true_peak
        if peak == -math.inf:
            return _Verdict(False, peak, "silent audio has no peak")
        return _near(claimed, peak, PEAK_TOLERANCE, f"tolerance {PEAK_TOLERANCE:g} dB")

    def _colour_tags(self, claimed: ClaimValue) -> _Verdict:
        video = self._video()
        tags = (video.colour_primaries, video.colour_transfer, video.colour_space)
        measured = f"primaries {show(tags[0])}, transfer {show(tags[1])}, matrix {show(tags[2])}"
        return _Verdict(all(tag == claimed for tag in tags), measured)
