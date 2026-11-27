"""What each field of a spec holds, the units it is written in, and how a value is read."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Literal, NamedTuple

from dvrkit.spec_reading import MAX_TEXT, bool_of, fail, shown, words_of
from dvrkit.validate import is_number, is_whole, require_number

Kind = Literal["number", "range", "size", "ratio_range", "text", "texts", "numbers", "bool"]
Merge = Literal["lowest", "highest", "agree", "all", "any", "intersect"]

_RANGE_KEYS = ("min", "above", "max", "below")
_RATIO_KEYS = ("min", "max")
_SIZE_KEYS = frozenset({"width", "height"})
_RATIO = re.compile(r"([0-9]+(?:\.[0-9]+)?):([0-9]+(?:\.[0-9]+)?)")
_MERGES_OF_KIND: Mapping[str, tuple[str, ...]] = {
    "number": ("lowest", "highest", "agree"),
    "range": ("intersect",),
    "size": ("lowest", "highest", "agree"),
    "ratio_range": ("intersect",),
    "text": ("agree",),
    "texts": ("intersect",),
    "numbers": ("intersect",),
    "bool": ("all", "any"),
}


class Size(NamedTuple):
    width: int
    height: int


class ColourTagSpec(NamedTuple):
    """The four tags a file must carry, spelled as ffprobe prints them."""

    range: str
    primaries: str
    matrix: str
    transfer: str


@dataclass(frozen=True)
class Range:
    """Numbers between two bounds; a missing bound is open-ended, an `*_open` bound is excluded."""

    low: float | None = None
    high: float | None = None
    low_open: bool = False
    high_open: bool = False

    def is_empty(self) -> bool:
        if self.low is None or self.high is None:
            return False
        if self.low == self.high:
            return self.low_open or self.high_open
        return self.low > self.high

    def contains(self, number: float) -> bool:
        require_number(number, "number")
        low_ok = self.low is None or number > self.low or (number == self.low and not self.low_open)
        high_ok = (
            self.high is None or number < self.high or (number == self.high and not self.high_open)
        )
        return low_ok and high_ok

    def intersect(self, other: Range) -> Range | None:
        """The numbers both ranges accept, or None when there are none."""
        lows = [(r.low, r.low_open) for r in (self, other) if r.low is not None]
        highs = [(r.high, r.high_open) for r in (self, other) if r.high is not None]
        # At equal bounds the excluded one is the stricter.
        low, low_open = max(lows, key=lambda bound: (bound[0], bound[1]), default=(None, False))
        high, high_open = min(
            highs, key=lambda bound: (bound[0], not bound[1]), default=(None, False)
        )
        merged = Range(low, high, low_open, high_open)
        return None if merged.is_empty() else merged


FieldValue = float | bool | str | Size | Range | tuple[str, ...] | tuple[float, ...]


@dataclass(frozen=True)
class FieldSpec:
    """What a field holds, the units it is written in (with the factor to its base unit), and
    how two rows for it are merged into the strictest reading."""

    kind: Kind
    merge: Merge
    units: Mapping[str, float] = dataclass_field(default_factory=dict)
    signed: bool = False
    whole: bool = False

    def __post_init__(self) -> None:
        if self.merge not in _MERGES_OF_KIND[self.kind]:
            raise ValueError(f"a {self.kind} field cannot be merged by {self.merge}")


_BYTES = {"B": 1.0, "KB": 1e3, "MB": 1e6, "GB": 1e9}
_BITS = {"bps": 1.0, "kbps": 1e3, "Mbps": 1e6}
_SECONDS = {"s": 1.0}
_PIXELS = {"px": 1.0}
_FPS = {"fps": 1.0}
_HZ = {"Hz": 1.0}
_LUFS = {"LUFS": 1.0}

# Catalog order is the order of rows in every listing.
FIELDS: Mapping[str, FieldSpec] = {
    "container_formats": FieldSpec("texts", "intersect"),
    "container_recommended": FieldSpec("text", "agree"),
    "moov_first": FieldSpec("bool", "any"),
    "edit_lists_allowed": FieldSpec("bool", "all"),
    "extra_tracks_allowed": FieldSpec("bool", "all"),
    "video_codecs": FieldSpec("texts", "intersect"),
    "video_codecs_recommended": FieldSpec("texts", "intersect"),
    "video_profile": FieldSpec("text", "agree"),
    "level_max": FieldSpec("number", "lowest"),
    "pix_fmt": FieldSpec("text", "agree"),
    "chroma_subsampling": FieldSpec("text", "agree"),
    "scan_type": FieldSpec("text", "agree"),
    "pixel_aspect_ratio": FieldSpec("text", "agree"),
    "frame_rate_mode": FieldSpec("text", "agree"),
    "closed_gop": FieldSpec("bool", "any"),
    "keyframe_gap_s": FieldSpec("number", "lowest", _SECONDS),
    "keyframe_gap_recommended_s": FieldSpec("range", "intersect", _SECONDS),
    "fps_range": FieldSpec("range", "intersect", _FPS),
    "fps_recommended_range": FieldSpec("range", "intersect", _FPS),
    "fps_recommended_values": FieldSpec("numbers", "intersect", _FPS),
    "size": FieldSpec("size", "agree", _PIXELS),
    "size_min": FieldSpec("size", "highest", _PIXELS),
    "size_max": FieldSpec("size", "lowest", _PIXELS),
    "size_recommended": FieldSpec("size", "lowest", _PIXELS),
    "width_min": FieldSpec("number", "highest", _PIXELS),
    "width_max": FieldSpec("number", "lowest", _PIXELS),
    "aspect_ratio_range": FieldSpec("ratio_range", "intersect"),
    "aspect_ratio_recommended": FieldSpec("text", "agree"),
    "resolution_class_max": FieldSpec("text", "agree"),
    "duration_s": FieldSpec("range", "intersect", _SECONDS),
    "duration_extended_max_s": FieldSpec("number", "lowest", _SECONDS),
    "duration_policy": FieldSpec("text", "agree"),
    "file_size_max": FieldSpec("number", "lowest", _BYTES),
    "file_size_min": FieldSpec("number", "highest", _BYTES),
    "video_bitrate_max": FieldSpec("number", "lowest", _BITS),
    "video_bitrate_min": FieldSpec("number", "highest", _BITS),
    "video_bitrate_recommended": FieldSpec("number", "agree", _BITS),
    "video_bitrate_recommended_high_fps": FieldSpec("number", "agree", _BITS),
    "bitrate_range": FieldSpec("range", "intersect", _BITS),
    "audio_codecs": FieldSpec("texts", "intersect"),
    "audio_profile": FieldSpec("text", "agree"),
    "audio_sample_rates": FieldSpec("numbers", "intersect", _HZ, whole=True),
    "audio_sample_rate_max": FieldSpec("number", "lowest", _HZ),
    "audio_channels": FieldSpec("numbers", "intersect", whole=True),
    "audio_bitrate_min": FieldSpec("number", "highest", _BITS),
    "audio_bitrate_recommended": FieldSpec("number", "agree", _BITS),
    "color_range": FieldSpec("text", "agree"),
    "color_primaries": FieldSpec("text", "agree"),
    "color_matrix": FieldSpec("text", "agree"),
    "color_transfer": FieldSpec("text", "agree"),
    "hdr_accepted": FieldSpec("bool", "all"),
    "loudness_target_lufs": FieldSpec("number", "agree", _LUFS, signed=True),
    "loudness_tolerance_lu": FieldSpec("number", "lowest", {"LU": 1.0}),
    "true_peak_max_dbtp": FieldSpec("number", "lowest", {"dBTP": 1.0}, signed=True),
    "loudness_ref_target_lufs": FieldSpec("number", "agree", _LUFS, signed=True),
    "loudness_ref_short_term_max_lufs": FieldSpec("number", "agree", _LUFS, signed=True),
    "loudness_ref_streaming_range_lufs": FieldSpec("range", "intersect", _LUFS, signed=True),
    "loudness_ref_speech_lufs": FieldSpec("number", "agree", _LUFS, signed=True),
    "loudness_ref_music_lufs": FieldSpec("number", "agree", _LUFS, signed=True),
    "stable_volume_default_on": FieldSpec("bool", "any"),
    "srt_accepted": FieldSpec("bool", "all"),
    "srt_encoding": FieldSpec("text", "agree"),
    "srt_name_pattern": FieldSpec("text", "agree"),
    "cover_formats": FieldSpec("texts", "intersect"),
    "cover_size_max": FieldSpec("number", "lowest", _BYTES),
    "cover_size_recommended": FieldSpec("size", "agree", _PIXELS),
    "cover_height_min": FieldSpec("number", "highest", _PIXELS),
    "cover_aspect_recommended": FieldSpec("text", "agree"),
    "reencodes_uploads": FieldSpec("bool", "any"),
}

# Margins in pixels at 1080x1920; the last two cover only part of the frame.
ZONE_FIELDS: Mapping[str, FieldSpec] = {
    name: FieldSpec("number", "agree", _PIXELS, whole=True)
    for name in ("top", "bottom", "left", "right", "bottom_with_disclaimer", "right_below_y840")
}
SPEC_OF: Mapping[str, FieldSpec] = {**FIELDS, **ZONE_FIELDS}


def _number(raw: object, spec: FieldSpec, factor: float, where: str, label: str = "value") -> float:
    if not is_number(raw):
        fail(where, f"{label} {shown(raw)} is not a finite number")
    if spec.whole and not is_whole(raw):
        fail(where, f"{label} {shown(raw)} must be a whole number")
    if raw < 0 and not spec.signed:
        fail(where, f"{label} {shown(raw)} is negative")
    scaled = float(raw) * factor
    if not math.isfinite(scaled):
        fail(where, f"{label} {shown(raw)} is too large")
    return scaled


def _ratio(raw: object, label: str, where: str) -> float:
    match = _RATIO.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        fail(where, f"{label} {shown(raw)} must be a ratio written W:H")
    width, height = float(match.group(1)), float(match.group(2))
    if width <= 0 or height <= 0:
        fail(where, f"{label} {shown(raw)} must have two positive sides")
    return width / height


def _range(raw: object, spec: FieldSpec, factor: float, where: str) -> Range:
    if not isinstance(raw, dict) or not raw or not set(raw) <= set(_RANGE_KEYS):
        fail(where, f"value must be an object with some of {', '.join(_RANGE_KEYS)}")
    bounds = {key: _number(raw[key], spec, factor, where, f"value.{key}") for key in raw}
    for lower, upper in (("min", "above"), ("max", "below")):
        if lower in bounds and upper in bounds:
            fail(where, f"value has both {lower} and {upper}")
    result = Range(
        bounds.get("min", bounds.get("above")),
        bounds.get("max", bounds.get("below")),
        low_open="above" in bounds,
        high_open="below" in bounds,
    )
    if result.is_empty():
        fail(where, "the range is empty: its lower bound is past its upper bound")
    return result


def _ratio_range(raw: object, where: str) -> Range:
    if not isinstance(raw, dict) or not raw or not set(raw) <= set(_RATIO_KEYS):
        fail(where, f"value must be an object with some of {', '.join(_RATIO_KEYS)}")
    bounds = {key: _ratio(raw[key], f"value.{key}", where) for key in raw}
    result = Range(bounds.get("min"), bounds.get("max"))
    if result.is_empty():
        fail(where, "the range is empty: its lower bound is past its upper bound")
    return result


def _size(raw: object, where: str) -> Size:
    if not isinstance(raw, dict) or set(raw) != _SIZE_KEYS:
        fail(where, "value must be an object with width and height")
    width, height = raw["width"], raw["height"]
    if not (is_whole(width) and is_whole(height)):
        fail(where, f"width and height must be whole numbers, got {shown(raw)}")
    if width < 1 or height < 1:
        fail(where, f"width and height must be at least 1, got {shown(raw)}")
    return Size(width, height)


def _items(raw: object, where: str) -> list[object]:
    if not isinstance(raw, list) or not raw:
        fail(where, "value must be a non-empty list")
    return raw


def _texts(raw: object, where: str) -> tuple[str, ...]:
    found = tuple(
        words_of(item, f"value[{i}]", where, MAX_TEXT) for i, item in enumerate(_items(raw, where))
    )
    if len(set(found)) != len(found):
        fail(where, "value lists an item twice")
    return found


def _numbers(raw: object, spec: FieldSpec, factor: float, where: str) -> tuple[float, ...]:
    items = _items(raw, where)
    found = tuple(_number(item, spec, factor, where, f"value[{i}]") for i, item in enumerate(items))
    if len(set(found)) != len(found):
        fail(where, "value lists a number twice")
    return found


def parse_value(raw: object, spec: FieldSpec, factor: float, where: str) -> FieldValue:
    match spec.kind:
        case "number":
            return _number(raw, spec, factor, where)
        case "range":
            return _range(raw, spec, factor, where)
        case "size":
            return _size(raw, where)
        case "ratio_range":
            return _ratio_range(raw, where)
        case "text":
            return words_of(raw, "value", where, MAX_TEXT)
        case "texts":
            return _texts(raw, where)
        case "numbers":
            return _numbers(raw, spec, factor, where)
        case "bool":
            return bool_of(raw, where)
