"""Plan values and plan documents for the tests of the conform model; each call builds new ones."""

from __future__ import annotations

import copy
import json
from typing import Any

from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import (
    AudioTrack,
    Caption,
    InsertPlacement,
    ManifestRef,
    Marker,
    MediaFile,
    PreparedRef,
    ProjectInfo,
    Segment,
    Skipped,
    StemPlacement,
)
from dvrkit.manifest_checks import Finding

HASH = "a" * 64
OTHER_HASH = "b" * 64


def manifest_ref(**changes: Any) -> ManifestRef:  # noqa: ANN401
    fields: dict[str, Any] = {"path": "/work/manifest.json", "sha256": HASH, "manifest_id": "mf-1"}
    return ManifestRef(**{**fields, **changes})


def prepared_ref(**changes: Any) -> PreparedRef:  # noqa: ANN401
    fields: dict[str, Any] = {"path": "/work/prepare_report.json", "sha256": OTHER_HASH}
    return PreparedRef(**{**fields, **changes})


def project(**changes: Any) -> ProjectInfo:  # noqa: ANN401
    fields: dict[str, Any] = {
        "name": "Harbour",
        "timeline_fps": 24,
        "width": 720,
        "height": 1280,
        "audio_rate": 48000,
    }
    return ProjectInfo(**{**fields, **changes})


def picture_file(**changes: Any) -> MediaFile:  # noqa: ANN401
    """A 97 frame clip of 24N+1 frames with sound, listed as the file of shot s01."""
    fields: dict[str, Any] = {
        "key": "shot:s01",
        "path": "/work/media/s01.mov",
        "sha256": HASH,
        "bytes": 4096,
        "kind": "video",
        "frames": 97,
        "fps": "24/1",
        "width": 720,
        "height": 1280,
        "has_audio": True,
        "audio_codec": "pcm_s16le",
        "audio_rate": 48000,
    }
    return MediaFile(**{**fields, **changes})


def sound_file(**changes: Any) -> MediaFile:  # noqa: ANN401
    """A WAV, listed as the file of stem bed."""
    fields: dict[str, Any] = {
        "key": "stem:bed",
        "path": "/work/media/bed.wav",
        "sha256": OTHER_HASH,
        "bytes": 9000,
        "kind": "audio",
        "has_audio": True,
        "audio_codec": "pcm_s16le",
        "audio_rate": 48000,
    }
    return MediaFile(**{**fields, **changes})


def shot_segment(**changes: Any) -> Segment:  # noqa: ANN401
    """Shot s01 placed for 96 frames from the start."""
    fields: dict[str, Any] = {
        "kind": "shot",
        "shot_id": "s01",
        "scene_id": "sc1",
        "media_key": "shot:s01",
        "start_frame": 0,
        "frames": 96,
        "source_in": 0,
        "source_out": 96,
    }
    return Segment(**{**fields, **changes})


def gap_segment(**changes: Any) -> Segment:  # noqa: ANN401
    """Shot s02 missing for 96 frames after s01, where a hold was wanted."""
    fields: dict[str, Any] = {
        "kind": "gap",
        "shot_id": "s02",
        "scene_id": "sc1",
        "start_frame": 96,
        "frames": 96,
        "reason": "status_missing",
        "wanted_fallback": "hold",
    }
    return Segment(**{**fields, **changes})


def insert_file(**changes: Any) -> MediaFile:  # noqa: ANN401
    """A 49 frame clip with sound, listed as the file of insert i01."""
    return picture_file(
        **{"key": "shot:i01", "path": "/work/media/i01.mov", "frames": 49, **changes}
    )


def insert_placement(**changes: Any) -> InsertPlacement:  # noqa: ANN401
    """Insert i01 on V2 for 48 frames from frame 24, over the shots, its own sound not played."""
    fields: dict[str, Any] = {
        "shot_id": "i01",
        "scene_id": "sc1",
        "media_key": "shot:i01",
        "track": 2,
        "start_frame": 24,
        "frames": 48,
        "source_in": 0,
        "source_out": 48,
        "sound": "under",
        "sound_track": None,
    }
    return InsertPlacement(**{**fields, **changes})


def insert_lane(**changes: Any) -> AudioTrack:  # noqa: ANN401
    """The first lane of the sound that `add` inserts bring, on A3 after the music on A2."""
    fields: dict[str, Any] = {"index": 3, "kind": "insert", "lane": 0}
    return AudioTrack(**{**fields, **changes})


def skipped_insert(**changes: Any) -> Skipped:  # noqa: ANN401
    fields: dict[str, Any] = {
        "shot_id": "i09",
        "scene_id": "sc1",
        "reason": "insert_past_end",
        "insert": True,
    }
    return Skipped(**{**fields, **changes})


def insert_plan(**changes: Any) -> ConformPlan:  # noqa: ANN401
    """`make_plan` with insert i01 over its pictures, picture only."""
    fields: dict[str, Any] = {
        "media": (picture_file(), sound_file(), insert_file()),
        "inserts": (insert_placement(),),
    }
    return make_plan(**{**fields, **changes})


