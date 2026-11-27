"""Test doubles for the gate: a file given as numbers and the presets to judge it by."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

import platform_docs as pdocs
from dvrkit.deliver import Loudness
from dvrkit.mp4_boxes import EditEntry, Mp4Layout, TopBox, Track, UuidBox
from dvrkit.platform_specs import GATE_IDS, GateRule, PlatformPreset, PlatformSpecs
from dvrkit.probe import AudioFacts, MediaFacts, Rate, VideoFacts
from dvrkit.verify_checks import QualityGate
from dvrkit.verify_model import CheckResult, DecodeResult, Finding, MeasureError, OpenGop
from dvrkit.verify_ruling import Ruling, Subject

PLATFORM = "instagram_reels"
# The gate as the committed data lists it; a test keeps this and the data in step.
GATE_FIELDS: dict[str, list[str]] = {
    "container": ["container_formats", "moov_first", "edit_lists_allowed", "extra_tracks_allowed"],
    "video": [
        "video_codecs",
        "video_profile",
        "pix_fmt",
        "scan_type",
        "pixel_aspect_ratio",
        "frame_rate_mode",
        "level_max",
        "fps_range",
        "size",
        "size_min",
        "size_max",
        "aspect_ratio_range",
    ],
    "gop": ["closed_gop", "keyframe_gap_s"],
    "color": ["color_range", "color_primaries", "color_matrix", "color_transfer"],
    "audio": [
        "audio_codecs",
        "audio_profile",
        "audio_sample_rates",
        "audio_channels",
        "audio_bitrate_min",
    ],
    "decode": [],
    "loudness": ["loudness_target_lufs", "loudness_tolerance_lu", "true_peak_max_dbtp"],
    "size": ["file_size_max", "file_size_min", "duration_s"],
}

VIDEO = VideoFacts(
    codec="h264",
    profile="High",
    level=40,
    width=1080,
    height=1920,
    sample_aspect_ratio=Rate(1, 1),
    pix_fmt="yuv420p",
    bit_depth=8,
    r_frame_rate=Rate(30, 1),
    avg_frame_rate=Rate(30, 1),
    frames=90,
    frames_counted=True,
    duration_s=3.0,
    bit_rate=5_000_000,
    colour_range="tv",
    colour_primaries="bt709",
    colour_transfer="bt709",
    colour_space="bt709",
    field_order="progressive",
)
AUDIO = AudioFacts(
    codec="aac",
    profile="LC",
    sample_rate=48000,
    channels=2,
    channel_layout="stereo",
    bit_rate=192_000,
    duration_s=3.0,
)
FACTS = MediaFacts(
    path=Path("clip.mp4"),
    kind="video",
    container="mov,mp4,m4a,3gp,3g2,mj2",
    duration_s=3.0,
    size_bytes=2_000_000,
    video=VIDEO,
    audio=AUDIO,
    video_streams=1,
    audio_streams=1,
)
LAYOUT = Mp4Layout(
    size_bytes=2_000_000,
    major_brand="isom",
    minor_version=512,
    compatible_brands=("isom", "mp41"),
    top_boxes=(TopBox("ftyp", 0, 24), TopBox("moov", 24, 800), TopBox("mdat", 824, 1_999_000)),
    top_box_count=3,
    moov_offset=24,
    mdat_offset=824,
    media_start=832,
    tracks=(Track(0, 1, "vide", "avc1"), Track(1, 2, "soun", "mp4a")),
)
HEALTHY: dict[str, object] = {
    "facts": FACTS,
    "layout": LAYOUT,
    "keyframes": (0.0, 2.0),
    "open_gop": OpenGop(False, "x264 wrote open_gop=0"),
    "decode": DecodeResult(0),
    "loudness": Loudness(integrated=-14.0, true_peak=-1.5),
}


@dataclass
class FakeMeasures:
    """A file given as values; a value that is an exception is raised, and the calls are counted."""

    values: dict[str, object] = field(default_factory=lambda: dict(HEALTHY))
    calls: Counter[str] = field(default_factory=Counter)

    def _get(self, name: str) -> object:
        self.calls[name] += 1
        value = self.values[name]
        if isinstance(value, Exception):
            raise value
        return value

    def facts(self) -> MediaFacts:
        return cast("MediaFacts", self._get("facts"))

    def layout(self) -> Mp4Layout:
        return cast("Mp4Layout", self._get("layout"))

    def keyframes(self) -> tuple[float, ...]:
        return cast("tuple[float, ...]", self._get("keyframes"))

    def open_gop(self) -> OpenGop:
        return cast("OpenGop", self._get("open_gop"))

    def decode(self) -> DecodeResult:
        return cast("DecodeResult", self._get("decode"))

    def loudness(self) -> Loudness:
        return cast("Loudness", self._get("loudness"))


def measures(**changes: object) -> FakeMeasures:
    """The healthy file with some measurements replaced; an exception value makes it fail."""
    return FakeMeasures({**HEALTHY, **changes})


def cannot(reason: str) -> MeasureError:
    return MeasureError(reason)


def video(**changes: object) -> VideoFacts:
    return replace(VIDEO, **changes)  # type: ignore[arg-type]


def audio(**changes: object) -> AudioFacts:
    return replace(AUDIO, **changes)  # type: ignore[arg-type]


def facts(**changes: object) -> MediaFacts:
    return replace(FACTS, **changes)  # type: ignore[arg-type]


def layout(**changes: object) -> Mp4Layout:
    return replace(LAYOUT, **changes)  # type: ignore[arg-type]


def facts_with(video_changes: Mapping[str, object] | None = None, **changes: object) -> MediaFacts:
    """Facts of the healthy file with the picture changed in the given ways."""
    return facts(video=video(**(video_changes or {})), **changes)


def edit_track(kind: str = "vide", entries: int = 1) -> Track:
    edits = tuple(EditEntry(1000, 0, 1.0) for _ in range(entries))
    return Track(0, 1, kind, "avc1", edit_lists=(edits,))


def uuid_box(parent: str = "moov") -> UuidBox:
    return UuidBox(parent, "00" * 16, 24)


def row(field_name: str, value: object, **changes: object) -> dict[str, Any]:
    """A row for a field of the catalog; the value is in the field's base unit."""
    return pdocs.make_row(field_name, value=value, **changes)


