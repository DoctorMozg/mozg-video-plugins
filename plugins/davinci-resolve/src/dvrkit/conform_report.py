"""The record `dvr-conform apply` leaves beside the plan, and the write that never overwrites.

JSON, conform_report_version 3:

  conform_report_version  3
  created_at              UTC, 2026-10-21T10:15:00Z
  status                  built | failed
  plan                    {path, sha256} of the plan file that was applied
  project                 name of the Resolve project that was changed
  run                     the run name; the run's bin is "dvr <run>"
  bin                     name of the bin the clips of the run were imported into
  timeline                {name, parked_as, start_frame, fps, width, height}, null if none was made
  counts                  {pictures, gaps, inserts, inserts_left_out, stems, captions,
                           markers_placed, markers_refused}
  items                   {label: {kind, track, start_frame, owner, role, resolve_id}}, each clip
                           found where the plan puts it, by labels such as V2@24:i01; resolve_id
                           is a hint, null when Resolve gave none
  findings                [{level warn|fail, code, path, message}], path is a JSON Pointer
  untested                what this command has never done against the real Resolve

built means the audit after the save found no failure. A failed run keeps its clips in the bin and
renames its timeline (parked_as); a report is written only when Resolve was changed.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, get_args

from dvrkit.cli_io import json_text
from dvrkit.manifest_checks import Finding
from dvrkit.report import clipped, quoted
from dvrkit.track_items import ITEM_ROLES, ItemKey, ItemRole
from dvrkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

REPORT_VERSION = 3
Status = Literal["built", "failed"]
STATUSES: tuple[Status, ...] = get_args(Status)
# Kept in the report so nobody reads a green run as proof of what was never tried live.
UNTESTED = (
    "this command ran against the real Resolve once, on 11 pictures and one stem with no insert, "
    "caption or marker (2026-11-05); the rest of its call order rests on the fakes and on the "
    "ledger of the capability sweep",
    "an SRT appended at a timeline rate other than 30 fps (the sweep ran at 30): cue starts are "
    "compared within one frame and a difference is a warning",
    "AddMarker with the colours Red and Yellow, and the keys GetMarkers returns for them",
    "up to 50 pictures in one AppendToTimeline call (the sweep appended at most 9); a short "
    "answer stops the run",
    "item counts after SaveProject (ledger timeline-append-errored-chunk-lost-on-save): the audit "
    "runs again once the project is saved",
    "the Frames and FPS properties of imported video files, read for a PNG sequence and a phone "
    "clip in the sweep",
    "a picture alone (mediaType 1) appended to V2 or higher at a record frame, with V1 filled "
    "(ledger timeline-append-picture-only-upper-track): each insert is read back from its track",
    "AddTrack with a subtype for an audio track whose files share one channel layout, read back "
    "with GetTrackSubType: a track that reads another layout stops the run",
    "the timeline setting timelineInputResMismatchBehavior (scaleToCrop for fill, scaleToFit for "
    "fit, centerCrop for crop), set with the size and read back; how each one scales an off-size "
    "take was never seen on a rendered frame",
    "SetClipEnabled(False) on the sound of a muted take, placed alone on A1, read back with "
    "GetClipEnabled: an item switched off that way rendered silent in the sweep, but this call "
    "never ran",
    "AddTransition of a cross dissolve on the picture that ends at its cut: its answer, the span "
    "read back, whether a dissolve longer than the handles is shortened and whether the clip "
    "starts stay put were never seen; a refused call stops the run",
    "GetUniqueId of a timeline item, which this command never read live: the sandbox saw an id "
    "survive a hand move to another track and change on DuplicateTimeline (ledger "
    "timeline-unique-id-new-on-duplicate), so the ids under items are hints and a clip is found "
    "by its place",
)


def write_new_file(path: Path, text: str) -> None:
    """Writes `text` to a path where nothing exists, a dangling symlink included."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {quoted(text)}")
    data = text.encode("utf-8")
    # "x" is O_EXCL: a file, a folder or a symlink at the path ends the call before any byte.
    handle = path.open("xb")
    try:
        with handle:
            handle.write(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    LOG.info("wrote %s (%d bytes)", path, len(data))


@dataclass(frozen=True)
class PlanRef:
    """The plan file that was applied, as it was read."""

    path: str
    sha256: str

    def __post_init__(self) -> None:
        require_text(self.path, "path")
        require_text(self.sha256, "sha256")


@dataclass(frozen=True)
class TimelineRef:
    """The timeline a run made; `parked_as` is its new name once a failed run renamed it, and
    `start_frame` is null when the run failed before the timeline's start was read."""

    name: str
    parked_as: str | None
    start_frame: int | None
    fps: int
    width: int
    height: int

    def __post_init__(self) -> None:
        require_text(self.name, "name")
        if self.parked_as is not None:
            require_text(self.parked_as, "parked_as")
        if self.start_frame is not None:
            require_whole(self.start_frame, "start_frame")
        for name in ("fps", "width", "height"):
            require_whole(getattr(self, name), name)


@dataclass(frozen=True)
class Counts:
    """What was placed; a failed run counts what it placed before it stopped."""

    pictures: int
    gaps: int
    inserts: int
    inserts_left_out: int
    stems: int
    captions: int
    markers_placed: int
    markers_refused: int

    def __post_init__(self) -> None:
        for name in asdict(self):
            require_whole(getattr(self, name), name)


@dataclass(frozen=True)
class ItemRef:
    """A clip the run left where the plan puts it. `resolve_id` is only a hint: a hand change of
    track type may give the clip another id, so the place is what finds it."""

    key: ItemKey
    role: ItemRole
    resolve_id: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.key, ItemKey):
            raise ValueError(f"key must be an ItemKey, got {quoted(self.key)}")
        if self.role not in ITEM_ROLES:
            roles = ", ".join(ITEM_ROLES)
            raise ValueError(f"role must be one of {roles}, got {quoted(self.role)}")
        if self.resolve_id is not None:
            require_text(self.resolve_id, "resolve_id")

    def as_dict(self) -> dict[str, object]:
        return {**asdict(self.key), "role": self.role, "resolve_id": self.resolve_id}


