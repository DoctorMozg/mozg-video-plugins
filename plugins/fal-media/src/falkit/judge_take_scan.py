"""The scan of one take as a whole: how long it is, and every event found in its frames."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from falkit.fetch_process import ProcessRunner
from falkit.judge_raster import Raster, RasterError, decode_raster
from falkit.judge_scan import EVENT_KINDS, EventKind, ScanEvent, scan_frames
from falkit.motion_thresholds import MotionThresholds
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

_EVENT_KEYS = ("kind", "from_frame", "to_frame", "from_s", "to_s", "score")
# Version 2 looks for impact onsets; a stored scan without the key is of version 1, which did not.
SCAN_VERSION = 2
_KINDS_OF = {1: tuple(kind for kind in EVENT_KINDS if kind != "impact"), 2: EVENT_KINDS}


class ScanDocumentError(ValueError):
    """A stored scan that is not one this version wrote; the message says what is wrong."""


@dataclass(frozen=True)
class TakeScan:
    """What the scan measured in a take; `times` holds the time of every frame from the first."""

    frames: int
    fps: float | None
    duration_s: float
    times: tuple[float, ...]
    events: tuple[ScanEvent, ...]
    thresholds_version: str
    thresholds_source: str
    scan_version: int = 1

    @property
    def impact_looked_for(self) -> bool:
        """False for a scan kept by an older version: its lack of impact onsets proves nothing."""
        return self.scan_version >= 2

    def events_of(self, *kinds: str) -> tuple[ScanEvent, ...]:
        return tuple(event for event in self.events if event.kind in kinds)

    def as_document(self, *, with_times: bool) -> dict[str, object]:
        """The scan as JSON: the times of the frames only when they are to be read back."""
        document: dict[str, object] = {
            "scan_version": self.scan_version,
            "frames": self.frames,
            "fps": None if self.fps is None else round(self.fps, 3),
            "duration_s": round(self.duration_s, 3),
            "events": [event_document(event) for event in self.events],
            "thresholds": {"version": self.thresholds_version, "source": self.thresholds_source},
        }
        if with_times:
            document["times"] = list(self.times)
        return document


def event_document(event: ScanEvent) -> dict[str, object]:
    return {
        "kind": event.kind,
        "from_frame": event.from_frame,
        "to_frame": event.to_frame,
        "from_s": event.from_s,
        "to_s": event.to_s,
        "score": event.score,
    }


def _fine_raster(
    video: Path, runner: ProcessRunner, limits: MotionThresholds, coarse: Raster
) -> Raster:
    impact = limits.impact
    fine = decode_raster(video, runner, impact.raster_width, impact.raster_height)
    times = [frame.seconds for frame in fine.frames]
    if times != [frame.seconds for frame in coarse.frames]:
        raise RasterError(
            f"ffmpeg decoded {quoted(video.name)} into {len(times)} frames for the impact pass "
            f"and {len(coarse.frames)} for the scan, or at other times"
        )
    return fine


def scan_take(video: Path, runner: ProcessRunner, limits: MotionThresholds) -> TakeScan:
    """Decodes every frame of the take twice, at the scan's size and at the finer impact size,
    and measures them; a calm take has no events."""
    if not isinstance(limits, MotionThresholds):
        raise ValueError(f"limits must be MotionThresholds, got {quoted(limits)}")
    raster = decode_raster(video, runner, limits.raster_width, limits.raster_height)
    fine = _fine_raster(video, runner, limits, raster)
    events = scan_frames(raster.frames, limits, fine.frames)
    return TakeScan(
        frames=len(raster.frames),
        fps=raster.fps,
        duration_s=raster.duration_s,
        times=tuple(frame.seconds for frame in raster.frames),
        events=events,
        thresholds_version=limits.version,
        thresholds_source=limits.source,
        scan_version=SCAN_VERSION,
    )


def _number(body: Mapping[str, object], key: str, where: str) -> float:
    value = body.get(key)
    if not is_number(value):
        raise ScanDocumentError(f"{where}/{key} must be a number, got {quoted(value)}")
    return float(value)


def _whole(body: Mapping[str, object], key: str, where: str) -> int:
    value = body.get(key)
    if not is_whole(value) or value < 1:
        raise ScanDocumentError(f"{where}/{key} must be a whole number from 1, got {quoted(value)}")
    return int(value)


def _event(raw: object, where: str, frames: int, version: int) -> ScanEvent:
    if not isinstance(raw, Mapping) or sorted(raw) != sorted(_EVENT_KEYS):
        raise ScanDocumentError(f"{where} must be an object with {', '.join(_EVENT_KEYS)}")
    kind, kinds = raw["kind"], _KINDS_OF[version]
    if not isinstance(kind, str) or kind not in kinds:
        raise ScanDocumentError(
            f"{where}/kind must be one of {', '.join(kinds)} in a scan of version {version}"
        )
    first, last = _whole(raw, "from_frame", where), _whole(raw, "to_frame", where)
    if not first <= last <= frames:
        raise ScanDocumentError(f"{where} names frames {first} to {last} of {frames}")
    return ScanEvent(
        kind=cast("EventKind", kind),
        from_frame=first,
        to_frame=last,
        from_s=_number(raw, "from_s", where),
        to_s=_number(raw, "to_s", where),
        score=_number(raw, "score", where),
    )


def _version(document: Mapping[str, object]) -> int:
    version = document.get("scan_version", 1)
    if not is_whole(version) or version not in _KINDS_OF:
        raise ScanDocumentError(
            f"scan/scan_version must be 1 or {SCAN_VERSION}, got {quoted(version)}: "
            "a newer falkit may have written it"
        )
    return int(version)


def scan_from_document(document: object) -> TakeScan:
    """The scan that `as_document(with_times=True)` wrote; anything else is refused by name."""
    if not isinstance(document, Mapping):
        raise ScanDocumentError(f"the scan must be an object, got {quoted(document)}")
    version = _version(document)
    frames = _whole(document, "frames", "scan")
    times_raw = document.get("times")
    if not isinstance(times_raw, Sequence) or isinstance(times_raw, str):
        raise ScanDocumentError("scan/times must be a list of the time of every frame")
    if len(times_raw) != frames or not all(is_number(each) for each in times_raw):
        raise ScanDocumentError(f"scan/times must hold {frames} numbers, one for each frame")
    events_raw = document.get("events")
    if not isinstance(events_raw, list):
        raise ScanDocumentError("scan/events must be a list")
    thresholds = document.get("thresholds")
    if not isinstance(thresholds, Mapping):
        raise ScanDocumentError("scan/thresholds must be an object with version and source")
    fps = document.get("fps")
    return TakeScan(
        frames=frames,
        fps=float(fps) if is_number(fps) else None,
        duration_s=_number(document, "duration_s", "scan"),
        times=tuple(float(each) for each in times_raw),
        events=tuple(
            _event(raw, f"scan/events[{n}]", frames, version) for n, raw in enumerate(events_raw)
        ),
        thresholds_version=str(thresholds.get("version", "")),
        thresholds_source=str(thresholds.get("source", "")),
        scan_version=version,
    )
