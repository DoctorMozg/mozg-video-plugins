"""Plans one master render: where the file goes, how big it gets and what would stop it, all
read before Resolve is asked to change anything."""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dvrkit.backup_gate import BackupGate, BackupStatus, describe_age
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig
from dvrkit.guard_rules import inside
from dvrkit.probe_rules import QcFinding
from dvrkit.render_facts import (
    MAX_NAME_LENGTH,
    OUTPUT_SPACE_TAGS,
    RANGE_PATTERN,
    SOUND_RATE,
    FrameRange,
    SizeEstimate,
    TimelineFacts,
    default_name,
    describe_size,
    estimate_size,
    expected_sound_samples,
    parse_range,
    shown,
)
from dvrkit.renders import NAME_PATTERN, RenderSpec, prores_master
from dvrkit.report import quoted
from dvrkit.session import UNTITLED
from dvrkit.sizes import GIB
from dvrkit.validate import require_non_negative, require_text

LOG = logging.getLogger(__name__)

REPORT_SUFFIX = ".render.json"
DEFAULT_MIN_FREE_GIB = 2.0
# GStreamer 1.24.2 refuses a sample index over 200 MiB of 32-byte entries (2026-11-02: a PCM .mov of
# 6,528,000 samples played, 6,624,000 did not), and a 200 s master from Resolve played mute.
GSTREAMER_SAMPLE_LIMIT = 200 * 1024 * 1024 // 32


class RenderPlanError(ResolveError):
    """The plan cannot be made at all, which is no finding: the call itself needs a change."""


def _fail(code: str, message: str) -> QcFinding:
    LOG.warning("render plan: %s: %s", code, message)
    return QcFinding("fail", code, message)


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("render plan: %s: %s", code, message)
    return QcFinding("warn", code, message)


def _followed(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        # A symlink loop or an unreadable parent: the path as written is all there is to judge.
        return path


def within(directory: Path, roots: Sequence[Path]) -> bool:
    """True when the folder lies in a root as written and again with its symlinks followed."""
    written = inside(str(directory), [Path(os.path.normpath(root)) for root in roots])
    followed = inside(str(_followed(directory)), [_followed(root) for root in roots])
    return written and followed


class ResolveReader(Protocol):
    """What the plan asks of the open project; every answer is a plain value."""

    def project_name(self) -> str: ...

    def timeline(self, name: str) -> TimelineFacts:
        """The named timeline's facts; ResolveError when it is missing or states no size."""
        ...

    def volumes(self) -> Sequence[str]: ...

    def rendering(self) -> bool: ...


@dataclass(frozen=True)
class PlanRequest:
    """What the person asked for; a name or a folder left out is chosen by the plan."""

    timeline: str
    name: str | None = None
    directory: Path | None = None
    min_free_gib: float = DEFAULT_MIN_FREE_GIB
    # IN-OUT as frames from the timeline start or as timecodes; None renders the whole timeline.
    frame_range: str | None = None

    def __post_init__(self) -> None:
        require_text(self.timeline, "the timeline name")
        if self.frame_range is not None and not (
            isinstance(self.frame_range, str) and RANGE_PATTERN.fullmatch(self.frame_range)
        ):
            raise ValueError(
                "the range must look like 48-96 or 01:00:02:00-01:00:04:00, "
                f"got {self.frame_range!r}"
            )
        if self.name is not None and not (
            isinstance(self.name, str) and NAME_PATTERN.fullmatch(self.name)
        ):
            raise ValueError(
                f"the render name must be 1 to {MAX_NAME_LENGTH} letters, digits, '_' or '-', "
                f"got {self.name!r}"
            )
        if self.directory is not None and not (
            isinstance(self.directory, Path) and self.directory.is_absolute()
        ):
            raise ValueError(f"the render folder must be an absolute path, got {self.directory!r}")
        free = require_non_negative(self.min_free_gib, "the space to keep free in GiB")
        object.__setattr__(self, "min_free_gib", free)

    @property
    def min_free_bytes(self) -> int:
        return math.ceil(self.min_free_gib * GIB)


@dataclass(frozen=True)
class PlanSources:
    """Everything the plan reads, passed in so that tests need neither Resolve nor a disk."""

    reader: ResolveReader
    config: GuardConfig
    free_bytes: Callable[[Path], int]
    which: Callable[[str], str | None]
    clock: Callable[[], float]


@dataclass(frozen=True)
class RenderPlan:
    """The render as it would run, and the findings that stop it or deserve a look."""

    project: str
    timeline: TimelineFacts
    spec: RenderSpec
    directory: Path
    name: str
    target: Path
    report: Path
    estimate: SizeEstimate
    free_bytes: int | None
    min_free_bytes: int
    backup: BackupStatus
    backup_max_age: float
    findings: tuple[QcFinding, ...]
    # The part of the timeline that renders; None when it is all of it.
    frame_range: FrameRange | None = None

    @property
    def master(self) -> TimelineFacts:
        """The facts the file must match: the timeline's, or those of the range alone."""
        return self.timeline if self.frame_range is None else self.timeline.within(self.frame_range)

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)


