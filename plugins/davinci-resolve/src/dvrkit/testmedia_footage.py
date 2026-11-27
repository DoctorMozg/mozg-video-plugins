"""The footage dataset: camera-like clips, an inventory and a skeleton of footage shots."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from dvrkit.manifest_bind_document import contract_version
from dvrkit.testmedia_dataset import ClipJob, Finding, IndexRow, require_clips, stamp
from dvrkit.testmedia_kinds import (
    ClipKind,
    ClipPlan,
    Palette,
    Scale,
    kind_named,
    plan_clip,
    require_scale,
)
from dvrkit.testmedia_maker import MadeClip

NAME = "footage"
MANIFEST_ID = "skeleton-footage"
TIMELINE_FPS = 30
AUDIO_RATE = 48000
KIND = "footage-like"
INVENTORY_NAME = "inventory.json"
COLOUR: Finding = ("warn", "colour_untagged")
AAC: Finding = ("warn", "aac_audio")


@dataclass(frozen=True)
class Camera:
    """A source clip; `factor` is its length as a share of the standard length of the scale."""

    clip_id: str
    title: str
    palette: Palette
    factor: float

    @property
    def file(self) -> str:
        return f"{self.clip_id}.mp4"


@dataclass(frozen=True)
class Take:
    """A planned shot: a range of one source clip, in shares of that clip's length."""

    shot_id: str
    scene_id: str
    clip_id: str
    start: float
    end: float


CAMERAS = (
    Camera("cam_a01", "Camera A, clip 1", Palette("0x4a4338", "0x8c7a5e"), 1.0),
    Camera("cam_a02", "Camera A, clip 2", Palette("0x3f4538", "0x7f8c5e"), 0.8),
    Camera("cam_b01", "Camera B, clip 1", Palette("0x38434a", "0x5e7a8c"), 1.2),
    Camera("cam_b02", "Camera B, clip 2", Palette("0x4a3846", "0x8c5e82"), 0.6),
)
# cam_c01 is on no card yet; f05 runs past the end of its clip on purpose.
TAKES = (
    Take("f01", "cam-a", "cam_a01", 0.0, 0.5),
    Take("f02", "cam-a", "cam_a01", 0.5, 1.0),
    Take("f03", "cam-a", "cam_a02", 0.25, 0.75),
    Take("f04", "cam-b", "cam_b01", 0.0, 1.0),
    Take("f05", "cam-b", "cam_b02", 0.5, 1.5),
    Take("f06", "cam-c", "cam_c01", 0.0, 0.5),
)


def _kind_of(camera: Camera) -> ClipKind:
    return replace(kind_named(KIND), title=camera.title, palette=camera.palette)


def _plan_of(camera: Camera, scale: Scale) -> ClipPlan:
    seconds = round(scale.default_seconds * camera.factor, 6)
    return plan_clip(_kind_of(camera), scale, seconds)


def _camera(clip_id: str) -> Camera | None:
    return next((camera for camera in CAMERAS if camera.clip_id == clip_id), None)


def _length(take: Take, scale: Scale) -> float:
    """The length the take's range is a share of: its clip's, or the standard one without a clip."""
    camera = _camera(take.clip_id)
    return scale.default_seconds if camera is None else _plan_of(camera, scale).video_seconds


def _range(take: Take, scale: Scale) -> tuple[float, float]:
    length = _length(take, scale)
    return round(take.start * length, 6), round(take.end * length, 6)


def _frames(seconds: float) -> int:
    return round(seconds * TIMELINE_FPS)


def _shot_document(order: int, take: Take, scale: Scale) -> dict[str, object]:
    start, end = _range(take, scale)
    return {
        "shot_id": take.shot_id,
        "scene_id": take.scene_id,
        "order": order,
        "origin": "footage",
        "status": "planned",
        "planned_s": round(end - start, 6),
        "clip_id": take.clip_id,
        "in_s": start,
        "out_s": end,
        "audio_content": "ambience",
    }


