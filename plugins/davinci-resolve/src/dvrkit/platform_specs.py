"""Platform delivery specs: dated rows that name their source, read strictly, merged to the
strictest limit, with the gaps left visible."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal, cast, get_args

from dvrkit.cli_io import read_capped_text
from dvrkit.paths import DATA_DIR
from dvrkit.spec_fields import (
    FIELDS,
    SPEC_OF,
    ZONE_FIELDS,
    ColourTagSpec,
    FieldSpec,
    FieldValue,
    Kind,
    Range,
    Size,
)
from dvrkit.spec_reading import (
    MAX_TEXT,
    PlatformSpecsError,
    choice_of,
    date_of,
    fail,
    line_of,
    list_of,
    object_of,
    parse_json,
    shown,
    words_of,
)
from dvrkit.spec_rows import (
    CONFIDENCES,
    Confidence,
    Row,
    Source,
    in_catalog_order,
    read_rows,
    refuse_repeats,
    source_order,
)
from dvrkit.validate import is_whole, require_text

__all__ = [
    "DEFAULT_PATH",
    "DELIVERY",
    "GATE_IDS",
    "PLATFORMS",
    "SCHEMA_VERSION",
    "UPLOAD_PLATFORMS",
    "GateRule",
    "PlatformPreset",
    "PlatformSpecs",
    "SafeZone",
]

LOG = logging.getLogger(__name__)


Platform = Literal["instagram_reels", "facebook_reels", "tiktok", "youtube_shorts", "x", "linkedin"]
GateId = Literal["container", "video", "gop", "color", "audio", "decode", "loudness", "size"]

PLATFORMS: tuple[str, ...] = get_args(Platform)
GATE_IDS: tuple[str, ...] = get_args(GateId)
DELIVERY = "delivery"
# The three vertical platforms of a delivery folder, and the platform an upload of a landscape cut
# goes to; the landscape cut has no preset of its own.
UPLOAD_PLATFORMS: tuple[str, ...] = ("youtube_shorts", "instagram_reels", "tiktok")
# What a delivery folder file is held to besides its platform's rows: the delivery recipe's own
# size, square pixels and constant rate, which the pages of TikTok and YouTube Shorts leave open.
UPLOAD_RECIPE_FIELDS: tuple[str, ...] = (
    "size",
    "pixel_aspect_ratio",
    "fps_range",
    "frame_rate_mode",
)
# The recipe's sound rows too, but only where a platform's own page states none of that field:
# a picture that outlasts its sound is then judged for every platform of the folder alike.
UPLOAD_AUDIO_FIELDS: tuple[str, ...] = (
    "audio_codecs",
    "audio_profile",
    "audio_sample_rates",
    "audio_channels",
    "audio_bitrate_min",
)
SCHEMA_VERSION = 1
DEFAULT_PATH = DATA_DIR / "platform-specs.json"

MAX_RULE = 240
MAX_AGE_LIMIT = 3650
FRAME_WIDTH, FRAME_HEIGHT = 1080, 1920

_TOP_KEYS = frozenset(
    (
        "schema_version",
        "verified_on",
        "max_age_days",
        "platforms",
        "delivery",
        "safe_zones",
        "qa_gate",
    )
)
_ZONE_SIDES = ("top", "bottom", "left", "right")
_ZONE_KEYS = frozenset({"applies_to", "rows"})
_GATE_KEYS = frozenset({"id", "rule", "fields"})
_ZONE_ID = re.compile(r"[a-z0-9]+(_[a-z0-9]+)*")


@dataclass(frozen=True)
class GateRule:
    id: GateId
    rule: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class SafeZone:
    """Keep-out margins in pixels at 1080x1920; `rows` is empty for the derived universal zone."""

    name: str
    applies_to: tuple[str, ...]
    top: int
    bottom: int
    left: int
    right: int
    bottom_with_disclaimer: int | None
    right_below_y840: int | None
    confidence: Confidence
    rows: tuple[Row, ...]


def _pick_extreme(values: Sequence[FieldValue], largest: bool) -> FieldValue:
    pick = max if largest else min
    if isinstance(values[0], Size):
        sizes = cast("Sequence[Size]", values)
        return Size(pick(s.width for s in sizes), pick(s.height for s in sizes))
    return pick(cast("Sequence[float]", values))


def _common(values: Sequence[FieldValue]) -> FieldValue | None:
    if isinstance(values[0], Range):
        merged: Range | None = values[0]
        for other in cast("Sequence[Range]", values[1:]):
            merged = None if merged is None else merged.intersect(other)
        return merged
    lists = cast("Sequence[tuple[float | str, ...]]", values)
    kept = tuple(item for item in lists[0] if all(item in other for other in lists[1:]))
    return cast("FieldValue", kept) if kept else None


def _merge(spec: FieldSpec, values: Sequence[FieldValue]) -> FieldValue | None:
    """The strictest reading of several values; None when they cannot all hold."""
    if len(values) == 1:
        return values[0]
    match spec.merge:
        case "lowest" | "highest":
            return _pick_extreme(values, largest=spec.merge == "highest")
        case "agree":
            return values[0] if all(value == values[0] for value in values) else None
        case "all":
            return all(cast("Sequence[bool]", values))
        case "any":
            return any(cast("Sequence[bool]", values))
        case "intersect":
            return _common(values)


_CONFLICT = {
    "agree": "the field takes one value, but the rows differ",
    "intersect": "no value is accepted by all of the rows",
}


def _merge_rows(scope: str, rows: Sequence[Row]) -> dict[str, FieldValue]:
    by_field: dict[str, list[Row]] = {}
    for row in rows:
        by_field.setdefault(row.field, []).append(row)
    merged: dict[str, FieldValue] = {}
    for field, group in by_field.items():
        spec = SPEC_OF[field]
        result = _merge(spec, [row.value for row in group])
        if result is None:
            ids = ", ".join(row.source_id for row in group)
            fail(f"{scope}.{field}", f"rows {ids} cannot be merged: {_CONFLICT[spec.merge]}")
        merged[field] = result
        if len(group) > 1:
            LOG.debug("%s.%s merged from %d rows (%s)", scope, field, len(group), spec.merge)
    return merged


def _require_field(name: object) -> str:
    if not isinstance(name, str):
        raise ValueError(f"a field name must be a str, got {shown(name)}")
    if name not in FIELDS:
        raise PlatformSpecsError(f"{shown(name)} is not a known field")
    return name


def _field_names(fields: Iterable[str]) -> tuple[str, ...]:
    if isinstance(fields, str):
        raise ValueError(f"fields must be a collection of names, got the text {shown(fields)}")
    return tuple(_require_field(name) for name in fields)


class PlatformPreset:
    """The rows of one platform, or of the delivery recipe, merged field by field; a field with
    no row stays absent, so a checker can report it as unverified."""

    def __init__(self, name: str, rows: Iterable[Row]) -> None:
        self._name = require_text(name, "name")
        found = tuple(rows)
        stray = next(
            (row for row in found if not isinstance(row, Row) or row.field not in FIELDS), None
        )
        if stray is not None:
            raise ValueError(f"a preset holds rows of catalog fields, got {shown(stray)}")
        refuse_repeats(found)
        self._rows = in_catalog_order(found)
        self._merged = _merge_rows(self._name, self._rows)

    @property
    def name(self) -> str:
        return self._name

    @property
    def rows(self) -> tuple[Row, ...]:
        return self._rows

    def fields(self) -> tuple[str, ...]:
        """The fields that have at least one row, in catalog order."""
        return tuple(name for name in FIELDS if name in self._merged)

    def readings(self, field: str) -> tuple[Row, ...]:
        """Every row for the field, one per source, so a disagreement stays visible."""
        _require_field(field)
        return tuple(row for row in self._rows if row.field == field)

    def value(self, field: str) -> FieldValue | None:
        """The strictest reading of the field; None when no row states it."""
        return self._merged.get(_require_field(field))

    def absent(self, fields: Iterable[str]) -> tuple[str, ...]:
        """The given fields that no row states, in the order given."""
        return tuple(name for name in _field_names(fields) if name not in self._merged)

    def warn_only_sources(self, fields: Iterable[str]) -> tuple[str, ...]:
        """The ids of the pages behind warn-only rows of the given fields, in source order."""
        names = _field_names(fields)
        found = {row.source_id for row in self._rows if row.warn_only and row.field in names}
        return tuple(sorted(found, key=source_order))

    def without_warn_only(self) -> PlatformPreset:
        """The preset as the rows that can fail a file state it."""
        return PlatformPreset(self._name, (row for row in self._rows if not row.warn_only))

    def _typed(self, field: str, *kinds: Kind) -> FieldValue | None:
        spec = FIELDS[_require_field(field)]
        if spec.kind not in kinds:
            raise ValueError(f"{field} holds a {spec.kind}, which this accessor does not read")
        return self._merged.get(field)

    def number(self, field: str) -> float | None:
        return cast("float | None", self._typed(field, "number"))

    def flag(self, field: str) -> bool | None:
        return cast("bool | None", self._typed(field, "bool"))

    def text(self, field: str) -> str | None:
        return cast("str | None", self._typed(field, "text"))

    def texts(self, field: str) -> tuple[str, ...] | None:
        return cast("tuple[str, ...] | None", self._typed(field, "texts"))

    def numbers(self, field: str) -> tuple[float, ...] | None:
        return cast("tuple[float, ...] | None", self._typed(field, "numbers"))

    def range_of(self, field: str) -> Range | None:
        return cast("Range | None", self._typed(field, "range", "ratio_range"))

    def size_of(self, field: str) -> Size | None:
        return cast("Size | None", self._typed(field, "size"))

    def container_formats(self) -> tuple[str, ...] | None:
        return self.texts("container_formats")

    def moov_first(self) -> bool | None:
        return self.flag("moov_first")

    def edit_lists_allowed(self) -> bool | None:
        return self.flag("edit_lists_allowed")

    def video_codecs(self) -> tuple[str, ...] | None:
        return self.texts("video_codecs")

    def level_cap(self) -> float | None:
        return self.number("level_max")

    def fps_range(self) -> Range | None:
        return self.range_of("fps_range")

    def exact_size(self) -> Size | None:
        return self.size_of("size")

    def min_size(self) -> Size | None:
        return self.size_of("size_min")

    def max_size(self) -> Size | None:
        return self.size_of("size_max")

    def aspect_range(self) -> Range | None:
        return self.range_of("aspect_ratio_range")

    def closed_gop(self) -> bool | None:
        return self.flag("closed_gop")

    def keyframe_gap_s(self) -> float | None:
        return self.number("keyframe_gap_s")

    def colour_tags(self) -> ColourTagSpec | None:
        """The four tags together, or None unless every one of them has a row."""
        names = ("color_range", "color_primaries", "color_matrix", "color_transfer")
        tags = [self.text(name) for name in names]
        if any(tag is None for tag in tags):
            return None
        return ColourTagSpec(*cast("list[str]", tags))

    def audio_codecs(self) -> tuple[str, ...] | None:
        return self.texts("audio_codecs")

    def audio_sample_rates(self) -> tuple[int, ...] | None:
        rates = self.numbers("audio_sample_rates")
        return None if rates is None else tuple(round(rate) for rate in rates)

    def audio_channels(self) -> tuple[int, ...] | None:
        counts = self.numbers("audio_channels")
        return None if counts is None else tuple(round(count) for count in counts)

    def audio_bitrate_floor(self) -> int | None:
        floor = self.number("audio_bitrate_min")
        return None if floor is None else round(floor)

    def loudness_target(self) -> float | None:
        return self.number("loudness_target_lufs")

    def loudness_tolerance(self) -> float | None:
        return self.number("loudness_tolerance_lu")

    def true_peak_cap(self) -> float | None:
        return self.number("true_peak_max_dbtp")

    def duration_range(self) -> Range | None:
        return self.range_of("duration_s")

    def byte_cap(self) -> int | None:
        cap = self.number("file_size_max")
        return None if cap is None else round(cap)


def _weakest(rows: Iterable[Row]) -> Confidence:
    return min((row.confidence for row in rows), key=CONFIDENCES.index)


def _check_margins(margins: Mapping[str, int], where: str, what: str = "the margins") -> None:
    tallest = max(margins["bottom"], margins.get("bottom_with_disclaimer", 0))
    widest = max(margins["right"], margins.get("right_below_y840", 0))
    if margins["top"] + tallest >= FRAME_HEIGHT or margins["left"] + widest >= FRAME_WIDTH:
        fail(where, f"{what} leave no picture inside {FRAME_WIDTH}x{FRAME_HEIGHT}")
    # A partial margin that is narrower than the full one would contradict it.
    for partial, full in (("bottom_with_disclaimer", "bottom"), ("right_below_y840", "right")):
        if margins.get(partial, margins[full]) < margins[full]:
            fail(where, f"{partial} {margins[partial]} is smaller than {full} {margins[full]}")


def _combined_margins(zones: Iterable[SafeZone]) -> dict[str, int]:
    """The widest margin on each side over all zones; the disclaimer margin is left out, since
    it applies to ads with a disclaimer only."""
    found = tuple(zones)
    return {
        "top": max(zone.top for zone in found),
        "bottom": max(zone.bottom for zone in found),
        "left": max(zone.left for zone in found),
        "right": max(max(zone.right, zone.right_below_y840 or 0) for zone in found),
    }


def _read_zone(raw: object, name: str, verified_on: date) -> SafeZone:
    where = f"safe_zones.{name}"
    if _ZONE_ID.fullmatch(name) is None:
        fail("safe_zones", f"zone id {shown(name)} must be lower-case words joined by _")
    entry = object_of(raw, _ZONE_KEYS, where)
    applies = list_of(entry["applies_to"], "applies_to", where)
    platforms = tuple(choice_of(item, PLATFORMS, "applies_to item", where) for item in applies)
    if not platforms or len(set(platforms)) != len(platforms):
        fail(where, "applies_to must name at least one platform, each once")
    rows = in_catalog_order(read_rows(entry["rows"], where, ZONE_FIELDS, verified_on))
    stray = next((row for row in rows if row.warn_only), None)
    if stray is not None:
        fail(stray.id, "a safe-zone row cannot be warn-only: no check of the gate reads it")
    merged = _merge_rows(where, rows)
    missing = [side for side in _ZONE_SIDES if side not in merged]
    if missing:
        fail(where, f"needs a row for each side, missing {', '.join(missing)}")
    margins = {key: round(cast(float, value)) for key, value in merged.items()}
    _check_margins(margins, where)
    return SafeZone(
        name=name,
        applies_to=platforms,
        top=margins["top"],
        bottom=margins["bottom"],
        left=margins["left"],
        right=margins["right"],
        bottom_with_disclaimer=margins.get("bottom_with_disclaimer"),
        right_below_y840=margins.get("right_below_y840"),
        confidence=_weakest(rows),
        rows=rows,
    )


def _read_zones(raw: object, verified_on: date) -> dict[str, SafeZone]:
    if not isinstance(raw, dict) or not raw:
        fail("safe_zones", "must be an object with at least one zone")
    zones = {name: _read_zone(item, name, verified_on) for name, item in sorted(raw.items())}
    owner: dict[str, str] = {}
    for zone in zones.values():
        for platform in zone.applies_to:
            if platform in owner:
                fail("safe_zones", f"{platform} is in two zones: {owner[platform]} and {zone.name}")
            owner[platform] = zone.name
    _check_margins(_combined_margins(zones.values()), "safe_zones", "the margins of all zones")
    return zones


def _read_gate(raw: object) -> tuple[GateRule, ...]:
    rules: dict[str, GateRule] = {}
    for index, item in enumerate(list_of(raw, "qa_gate", "qa_gate")):
        entry = object_of(item, _GATE_KEYS, f"qa_gate[{index}]")
        gate_id = choice_of(entry["id"], GATE_IDS, "id", f"qa_gate[{index}]")
        where = f"qa_gate.{gate_id}"
        if gate_id in rules:
            fail(where, "the rule appears twice")
        listed = list_of(entry["fields"], "fields", where)
        names = tuple(line_of(name, "fields item", where, MAX_TEXT) for name in listed)
        unknown = [name for name in names if name not in FIELDS]
        if unknown:
            fail(where, f"fields {', '.join(unknown)} are not in the catalog")
        if len(set(names)) != len(names):
            fail(where, "fields names a field twice")
        rule = words_of(entry["rule"], "rule", where, MAX_RULE)
        rules[gate_id] = GateRule(cast(GateId, gate_id), rule, names)
    absent = [gate_id for gate_id in GATE_IDS if gate_id not in rules]
    if absent:
        fail("qa_gate", f"missing rules: {', '.join(absent)}")
    return tuple(rules[gate_id] for gate_id in GATE_IDS)


def _read_platforms(raw: object, verified_on: date) -> dict[str, PlatformPreset]:
    if not isinstance(raw, dict):
        fail("platforms", "must be an object")
    unknown = sorted(set(raw) - set(PLATFORMS))
    if unknown:
        fail("platforms", f"unknown platform {shown(unknown[0])}; known: {', '.join(PLATFORMS)}")
    absent = [name for name in PLATFORMS if name not in raw]
    if absent:
        fail("platforms", f"missing platform {absent[0]}")
    return {
        name: PlatformPreset(name, read_rows(raw[name], name, FIELDS, verified_on))
        for name in PLATFORMS
    }


def _check_sources(rows: Iterable[Row]) -> None:
    first_of: dict[str, Row] = {}
    for row in rows:
        first = first_of.setdefault(row.source_id, row)
        if first.source_url != row.source_url:
            fail(row.id, f"source {row.source_id} has another URL than in {first.id}")


@dataclass(frozen=True)
class PlatformSpecs:
    """The six platform presets, the delivery recipe, the safe zones and the QA gate rules, every
    number tied to a source and a date."""

    verified_on: date
    max_age_days: int
    presets: Mapping[str, PlatformPreset]
    delivery: PlatformPreset
    zones: Mapping[str, SafeZone]
    gate: tuple[GateRule, ...]

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> PlatformSpecs:
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {shown(path)}")
        try:
            text = read_capped_text(path)
        except (OSError, UnicodeDecodeError) as error:
            raise PlatformSpecsError(f"cannot read the platform specs {path}: {error}") from error
        return cls.from_text(text)

    @classmethod
    def from_text(cls, text: str) -> PlatformSpecs:
        if not isinstance(text, str):
            raise ValueError(f"text must be a str, got {shown(text)}")
        top = object_of(parse_json(text), _TOP_KEYS, "specs")
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            fail("schema_version", f"{shown(version)} is not supported, expected {SCHEMA_VERSION}")
        verified_on = date_of(top["verified_on"], "verified_on", "verified_on")
        max_age = top["max_age_days"]
        if not is_whole(max_age) or not 1 <= max_age <= MAX_AGE_LIMIT:
            fail(
                "max_age_days",
                f"must be a whole number of 1 to {MAX_AGE_LIMIT}, got {shown(max_age)}",
            )
        delivery_rows = read_rows(top["delivery"], DELIVERY, FIELDS, verified_on)
        specs = cls(
            verified_on=verified_on,
            max_age_days=max_age,
            presets=_read_platforms(top["platforms"], verified_on),
            delivery=PlatformPreset(DELIVERY, delivery_rows),
            zones=_read_zones(top["safe_zones"], verified_on),
            gate=_read_gate(top["qa_gate"]),
        )
        _check_sources(specs.rows())
        LOG.info(
            "platform specs read: %d platforms, %d zones, %d rows, verified %s",
            len(specs.presets),
            len(specs.zones),
            len(specs.rows()),
            verified_on,
        )
        return specs

    def platform_names(self) -> tuple[str, ...]:
        return tuple(self.presets)

    def platform(self, name: str) -> PlatformPreset:
        if not isinstance(name, str):
            raise ValueError(f"a platform name must be a str, got {shown(name)}")
        if name not in self.presets:
            known = ", ".join(self.presets)
            raise PlatformSpecsError(f"unknown platform {shown(name)}; known: {known}")
        return self.presets[name]

    def judged_preset(self, name: str) -> PlatformPreset:
        """The preset a file of the platform is judged by: for a delivery folder platform its own
        rows plus the recipe's size, pixel shape and frame rate, and its sound where the platform
        states none; for any other, its own rows."""
        preset = self.platform(name)
        if name not in UPLOAD_PLATFORMS:
            return preset
        taken = {(row.field, row.source_id) for row in preset.rows}
        stated = {row.field for row in preset.rows}
        extra = tuple(
            row
            for row in self.delivery.rows
            if (row.field in UPLOAD_RECIPE_FIELDS and (row.field, row.source_id) not in taken)
            or (row.field in UPLOAD_AUDIO_FIELDS and row.field not in stated)
        )
        return PlatformPreset(name, (*preset.rows, *extra))

    def safe_zone_for(self, platform: str) -> SafeZone | None:
        """The zone that covers the platform; None when no page states one for it."""
        self.platform(platform)
        return next((zone for zone in self.zones.values() if platform in zone.applies_to), None)

    def universal_safe_zone(self) -> SafeZone:
        """One keep-out box that clears every zone, as weakly sourced as its weakest zone."""
        zones = tuple(self.zones.values())
        margins = _combined_margins(zones)
        return SafeZone(
            name="universal",
            applies_to=(),
            top=margins["top"],
            bottom=margins["bottom"],
            left=margins["left"],
            right=margins["right"],
            bottom_with_disclaimer=None,
            right_below_y840=None,
            confidence=_weakest(row for zone in zones for row in zone.rows),
            rows=(),
        )

    def qa_gate(self) -> tuple[GateRule, ...]:
        return self.gate

    def rows(self) -> tuple[Row, ...]:
        """Every row of the file in a fixed order: platforms, delivery, then zones by name."""
        found = [row for preset in self.presets.values() for row in preset.rows]
        found += self.delivery.rows
        found += [row for zone in self.zones.values() for row in zone.rows]
        return tuple(found)

    def stale_rows(self, today: date) -> tuple[Row, ...]:
        """Rows fetched more than `max_age_days` before `today`; exactly that many days is fresh."""
        if not isinstance(today, date) or isinstance(today, datetime):
            raise ValueError(f"today must be a date, got {shown(today)}")
        stale = tuple(
            row for row in self.rows() if (today - row.fetched_on).days > self.max_age_days
        )
        if stale:
            LOG.warning(
                "%d row(s) are older than %d days on %s", len(stale), self.max_age_days, today
            )
        return stale

    def sources(self) -> tuple[Source, ...]:
        """The pages the rows cite, in source-id order."""
        by_id: dict[str, list[Row]] = {}
        for row in self.rows():
            by_id.setdefault(row.source_id, []).append(row)
        return tuple(
            Source(
                source_id=source_id,
                url=group[0].source_url,
                fetched_on=min(row.fetched_on for row in group),
                evidence="report" if any(row.evidence == "report" for row in group) else "page",
                rows=len(group),
            )
            for source_id, group in sorted(by_id.items(), key=lambda item: source_order(item[0]))
        )
