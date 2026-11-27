"""The delivery recipe of one platform: its own preset rows first, the delivery rows behind them."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Generic, Literal, NamedTuple, TypeVar, cast

from dvrkit.deliver import VERTICAL_1080X1920_30, ColourTags, DeliveryError, DeliverySpec
from dvrkit.platform_specs import PlatformPreset, PlatformSpecs
from dvrkit.spec_fields import Range
from dvrkit.spec_rows import Row
from dvrkit.verify_ruling import range_text

LOG = logging.getLogger(__name__)

_T = TypeVar("_T")
ChoiceValue = str | float | bool | None
Mover = Literal["floor", "cap", "base"]

VERTICAL = VERTICAL_1080X1920_30
# The limiter sits this far under the true-peak cap: three masters ended up to 0.5 dB over their
# ceiling after the AAC encode.
AAC_HEADROOM_DB = 1.0
# The peaks of the rate control may run this far over the average, like 12M over 10M before.
RATE_PEAK_FACTOR = 1.2
# Platform pages give round numbers, so the rates are worked out in whole kilobits.
KILO = 1000
COLOUR_FIELDS = ("color_range", "color_primaries", "color_matrix", "color_transfer")
BITRATE_RANGE = "bitrate_range"
_RATE_SCALE = {"k": 1, "M": KILO}


class Source(StrEnum):
    PRESET = "preset"
    DELIVERY = "delivery"
    DEFAULT = "default"


@dataclass(frozen=True)
class Choice:
    """One value of the recipe, the place it came from and the rows that state it."""

    name: str
    value: ChoiceValue
    source: Source
    rows: tuple[Row, ...] = ()

    @property
    def evidence(self) -> tuple[str, ...]:
        return tuple(row.id for row in self.rows)

    @property
    def sources(self) -> tuple[str, ...]:
        """The ids of the pages behind the rows, each once."""
        return tuple(dict.fromkeys(row.source_id for row in self.rows))

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "value": self.value,
            "source": self.source.value,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True)
class PlatformRecipe:
    """The spec that delivers for one platform and what the platform's rows said about it."""

    platform: str
    spec: DeliverySpec
    choices: tuple[Choice, ...]
    video_kbps: int
    audio_kbps: int
    duration: Range | None
    byte_cap: int | None

    def choice(self, name: str) -> Choice:
        found = next((choice for choice in self.choices if choice.name == name), None)
        if found is None:
            raise KeyError(f"the {self.platform} recipe has no choice named {name!r}")
        return found


@dataclass(frozen=True)
class _Found(Generic[_T]):
    """A value and where it was found: in the platform's rows, in the delivery rows or nowhere."""

    value: _T | None
    source: Source
    rows: tuple[Row, ...]

    def or_else(self, default: _T) -> _T:
        return default if self.value is None else self.value

    def stated(self) -> bool:
        return self.source is not Source.DEFAULT

    def choice(self, name: str, shown: ChoiceValue) -> Choice:
        return Choice(name, shown, self.source, self.rows)

    def ids(self) -> str:
        return ", ".join(row.id for row in self.rows)


def _as_is(value: object) -> ChoiceValue:
    return cast("ChoiceValue", value)


class _Builder:
    """Reads the values of a recipe, preset first, delivery second, and notes the source of each."""

    def __init__(self, preset: PlatformPreset, delivery: PlatformPreset) -> None:
        self._platform = preset.name
        self._places = ((Source.PRESET, preset), (Source.DELIVERY, delivery))
        self.choices: list[Choice] = []

    def find(
        self, fields: tuple[str, ...], read: Callable[[PlatformPreset], _T | None]
    ) -> _Found[_T]:
        for source, place in self._places:
            value = read(place)
            if value is None:
                continue
            if source is Source.DELIVERY:
                LOG.info("%s states no %s: the master's row is used", self._platform, fields[0])
            rows = tuple(row for name in fields for row in place.readings(name))
            return _Found(value, source, rows)
        LOG.info(
            "%s and the master state no %s: the vertical value stays", self._platform, fields[0]
        )
        return _Found(None, Source.DEFAULT, ())

    def take(
        self,
        name: str,
        fields: tuple[str, ...],
        read: Callable[[PlatformPreset], _T | None],
        default: _T,
        shown: Callable[[Any], ChoiceValue] = _as_is,
    ) -> _T:
        found = self.find(fields, read)
        value = found.or_else(default)
        self.choices.append(found.choice(name, shown(value)))
        return value

    def maybe(
        self,
        name: str,
        fields: tuple[str, ...],
        read: Callable[[PlatformPreset], _T | None],
        shown: Callable[[Any], ChoiceValue] = _as_is,
    ) -> _T | None:
        found = self.find(fields, read)
        self.choices.append(found.choice(name, None if found.value is None else shown(found.value)))
        return found.value

    def source_of(self, name: str) -> Source:
        return next(choice.source for choice in self.choices if choice.name == name)


class _Rates(NamedTuple):
    """Video rates in kilobits per second."""

    target: int
    peak: int
    buffer: int


