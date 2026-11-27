"""State the stages of one planning run share: its settings, its findings and its frame counts."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, get_args

from dvrkit.conform_values import MARKER_COLORS, Marker, ProjectInfo
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from dvrkit.report import clipped
from dvrkit.timecode import seconds_to_frames

LOG = logging.getLogger(__name__)

# A plan of more than a day is a typo; the cap keeps frame counts far from the limits of timecode.
MAX_PLAN_SECONDS = 24 * 3600
# A path in a message is cut late: its last part, the file name, is what a person looks for.
PATH_LIMIT = 200
StaleMode = Literal["gap", "use"]
STALE_MODES: tuple[StaleMode, ...] = get_args(StaleMode)


class PlanRefused(ResolveError):
    """No plan can be made: the manifest, the report or a tool it needs is unusable."""


def shown_path(path: Path) -> str:
    """A path as a message shows it: quoted, on one line, cut only when it is very long."""
    return clipped(repr(str(path)), PATH_LIMIT)


def refusal(message: str) -> PlanRefused:
    """The error for an unusable input, logged here so that every refusal leaves a trace."""
    LOG.warning("plan refused: %s", message)
    return PlanRefused(message)


def merge_markers(markers: Iterable[Marker]) -> tuple[Marker, ...]:
    """Markers by frame; those that share a frame become one, in the strongest colour."""
    by_frame: dict[int, list[Marker]] = {}
    for marker in markers:
        by_frame.setdefault(marker.frame, []).append(marker)
    merged: list[Marker] = []
    for frame in sorted(by_frame):
        group = sorted(by_frame[frame], key=lambda marker: MARKER_COLORS.index(marker.color))
        merged.append(
            Marker(
                frame=frame,
                color=group[0].color,
                name=" / ".join(marker.name for marker in group),
                note="\n".join(marker.note for marker in group if marker.note),
                duration=max(marker.duration for marker in group),
            )
        )
    return tuple(merged)


@dataclass(frozen=True)
class RunSettings:
    """What was decided before the run; `declared_fps` is the manifest's rate and the plan counts
    whole frames at `project.timeline_fps`, so they differ only for a fractional rate."""

    project: ProjectInfo
    declared_fps: float
    stale: StaleMode
    shot_markers: bool


class RunContext:
    """Collects what the stages find and decide, and turns manifest seconds into frames."""

    def __init__(self, settings: RunSettings) -> None:
        self.settings = settings
        self._findings: list[Finding] = []
        self._markers: list[Marker] = []

    @property
    def fps(self) -> int:
        return self.settings.project.timeline_fps

    @property
    def findings(self) -> tuple[Finding, ...]:
        return tuple(self._findings)

    @property
    def markers(self) -> tuple[Marker, ...]:
        return merge_markers(self._markers)

    def set_size(self, size: tuple[int, int]) -> None:
        """Gives the project the size the takes show; every later stage reads it from here."""
        project = replace(self.settings.project, width=size[0], height=size[1])
        self.settings = replace(self.settings, project=project)

    def warn(self, code: str, path: str, message: str) -> None:
        self._findings.append(Finding("warn", code, path, message))

    def fail(self, code: str, path: str, message: str) -> None:
        LOG.info("blocker %s at %s: %s", code, path or "(plan)", message)
        self._findings.append(Finding("fail", code, path, message))

    def carry(self, finding: Finding) -> None:
        if finding.level == "fail":
            LOG.info(
                "blocker %s at %s: %s", finding.code, finding.path or "(plan)", finding.message
            )
        self._findings.append(finding)

    def mark(self, marker: Marker) -> None:
        self._markers.append(marker)

    def frames(self, seconds: float, what: str) -> int:
        """Whole frames for seconds the manifest states; `what` names them if they are absurd."""
        if seconds > MAX_PLAN_SECONDS:
            raise refusal(
                f"{what} is {seconds:g} s, longer than the {MAX_PLAN_SECONDS} s a plan can hold"
            )
        return seconds_to_frames(seconds, self.fps)

    def check_position(self, frame: int, what: str) -> None:
        """Refuses a place on the timeline beyond what a plan can hold."""
        if frame > MAX_PLAN_SECONDS * self.fps:
            raise refusal(
                f"{what} lies at frame {frame}, beyond the {MAX_PLAN_SECONDS} s a plan can hold"
            )