class Planner:
    """Reads Resolve and the machine and says what a render would do and what stops it."""

    def __init__(self, sources: PlanSources) -> None:
        if not isinstance(sources, PlanSources):
            raise ValueError(f"the planner needs PlanSources, got {sources!r}")
        self._sources = sources

    def plan(self, request: PlanRequest) -> RenderPlan:
        if not isinstance(request, PlanRequest):
            raise ValueError(f"the plan needs a PlanRequest, got {request!r}")
        sources = self._sources
        project = sources.reader.project_name()
        timeline = sources.reader.timeline(request.timeline)
        volumes = [Path(volume) for volume in sources.reader.volumes()]
        directory = self._directory(request, volumes)
        window = None if request.frame_range is None else parse_range(request.frame_range, timeline)
        # What is rendered, so the size, the notes and the file's checks follow the range.
        rendered = timeline if window is None else timeline.within(window)
        spec = prores_master(timeline.width, timeline.height, timeline.rate)
        suffix = "" if window is None else window.label
        name = self._name(request, timeline, suffix)
        target = directory / f"{name}{spec.extension}"
        report = target.with_name(f"{target.name}{REPORT_SUFFIX}")
        estimate = estimate_size(rendered)
        backup = BackupGate(
            sources.config.backup_dir, sources.config.backup_max_age, sources.clock
        ).status()
        free, unreadable = self._free_space(directory)
        findings = [
            *self._project_findings(project, timeline),
            *self._state_findings(),
            *self._folder_findings(directory, volumes),
            *self._name_findings(target, report),
            *([unreadable] if unreadable else []),
            *self._disk_findings(directory, free, estimate, request.min_free_bytes),
            *self._backup_findings(backup),
            *self._tool_findings(),
            *self._note_findings(rendered),
        ]
        plan = RenderPlan(
            project=project,
            timeline=timeline,
            spec=spec,
            directory=directory,
            name=name,
            target=target,
            report=report,
            estimate=estimate,
            free_bytes=free,
            min_free_bytes=request.min_free_bytes,
            backup=backup,
            backup_max_age=sources.config.backup_max_age,
            findings=tuple(findings),
            frame_range=window,
        )
        LOG.info(
            "planned the render of %r%s to %s: %d finding(s), %s",
            timeline.name,
            "" if window is None else f" frames {window.first} to {window.end}",
            target,
            len(findings),
            "it would not run" if plan.failed else "it can run",
        )
        return plan

    def _directory(self, request: PlanRequest, volumes: Sequence[Path]) -> Path:
        if request.directory is not None:
            directory = Path(os.path.normpath(request.directory))
            if not directory.is_dir():
                raise RenderPlanError(f"the render folder {directory} is not an existing folder")
            return directory
        roots = self._sources.config.render_roots
        for root in roots:
            if root.is_dir() and within(root, volumes):
                LOG.info("no render folder was given: using the first render root, %s", root)
                return root
        if not roots:
            raise RenderPlanError(
                "no render folder: pass --dir, or run `dvr-init plan` to put render roots "
                "into the config"
            )
        listing = ", ".join(shown(root) for root in roots)
        raise RenderPlanError(
            f"none of the render roots ({listing}) is an existing folder under a Media Storage "
            "volume: pass --dir, or run `dvr-init plan` to choose them"
        )

    def _free_space(self, directory: Path) -> tuple[int | None, QcFinding | None]:
        try:
            return self._sources.free_bytes(directory), None
        except OSError as error:
            return None, _fail(
                "disk_unreadable",
                f"cannot read the free space of {shown(directory)}: {error}",
            )

    def _project_findings(self, project: str, timeline: TimelineFacts) -> list[QcFinding]:
        findings = []
        if project == UNTITLED:
            findings.append(
                _fail(
                    "untitled_project",
                    f"the open project is {quoted(project)}, which was never saved: "
                    "save it under a name first",
                )
            )
        if timeline.video_items == 0:
            findings.append(
                _fail(
                    "no_video_item",
                    f"timeline {quoted(timeline.name)} has no clip on a video track: "
                    "Resolve queues no render job for it",
                )
            )
        return findings

    def _state_findings(self) -> list[QcFinding]:
        if not self._sources.reader.rendering():
            return []
        return [
            _fail(
                "render_in_progress",
                "Resolve is already rendering: wait for it to end (dvr-render status shows it)",
            )
        ]

    def _folder_findings(self, directory: Path, volumes: Sequence[Path]) -> list[QcFinding]:
        findings = []
        if not within(directory, volumes):
            listing = "; ".join(shown(volume) for volume in volumes) or "none are mounted"
            findings.append(
                _fail(
                    "folder_outside_volumes",
                    f"{shown(directory)} is not under a Media Storage volume, as written or "
                    "with symlinks followed: Resolve would open a blocking dialog (volumes: "
                    f"{listing})",
                )
            )
        roots = self._sources.config.render_roots
        if roots and not within(directory, roots):
            listing = "; ".join(shown(root) for root in roots)
            findings.append(
                _fail(
                    "folder_outside_roots",
                    f"{shown(directory)} is outside the render roots of the config, as "
                    f"written or with symlinks followed: pass --dir inside one (roots: {listing})",
                )
            )
        return findings

    def _name(self, request: PlanRequest, timeline: TimelineFacts, suffix: str) -> str:
        """The user's name, with the range joined on so a part never looks like the whole."""
        if request.name is None:
            return default_name(timeline.name, self._sources.clock(), suffix)
        if not suffix:
            return request.name
        joined = f"{request.name}_{suffix}"
        if len(joined) > MAX_NAME_LENGTH:
            raise ValueError(
                f"the name {request.name!r} with the range {suffix!r} joined on is "
                f"{len(joined)} characters, and a render name is at most {MAX_NAME_LENGTH}"
            )
        return joined

    def _name_findings(self, target: Path, report: Path) -> list[QcFinding]:
        findings = []
        # lexists: a dangling symlink is no `exists()`, yet a write would go through it.
        if os.path.lexists(target):
            findings.append(
                _fail(
                    "name_exists",
                    f"{shown(target.name)} already exists in the render folder: "
                    "pick another --name",
                )
            )
        if os.path.lexists(report):
            findings.append(
                _fail(
                    "report_exists",
                    f"{shown(report.name)} already exists in the render folder: "
                    "pick another --name",
                )
            )
        return findings

    def _disk_findings(
        self, directory: Path, free: int | None, estimate: SizeEstimate, keep: int
    ) -> list[QcFinding]:
        if free is None or free >= estimate.total_bytes + keep:
            return []
        return [
            _fail(
                "disk_too_small",
                f"only {describe_size(free)} are free in {shown(directory)}: the master "
                f"needs about {describe_size(estimate.total_bytes)} and {describe_size(keep)} "
                "must stay free",
            )
        ]

    def _backup_findings(self, backup: BackupStatus) -> list[QcFinding]:
        config = self._sources.config
        if backup.newest is None:
            return [
                _fail(
                    "backup_missing",
                    f"no project backup in {shown(config.backup_dir)}: run dvr-backup first",
                )
            ]
        if not backup.fresh:
            return [
                _fail(
                    "backup_stale",
                    f"the newest project backup is {describe_age(backup.newest.age)} old, past "
                    f"the limit of {describe_age(config.backup_max_age)}: run dvr-backup first",
                )
            ]
        return []

    def _tool_findings(self) -> list[QcFinding]:
        if self._sources.which("ffprobe"):
            return []
        return [
            _fail(
                "ffprobe_missing",
                "ffprobe is not installed, so the finished master could not be checked: "
                "install ffmpeg first",
            )
        ]

    def _note_findings(self, timeline: TimelineFacts) -> list[QcFinding]:
        findings = []
        if timeline.exact_rate.denominator != 1:
            findings.append(
                _warn(
                    "fractional_rate",
                    f"the frame rate {timeline.rate:g} is not a whole number: masters at "
                    "fractional rates have not been measured, and Resolve may refuse the job",
                )
            )
        if not timeline.colour_judged:
            space = quoted(timeline.output_space) if timeline.output_space else "not stated"
            measured = " and ".join(quoted(each) for each in OUTPUT_SPACE_TAGS)
            findings.append(
                _warn(
                    "colour_not_judged",
                    f"the output colour space is {space}: only {measured} masters have been "
                    "measured, so the colour tags are recorded, not judged",
                )
            )
        samples = round(expected_sound_samples(timeline))
        if samples >= GSTREAMER_SAMPLE_LIMIT:
            findings.append(
                _warn(
                    "gstreamer_index",
                    f"the master's sound will be {samples:,} samples long, and GStreamer 1.24 "
                    f"refuses to index {GSTREAMER_SAMPLE_LIMIT:,} or more (about "
                    f"{GSTREAMER_SAMPLE_LIMIT / SOUND_RATE:.1f} s), so its players may play the "
                    "master mute: listen to the copy that dvr-render review makes",
                )
            )
        return findings
