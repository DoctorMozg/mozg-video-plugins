"""Builders for platform spec documents, shared by the tests that read them."""

from __future__ import annotations

import copy
import json
import re
from contextlib import AbstractContextManager
from typing import Any

import pytest
from dvrkit.platform_specs import GATE_IDS, PLATFORMS, PlatformPreset, PlatformSpecs
from dvrkit.spec_fields import FIELDS, ZONE_FIELDS
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.spec_rows import Row

VERIFIED_ON = "2026-10-19"
KNOWN = ", ".join(PLATFORMS)
# One page per platform, so a document built here never cites one id with two URLs.
PLATFORM_SOURCE = {
    "instagram_reels": "S3",
    "facebook_reels": "S7",
    "tiktok": "S12",
    "youtube_shorts": "S15",
    "x": "S22",
    "linkedin": "S23",
}
SAMPLE_BY_KIND: dict[str, Any] = {
    "number": 5,
    "range": {"min": 1, "max": 9},
    "size": {"width": 1080, "height": 1920},
    "ratio_range": {"min": "9:16", "max": "16:9"},
    "text": "alpha",
    "texts": ["alpha", "beta"],
    "numbers": [48000, 44100],
    "bool": True,
}
GATE_FIELDS = {
    "container": ["container_formats", "moov_first"],
    "video": ["video_codecs", "fps_range", "size"],
    "gop": ["closed_gop", "keyframe_gap_s"],
    "color": ["color_range"],
    "audio": ["audio_codecs"],
    "decode": [],
    "loudness": ["loudness_target_lufs"],
    "size": ["file_size_max"],
}
MARGINS = {"top": 200, "bottom": 600, "left": 60, "right": 80}


def source_url(source_id: object) -> str:
    return f"https://docs.example.test/{str(source_id).lower()}"


def make_row(base: str = "fps_range", /, **changes: object) -> dict[str, Any]:
    """A valid row for a field of the catalog or of the zones; `changes` overrides any key."""
    spec = {**FIELDS, **ZONE_FIELDS}[base]
    source_id = changes.get("source_id", "S3")
    row: dict[str, Any] = {
        "field": base,
        "value": copy.deepcopy(SAMPLE_BY_KIND[spec.kind]),
        "unit": next(iter(spec.units), None),
        "evidence": "page",
        "source_id": source_id,
        "source_url": source_url(source_id),
        "quote": f"The page states {base}.",
        "confidence": "h",
        "fetched_on": VERIFIED_ON,
    }
    row.update(changes)
    return row


def make_zone(
    applies_to: tuple[str, ...] = ("instagram_reels",), /, **margins: object
) -> dict[str, Any]:
    """A zone with the four sides; `margins` overrides a side or adds a partial margin."""
    sides = {**MARGINS, **margins}
    rows = [make_row(name, value=value, source_id="S4") for name, value in sides.items()]
    return {"applies_to": list(applies_to), "rows": rows}


def make_gate() -> list[dict[str, Any]]:
    return [
        {"id": gate_id, "rule": f"The {gate_id} rule.", "fields": list(GATE_FIELDS[gate_id])}
        for gate_id in GATE_IDS
    ]


def make_doc(**changes: object) -> dict[str, Any]:
    """A valid document: six platforms with two rows each, a delivery row, one zone, the gate."""
    doc: dict[str, Any] = {
        "schema_version": 1,
        "verified_on": VERIFIED_ON,
        "max_age_days": 90,
        "platforms": {
            name: [
                make_row("fps_range", source_id=PLATFORM_SOURCE[name]),
                make_row("closed_gop", source_id=PLATFORM_SOURCE[name]),
            ]
            for name in PLATFORMS
        },
        "delivery": [make_row("container_formats", value=["mp4"], source_id="S30")],
        "safe_zones": {"zone_one": make_zone()},
        "qa_gate": make_gate(),
    }
    doc.update(changes)
    return doc


def without(mapping: dict[str, Any], key: str) -> dict[str, Any]:
    return {name: value for name, value in mapping.items() if name != key}


def with_rows(*rows: object, platform: str = "instagram_reels") -> dict[str, Any]:
    """A valid document whose rows for one platform are exactly these."""
    doc = make_doc()
    doc["platforms"][platform] = list(rows)
    return doc


def with_delivery(*rows: dict[str, Any]) -> dict[str, Any]:
    return make_doc(delivery=list(rows))


def with_zones(**zones: object) -> dict[str, Any]:
    return make_doc(safe_zones=zones)


def text_of(doc: dict[str, Any]) -> str:
    return json.dumps(doc)


def load(doc: dict[str, Any]) -> PlatformSpecs:
    return PlatformSpecs.from_text(text_of(doc))


def specs_with(*rows: dict[str, Any], platform: str = "instagram_reels") -> PlatformSpecs:
    return load(with_rows(*rows, platform=platform))


def preset_of(*rows: dict[str, Any], platform: str = "instagram_reels") -> PlatformPreset:
    return specs_with(*rows, platform=platform).platform(platform)


def row_of(base: str = "fps_range", /, **changes: object) -> Row:
    """The one row a platform ends up with when it is given this row."""
    return preset_of(make_row(base, **changes)).rows[0]


def row_id(field: str, source_id: str = "S3", scope: str = "instagram_reels") -> str:
    """The regex that matches the row id an error message starts with."""
    return re.escape(f"{scope}.{field}[{source_id}]")


def refuses(pattern: str) -> AbstractContextManager[pytest.ExceptionInfo[PlatformSpecsError]]:
    """Expects a PlatformSpecsError whose message starts with this regex."""
    return pytest.raises(PlatformSpecsError, match="^" + pattern)