@dataclass(frozen=True, kw_only=True)
class ConformReport:
    created_at: str
    status: Status
    plan: PlanRef
    project: str
    run: str
    bin: str
    timeline: TimelineRef | None
    counts: Counts
    items: tuple[ItemRef, ...] = ()
    findings: tuple[Finding, ...] = ()
    untested: tuple[str, ...] = UNTESTED

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(
                f"status must be one of {', '.join(STATUSES)}, got {quoted(self.status)}"
            )
        for name in ("created_at", "project", "run", "bin"):
            require_text(getattr(self, name), name)
        object.__setattr__(self, "findings", tuple(self.findings))
        if not all(isinstance(finding, Finding) for finding in self.findings):
            raise ValueError("findings must all be Finding objects")
        object.__setattr__(self, "items", tuple(self.items))
        if not all(isinstance(item, ItemRef) for item in self.items):
            raise ValueError("items must all be ItemRef objects")
        labels = [item.key.label for item in self.items]
        if len(set(labels)) != len(labels):
            raise ValueError("items must not name one place twice")

    @property
    def failed(self) -> bool:
        return self.status == "failed"

    def as_dict(self) -> dict[str, object]:
        """The report as JSON-ready values, the keys in the order of the module docstring."""
        return {
            "conform_report_version": REPORT_VERSION,
            "created_at": self.created_at,
            "status": self.status,
            "plan": asdict(self.plan),
            "project": self.project,
            "run": self.run,
            "bin": self.bin,
            "timeline": None if self.timeline is None else asdict(self.timeline),
            "counts": asdict(self.counts),
            "items": {item.key.label: item.as_dict() for item in self.items},
            "findings": [asdict(finding) for finding in self.findings],
            "untested": list(self.untested),
        }

    def to_json(self) -> str:
        return json_text(self.as_dict())

    def describe(self) -> str:
        """The report as a person reads it: the outcome, the timeline, the counts, the findings."""
        lines = [f"dvr-conform apply: {self.status}"]
        if self.timeline is not None:
            shown = self.timeline
            name = clipped(shown.parked_as or shown.name)
            start = "" if shown.start_frame is None else f", starting at frame {shown.start_frame}"
            lines.append(
                f"timeline {name!r}: {shown.width}x{shown.height} at {shown.fps} fps{start}"
            )
        counts = self.counts
        over = ""
        if counts.inserts or counts.inserts_left_out:
            over = f", {counts.inserts} inserts ({counts.inserts_left_out} left out)"
        lines.append(
            f"placed: {counts.pictures} pictures, {counts.gaps} gaps{over}, {counts.stems} stems, "
            f"{counts.captions} captions, {counts.markers_placed} markers "
            f"({counts.markers_refused} refused)"
        )
        lines += [
            f"{finding.level} {finding.code} {finding.path or '<plan>'}: {finding.message}"
            for finding in self.findings
        ]
        return "\n".join(lines) + "\n"