def skipped_shot(**changes: Any) -> Skipped:  # noqa: ANN401
    fields: dict[str, Any] = {"shot_id": "s03", "scene_id": "sc2", "reason": "status_planned"}
    return Skipped(**{**fields, **changes})


def music_track(**changes: Any) -> AudioTrack:  # noqa: ANN401
    fields: dict[str, Any] = {"index": 2, "kind": "music", "lane": 0}
    return AudioTrack(**{**fields, **changes})


def bed_stem(**changes: Any) -> StemPlacement:  # noqa: ANN401
    """The bed under all 192 frames, at gain -14 dB."""
    fields: dict[str, Any] = {
        "stem_id": "bed",
        "kind": "music",
        "media_key": "stem:bed",
        "track": 2,
        "start_frame": 0,
        "source_in": 0,
        "source_out": 192,
        "gain_db": -14.0,
        "duck_priority": 2,
    }
    return StemPlacement(**{**fields, **changes})


def caption(**changes: Any) -> Caption:  # noqa: ANN401
    fields: dict[str, Any] = {
        "cue_id": "line",
        "start_frame": 10,
        "end_frame": 80,
        "text": "Hello.",
    }
    return Caption(**{**fields, **changes})


def marker(**changes: Any) -> Marker:  # noqa: ANN401
    fields: dict[str, Any] = {
        "frame": 96,
        "color": "Red",
        "name": "GAP s02",
        "note": "status missing",
        "duration": 96,
    }
    return Marker(**{**fields, **changes})


def finding(level: str = "warn", **changes: Any) -> Finding:  # noqa: ANN401
    fields: dict[str, Any] = {
        "level": level,
        "code": "status_missing",
        "path": "/shots/1",
        "message": "shot s02 has no file",
    }
    return Finding(**{**fields, **changes})


def make_plan(**changes: Any) -> ConformPlan:  # noqa: ANN401
    """A plan of 192 frames at 24 fps: s01 placed, s02 a gap, one stem, one caption, one marker."""
    fields: dict[str, Any] = {
        "created_at": "2026-10-19T09:30:00Z",
        "manifest": manifest_ref(),
        "prepared": prepared_ref(),
        "project": project(),
        "media": (picture_file(), sound_file()),
        "segments": (shot_segment(), gap_segment()),
        "skipped": (skipped_shot(),),
        "audio_tracks": (music_track(),),
        "stems": (bed_stem(),),
        "captions": (caption(),),
        "markers": (marker(),),
        "findings": (finding(),),
    }
    return ConformPlan(**{**fields, **changes})


# s02 dissolves in from s01 over 2 frames: one before the cut from its head, one from s01's tail.
SECOND_TAKE = picture_file(key="shot:s02", path="/work/media/s02.mov", frames=120)


def dissolving(frames: int, **second: Any) -> ConformPlan:  # noqa: ANN401
    """The plan with s02 placed after s01 and dissolving in from it."""
    fields: dict[str, Any] = {
        "shot_id": "s02",
        "media_key": "shot:s02",
        "start_frame": 96,
        "source_in": 12,
        "source_out": 108,
        "dissolve_in": frames,
    }
    segments = (shot_segment(), shot_segment(**{**fields, **second}))
    return make_plan(media=(picture_file(), SECOND_TAKE, sound_file()), segments=segments)


def empty_plan(**changes: Any) -> ConformPlan:  # noqa: ANN401
    """A plan with nothing on the timeline."""
    fields: dict[str, Any] = {
        "created_at": "2026-10-19T09:30:00Z",
        "manifest": manifest_ref(),
        "prepared": None,
        "project": project(),
    }
    return ConformPlan(**{**fields, **changes})


def plan_document(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    """The JSON document of `make_plan`, a plain dict a test can break in one place."""
    document: dict[str, Any] = json.loads(make_plan().to_json())
    document.update(changes)
    return document


def edited(document: dict[str, Any], pointer: str, value: object) -> dict[str, Any]:
    """A copy of the document with the member at the JSON Pointer replaced by `value`."""
    clone = copy.deepcopy(document)
    parent = clone
    *route, last = pointer.strip("/").split("/")
    for step in route:
        parent = parent[int(step)] if isinstance(parent, list) else parent[step]
    if isinstance(parent, list):
        parent[int(last)] = value
    else:
        parent[last] = value
    return clone


def without(document: dict[str, Any], pointer: str) -> dict[str, Any]:
    """A copy of the document with the member at the JSON Pointer removed."""
    clone = copy.deepcopy(document)
    parent = clone
    *route, last = pointer.strip("/").split("/")
    for step in route:
        parent = parent[int(step)] if isinstance(parent, list) else parent[step]
    del parent[last]
    return clone


def text_of(document: object) -> str:
    return json.dumps(document)