def skeleton_document(scale: Scale | str) -> dict[str, object]:
    chosen = require_scale(scale)
    width, height = _plan_of(CAMERAS[0], chosen).size
    return {
        "contract_version": contract_version(),
        "manifest_id": MANIFEST_ID,
        "created_at": stamp(0),
        "project": {
            "name": "Footage sample",
            "timeline_fps": TIMELINE_FPS,
            "width": width,
            "height": height,
            "audio_rate": AUDIO_RATE,
            "disclosure": {"ai_generated": False},
        },
        "shots": [_shot_document(order, take, chosen) for order, take in enumerate(TAKES, start=1)],
    }


def inventory_document(made: Mapping[str, MadeClip]) -> dict[str, object]:
    require_clips(made, [camera.file for camera in CAMERAS])
    return {
        "clips": [
            {
                "clip_id": camera.clip_id,
                "file": camera.file,
                "duration_s": round(made[camera.file].facts.seconds, 3),
            }
            for camera in CAMERAS
        ]
    }


def _spans(camera: Camera, scale: Scale) -> list[tuple[str, int, int]]:
    """The shots on a clip with the source frames their ranges come to."""
    spans = []
    for take in TAKES:
        if take.clip_id == camera.clip_id:
            start, end = _range(take, scale)
            spans.append((take.shot_id, _frames(start), _frames(end)))
    return spans


def _bind_sentence(camera: Camera, scale: Scale) -> tuple[str, str]:
    """The status of the shots on a clip and what bind should say about them."""
    frames = _plan_of(camera, scale).frames
    spans = _spans(camera, scale)
    past = [(shot, end) for shot, _, end in spans if end > frames]
    if past:
        shot, end = past[0]
        return "refused", (
            f"refused: source_range_invalid, {shot} ends at frame {end} and the clip has {frames}"
        )
    listed = ", ".join(f"{shot} frames {start}-{end}" for shot, start, end in spans)
    hashed = "; the file is hashed once" if len(spans) > 1 else ""
    return "ok", f"ok: {listed} of {frames}{hashed}"


class Footage:
    """Four camera clips cut into six shots, one of which cannot be bound and one has no clip."""

    name = NAME
    summary = (
        "Footage for the chain: four camera-like clips, an inventory of them and a skeleton "
        "whose shots are planned ranges of those clips. One shot reaches past the end of its "
        "clip and one asks for a clip that has not been copied yet."
    )

    def jobs(self, scale: Scale | str) -> list[ClipJob]:
        chosen = require_scale(scale)
        return [ClipJob(camera.file, _plan_of(camera, chosen)) for camera in CAMERAS]

    def documents(self, scale: Scale, made: Mapping[str, MadeClip]) -> dict[str, object]:
        return {
            INVENTORY_NAME: inventory_document(made),
            "skeleton.json": skeleton_document(scale),
        }

    def rows(self, scale: Scale | str) -> list[IndexRow]:
        chosen = require_scale(scale)
        rows = [self._camera_row(camera, chosen) for camera in CAMERAS]
        rows.extend(self._unbound_row(take) for take in TAKES if _camera(take.clip_id) is None)
        return rows

    def notes(self, scale: Scale) -> list[str]:
        return [
            "`inventory.json` lists each clip with its id, file name and length. A shot finds its "
            "clip by `clip_id`, which is the file name without its extension.",
            "In `skeleton.json` the range of a shot is `in_s` to `out_s` in seconds of the source "
            "clip; bind turns them into source frames at the rate of the clip.",
        ]

    @staticmethod
    def _camera_row(camera: Camera, scale: Scale) -> IndexRow:
        plan = _plan_of(camera, scale)
        shots = [take.shot_id for take in TAKES if take.clip_id == camera.clip_id]
        status, bind = _bind_sentence(camera, scale)
        return IndexRow(
            shot_id=", ".join(shots),
            file=camera.file,
            tests=f"{camera.title}, {plan.video_seconds:g} s: {plan.caption}.",
            probe=(COLOUR, AAC),
            shot_status=status,
            bind=bind,
            prepare="AAC sound to PCM",
            kind=KIND,
        )

    @staticmethod
    def _unbound_row(take: Take) -> IndexRow:
        return IndexRow(
            shot_id=take.shot_id,
            file=None,
            tests=f"Asks for {take.clip_id}, a clip that is on no card yet.",
            probe=(),
            shot_status="planned",
            bind="stays planned: a clip that was not copied yet is not missing",
            prepare="nothing: there is no file",
        )