@dataclass(frozen=True)
class _Picture:
    gap: float | None
    closed: bool
    level: str | None
    colour: ColourTags
    retag: bool
    profile: str
    pix_fmt: str


@dataclass(frozen=True)
class _Sound:
    target_lufs: float
    tolerance: float
    peak_cap: float
    audio_kbps: int


def _require_presets(preset: object, delivery: object) -> None:
    for name, value in (("preset", preset), ("delivery", delivery)):
        if not isinstance(value, PlatformPreset):
            raise ValueError(f"{name} must be a PlatformPreset, got {value!r}")


def _kbps_of(text: str) -> int:
    """The kilobits of a rate written like 10M or 192k; the spec holds its rates as such text."""
    return round(float(text[:-1]) * _RATE_SCALE[text[-1]])


def _rate_text(kbps: int) -> str:
    return f"{kbps // KILO}M" if kbps % KILO == 0 else f"{kbps}k"


def _level_text(cap: float) -> str:
    return f"{cap:.1f}"


def _tags_text(colour: ColourTags) -> str:
    return "/".join(colour)


def _colour_tags(preset: PlatformPreset) -> ColourTags | None:
    tags = preset.colour_tags()
    if tags is None:
        return None
    return ColourTags(tags.matrix, tags.transfer, tags.primaries, tags.range)


def _video_profile(preset: PlatformPreset) -> str | None:
    return preset.text("video_profile")


def _pix_fmt(preset: PlatformPreset) -> str | None:
    return preset.text("pix_fmt")


def _video_floor(preset: PlatformPreset) -> float | None:
    spread = preset.range_of(BITRATE_RANGE)
    stated = [preset.number("video_bitrate_min"), None if spread is None else spread.low]
    return max((value for value in stated if value is not None), default=None)


def _video_cap(preset: PlatformPreset) -> float | None:
    spread = preset.range_of(BITRATE_RANGE)
    stated = [preset.number("video_bitrate_max"), None if spread is None else spread.high]
    return min((value for value in stated if value is not None), default=None)


def _video_base(preset: PlatformPreset) -> float | None:
    return preset.number("video_bitrate_recommended")


def _audio_base(preset: PlatformPreset) -> float | None:
    return preset.number("audio_bitrate_recommended")


def _kbps_up(bits: float | None) -> int | None:
    return None if bits is None else math.ceil(bits / KILO)


def _kbps_down(bits: float | None) -> int | None:
    return None if bits is None else math.floor(bits / KILO)


def _clamped(base: int, floor: int | None, cap: int | None) -> tuple[int, Mover]:
    """The base moved into the bounds, and which of the three decided the result."""
    if floor is not None and base < floor:
        return floor, "floor"
    if cap is not None and base > cap:
        return cap, "cap"
    return base, "base"


def _picture(build: _Builder) -> _Picture:
    gap = build.maybe("keyframe_gap_s", ("keyframe_gap_s",), PlatformPreset.keyframe_gap_s)
    closed = build.take(
        "closed_gop", ("closed_gop",), PlatformPreset.closed_gop, VERTICAL.closed_gop
    )
    cap = build.maybe("level", ("level_max",), PlatformPreset.level_cap, _level_text)
    colour = build.take("colour", COLOUR_FIELDS, _colour_tags, VERTICAL.colour, _tags_text)
    profile = build.take(
        "video_profile", ("video_profile",), _video_profile, VERTICAL.video.profile
    )
    pix_fmt = build.take("pix_fmt", ("pix_fmt",), _pix_fmt, VERTICAL.video.pix_fmt)
    return _Picture(
        gap=gap,
        closed=closed,
        level=None if cap is None else _level_text(cap),
        colour=colour,
        retag=build.source_of("colour") is not Source.DEFAULT,
        profile=profile,
        pix_fmt=pix_fmt,
    )


def _video_rates(platform: str, build: _Builder) -> _Rates:
    floor = build.find(("video_bitrate_min", BITRATE_RANGE), _video_floor)
    cap = build.find(("video_bitrate_max", BITRATE_RANGE), _video_cap)
    base = build.find(("video_bitrate_recommended",), _video_base)
    low, high = _kbps_up(floor.value), _kbps_down(cap.value)
    if low is not None and high is not None and low > high:
        raise DeliveryError(
            f"{platform} asks for a video bit rate of at least {_rate_text(low)} ({floor.ids()}) "
            f"and at most {_rate_text(high)} ({cap.ids()}): no rate satisfies both"
        )
    start = _kbps_up(base.value) or _kbps_of(VERTICAL.video.bitrate)
    target, mover = _clamped(start, low, high)
    peak = round(target * RATE_PEAK_FACTOR)
    deciding = {"floor": floor, "cap": cap, "base": base}[mover]
    build.choices.append(deciding.choice("video_bitrate", _rate_text(target)))
    for name, found, kbps in (
        ("video_bitrate_floor", floor, low),
        ("video_bitrate_cap", cap, high),
    ):
        if found.stated() and kbps is not None:
            build.choices.append(found.choice(name, _rate_text(kbps)))
    peak = peak if high is None else min(peak, high)
    return _Rates(target, peak, 2 * peak)