Rows = list[dict[str, Any]]
FPS_ROW = row("fps_range", {"min": 30, "max": 60})
COLOUR_ROWS = [
    row("color_range", "tv"),
    row("color_primaries", "bt709"),
    row("color_matrix", "bt709"),
    row("color_transfer", "bt709"),
]
LOUDNESS_ROWS = [
    row("loudness_target_lufs", -14),
    row("loudness_tolerance_lu", 1),
    row("true_peak_max_dbtp", -1),
]


def preset_of(*rows: dict[str, Any]) -> PlatformPreset:
    """A preset of these rows; one row of a field no check reads keeps it from being empty."""
    return pdocs.preset_of(*rows, row("reencodes_uploads", True), platform=PLATFORM)


def gate_rules(fields: Mapping[str, list[str]] = GATE_FIELDS) -> tuple[GateRule, ...]:
    gate = [
        {"id": gate_id, "rule": f"The {gate_id} rule.", "fields": list(fields[gate_id])}
        for gate_id in GATE_IDS
    ]
    text = json.dumps(pdocs.make_doc(qa_gate=gate))
    return PlatformSpecs.from_text(text).qa_gate()


def gate_for(*rows: dict[str, Any], on: FakeMeasures | None = None) -> QualityGate:
    return QualityGate(PLATFORM, preset_of(*rows), gate_rules(), on or measures())


def ruling(
    check_id: str = "video", *rows: dict[str, Any], on: FakeMeasures | None = None
) -> Ruling:
    """A fresh collector of findings for one check, with the healthy file unless `on` is given."""
    gate = {gate_id: tuple(names) for gate_id, names in GATE_FIELDS.items()}
    return Ruling(Subject(PLATFORM, preset_of(*rows), gate, on or measures()), check_id)


def judged(check_id: str, *rows: dict[str, Any], on: FakeMeasures | None = None) -> CheckResult:
    """One check of the gate, run on the healthy file (or `on`) against the given rows."""
    return gate_for(*rows, on=on).check(check_id)


def verdicts(result: CheckResult) -> dict[str, str]:
    """Each finding's code and level, for a compact comparison."""
    return {finding.code: finding.level.value for finding in result.findings}


def only(result: CheckResult, code: str) -> Finding:
    """The one finding with this code."""
    found = [finding for finding in result.findings if finding.code == code]
    assert len(found) == 1, f"{code}: {len(found)} findings among {verdicts(result)}"
    return found[0]