def _sound(build: _Builder) -> _Sound:
    floor = build.find(("audio_bitrate_min",), PlatformPreset.audio_bitrate_floor)
    base = build.find(("audio_bitrate_recommended",), _audio_base)
    low = _kbps_up(floor.value)
    start = _kbps_up(base.value) or _kbps_of(VERTICAL.audio_bitrate)
    kbps, mover = _clamped(start, low, None)
    deciding = floor if mover == "floor" else base
    build.choices.append(deciding.choice("audio_bitrate", _rate_text(kbps)))
    if floor.stated() and low is not None:
        build.choices.append(floor.choice("audio_bitrate_floor", _rate_text(low)))
    return _Sound(
        target_lufs=build.take(
            "loudness_target_lufs",
            ("loudness_target_lufs",),
            PlatformPreset.loudness_target,
            VERTICAL.target_lufs,
        ),
        tolerance=build.take(
            "loudness_tolerance_lu",
            ("loudness_tolerance_lu",),
            PlatformPreset.loudness_tolerance,
            VERTICAL.lufs_tolerance,
        ),
        peak_cap=build.take(
            "true_peak_max_dbtp",
            ("true_peak_max_dbtp",),
            PlatformPreset.true_peak_cap,
            VERTICAL.max_true_peak,
        ),
        audio_kbps=kbps,
    )


def _to_spec(platform: str, picture: _Picture, rates: _Rates, sound: _Sound) -> DeliverySpec:
    try:
        video = replace(
            VERTICAL.video,
            profile=picture.profile,
            pix_fmt=picture.pix_fmt,
            bitrate=_rate_text(rates.target),
            max_rate=_rate_text(rates.peak),
            buffer_size=_rate_text(rates.buffer),
        )
        return replace(
            VERTICAL,
            colour=picture.colour,
            target_lufs=sound.target_lufs,
            lufs_tolerance=sound.tolerance,
            max_true_peak=sound.peak_cap,
            limiter_ceiling_db=sound.peak_cap - AAC_HEADROOM_DB,
            video=video,
            audio_bitrate=_rate_text(sound.audio_kbps),
            gop_seconds=picture.gap,
            closed_gop=picture.closed,
            level=picture.level,
            plain_container=True,
            oversampled_limiter=True,
            retag_colour=picture.retag,
        )
    except ValueError as error:
        raise DeliveryError(
            f"the {platform} rows make no valid delivery recipe: {error}"
        ) from error


def spec_for_platform(preset: PlatformPreset, delivery: PlatformPreset) -> PlatformRecipe:
    """The recipe for one platform: its own rows first, then the delivery rows, then the vertical
    recipe's values; the choices say which and name the rows behind each."""
    _require_presets(preset, delivery)
    build = _Builder(preset, delivery)
    picture = _picture(build)
    rates = _video_rates(preset.name, build)
    sound = _sound(build)
    duration = build.maybe(
        "duration_s",
        ("duration_s",),
        PlatformPreset.duration_range,
        lambda allowed: range_text(allowed, " s"),
    )
    byte_cap = build.maybe("file_size_max", ("file_size_max",), PlatformPreset.byte_cap)
    return PlatformRecipe(
        platform=preset.name,
        spec=_to_spec(preset.name, picture, rates, sound),
        choices=tuple(build.choices),
        video_kbps=rates.target,
        audio_kbps=sound.audio_kbps,
        duration=duration,
        byte_cap=byte_cap,
    )


def recipe_for(specs: PlatformSpecs, platform: str) -> PlatformRecipe:
    """The recipe for a platform named in the specs; `delivery` is no platform and is refused."""
    return spec_for_platform(specs.platform(platform), specs.delivery)


def _size_words(preset: PlatformPreset) -> list[str]:
    words: list[str] = []
    for label, size in (
        ("exactly", preset.exact_size()),
        ("at least", preset.min_size()),
        ("up to", preset.max_size()),
    ):
        if size is not None:
            words.append(f"{label} {size.width}x{size.height} px")
    widths = Range(preset.number("width_min"), preset.number("width_max"))
    if widths != Range():
        words.append(f"width {range_text(widths, ' px')}")
    return words


def _sound_words(preset: PlatformPreset) -> list[str]:
    words: list[str] = []
    rates, channels = preset.audio_sample_rates(), preset.audio_channels()
    if rates is not None:
        words.append("sound at " + " or ".join(str(rate) for rate in rates) + " Hz")
    if channels is not None:
        words.append(" or ".join(str(count) for count in channels) + " channel(s)")
    return words


def accepted_format(preset: PlatformPreset) -> str:
    """The frame rates, sizes and sound formats the platform itself takes, in words."""
    words: list[str] = []
    fps = preset.fps_range()
    if fps is not None:
        words.append(range_text(fps, " fps"))
    words += [*_size_words(preset), *_sound_words(preset)]
    return ", ".join(words) or "no frame rate, size or sound format"
