"""Renders a timeline after checking the job Resolve queued: a wrong target is not undone."""

from __future__ import annotations

import logging
import math
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, cast

from dvrkit.errors import ResolveError, require
from dvrkit.guard_rules import inside
from dvrkit.render_facts import FrameRange
from dvrkit.session import ResolveSession

if TYPE_CHECKING:
    from DaVinciResolveScript import Project, RenderJobInfo, RenderSettings, Timeline

logger = logging.getLogger(__name__)

NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,100}")
EXTENSION_PATTERN = re.compile(r"\.[A-Za-z0-9]{1,10}")
# Render mode 1 writes the timeline as one file; mode 0 writes each clip on its own.
SINGLE_CLIP = 1
FINISHED = ("Complete", "Failed", "Cancelled")
# A policy default, not a Resolve fact: a 26 s 1080x1920 ProRes render took 6 to 8 s measured.
DEFAULT_TIMEOUT_S = 300.0
# The renderer fills these in per render, so a spec that named them would be overridden unseen.
RENDERER_SETTINGS = frozenset({"TargetDir", "CustomName"})
RENDERER_RECORD = frozenset({"TimelineName", "TargetDir", "OutputFilename"})


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _refuse_reserved(kind: str, mapping: Mapping[str, Any], reserved: frozenset[str]) -> None:
    if not isinstance(mapping, Mapping):
        raise ValueError(f"render {kind} must be a mapping, got {mapping!r}")
    clash = [key for key in mapping if key in reserved]
    if clash:
        raise ValueError(f"render {kind} must not name {', '.join(clash)}: the renderer sets them")


@dataclass(frozen=True)
class RenderSpec:
    """What to render: format, codec, extension, the settings to send and the record to expect."""

    format: str
    codec: str
    extension: str
    settings: Mapping[str, Any]
    record: Mapping[str, Any]

    def __post_init__(self) -> None:
        for label, value in (("format", self.format), ("codec", self.codec)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"render {label} must be a non-empty string, got {value!r}")
        if not isinstance(self.extension, str) or not EXTENSION_PATTERN.fullmatch(self.extension):
            raise ValueError(f"render extension must look like '.mov', got {self.extension!r}")
        _refuse_reserved("settings", self.settings, RENDERER_SETTINGS)
        _refuse_reserved("record", self.record, RENDERER_RECORD)
        # Checked once, so a later edit of the caller's dicts must not reach the spec.
        object.__setattr__(self, "settings", MappingProxyType(dict(self.settings)))
        object.__setattr__(self, "record", MappingProxyType(dict(self.record)))


def prores_master(width: int, height: int, fps: float) -> RenderSpec:
    """ProRes 422 HQ in a QuickTime file with 24-bit 48 kHz PCM sound, at a size and frame rate."""
    for label, pixels in (("width", width), ("height", height)):
        if isinstance(pixels, bool) or not isinstance(pixels, int) or pixels < 1:
            raise ValueError(f"{label} must be a positive whole number of pixels, got {pixels!r}")
    if not _is_number(fps) or fps <= 0:
        raise ValueError(f"fps must be a positive number of frames per second, got {fps!r}")
    return RenderSpec(
        format="mov",
        codec="ProRes422HQ",
        extension=".mov",
        # Settings persist in the project, so a render names all it depends on; Resolve refuses
        # ExportAlpha and ReplaceExistingFilesInPlace whatever the value, so they are left out.
        settings={
            "SelectAllFrames": True,
            "UseUniqueFilenames": False,
            "ExportVideo": True,
            "ExportAudio": True,
            "FormatWidth": width,
            "FormatHeight": height,
            "FrameRate": float(fps),
            "PixelAspectRatio": "square",
            "AudioCodec": "lpcm",
            "AudioBitDepth": 24,
            "AudioSampleRate": 48000,
            "ColorSpaceTag": "Same as Project",
            "GammaTag": "Same as Project",
        },
        # Resolve spells some record values differently from the settings.
        record={
            "IsExportVideo": True,
            "IsExportAudio": True,
            "FormatWidth": width,
            "FormatHeight": height,
            # Measured as "30" at 30 fps only; elsewhere a guess, and the job check refuses a miss.
            "FrameRate": f"{fps:g}",
            "PixelAspectRatio": 1.0,
            "VideoFormat": "QuickTime",
            "VideoCodec": "Apple ProRes 422 HQ",
            "AudioCodec": "lpcm",
            "AudioBitDepth": 24,
            "AudioSampleRate": 48000,
        },
    )


def marks_of(timeline: Timeline, window: FrameRange | None) -> tuple[int, int]:
    """The job's MarkIn and MarkOut, absolute; the last mark is the last frame rendered."""
    start = timeline.GetStartFrame()
    if window is None:
        # One under the timeline's exclusive end.
        return start, timeline.GetEndFrame() - 1
    return start + window.first, start + window.end - 1


def job_problems(
    record: Mapping[str, Any],
    wanted: Mapping[str, Any],
    timeline: Timeline,
    window: FrameRange | None = None,
) -> list[str]:
    """Where a queued job differs from the request: its fields, and the range it covers."""
    for label, fields in (("job record", record), ("wanted fields", wanted)):
        if not isinstance(fields, Mapping):
            raise ValueError(f"the {label} must be a mapping, got {fields!r}")
    if timeline is None:
        raise ValueError(f"a timeline is needed to check the job's range, got {timeline!r}")
    problems = [
        f"{key} is {record.get(key)!r}, not {value!r}"
        for key, value in wanted.items()
        if record.get(key) != value
    ]
    marks = (record.get("MarkIn"), record.get("MarkOut"))
    if marks != marks_of(timeline, window):
        covers = "the range asked for" if window is not None else "the whole timeline"
        problems.append(f"it covers frames {marks[0]} to {marks[1]}, not {covers}")
    return problems


class Renderer:
    """Renders into one Media Storage folder, never over a file, and checks Resolve's work."""

    def __init__(
        self,
        session: ResolveSession,
        directory: Path,
        poll_s: float = 0.5,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        if not isinstance(directory, Path) or not directory.is_absolute():
            raise ValueError(f"the render folder must be an absolute path, got {directory!r}")
        if not directory.is_dir():
            raise ValueError(f"the render folder is not an existing folder: {directory}")
        if not _is_number(poll_s) or poll_s < 0:
            raise ValueError(f"the poll interval must be 0 or more seconds, got {poll_s!r}")
        if not _is_number(timeout_s) or timeout_s <= 0:
            raise ValueError(
                f"the render timeout must be a positive number of seconds, got {timeout_s!r}"
            )
        self._session = session
        self._directory = directory
        self._poll_s = poll_s
        self._timeout_s = timeout_s

    def render(
        self, timeline: Timeline, name: str, spec: RenderSpec, window: FrameRange | None = None
    ) -> Path:
        """Renders the timeline, or the window of it, to `<name><extension>`, leaving Resolve on
        Deliver."""
        if not isinstance(spec, RenderSpec):
            raise ValueError(f"the render spec must be a RenderSpec, got {spec!r}")
        if window is not None and not isinstance(window, FrameRange):
            raise ValueError(f"the render window must be a FrameRange, got {window!r}")
        if timeline is None:
            raise ValueError(f"a timeline is needed to render, got {timeline!r}")
        try:
            return self._render(timeline, name, spec, window)
        except ResolveError as error:
            logger.error("render %r failed: %s", name, error)
            raise

    def _render(
        self, timeline: Timeline, name: str, spec: RenderSpec, window: FrameRange | None
    ) -> Path:
        target = self._target(name, spec)
        project = self._session.project
        if project.IsRenderingInProgress():
            raise ResolveError("Resolve is rendering something else: wait for it to end")
        subject = f"timeline {timeline.GetName()!r}"
        self._session.activate(timeline)
        began = time.monotonic()
        logger.info("rendering %s to %s", subject, target)
        self._configure(project, name, spec, self._range_settings(timeline, window))
        wanted = self._expected_record(timeline, target, spec)
        job = self._queue_and_start(project, timeline, wanted, subject, window)
        self._wait(project, job, subject)
        size = target.stat().st_size if target.is_file() else 0
        if size == 0:
            raise ResolveError(
                f"Resolve reports the render of {subject} done, but {target} is missing or empty"
            )
        logger.info("rendered %s in %.1f s, %d bytes", subject, time.monotonic() - began, size)
        return target

    def _target(self, name: str, spec: RenderSpec) -> Path:
        if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
            raise ValueError(f"render name {name!r} must be 1 to 100 letters, digits, '_' or '-'")
        self._require_under_volume()
        target = self._directory / f"{name}{spec.extension}"
        # lexists: a dangling symlink is not `exists()`, yet Resolve would write through it.
        if os.path.lexists(target):
            raise ResolveError(f"{target} already exists: pick a new render name")
        return target

    def _require_under_volume(self) -> None:
        """A folder outside every volume opens a blocking dialog that freezes every call."""
        storage = self._session.resolve.GetMediaStorage()
        volumes = list(storage.GetMountedVolumeList() or []) if storage else []
        if not self._directory.is_dir():
            raise ResolveError(f"the render folder {self._directory} does not exist")
        followed = self._directory.resolve()
        # Unmeasured whether Resolve judges the folder as written or with symlinks followed,
        # so both views must pass.
        written_ok = inside(str(self._directory), [Path(volume) for volume in volumes])
        followed_ok = inside(str(followed), [Path(volume).resolve() for volume in volumes])
        if not (written_ok and followed_ok):
            leads_to = f" (which leads to {followed})" if followed != self._directory else ""
            listing = ", ".join(volumes) or "none mounted"
            raise ResolveError(
                f"{self._directory}{leads_to} is not under a Media Storage volume ({listing}); "
                "Resolve would open a blocking dialog"
            )

    @staticmethod
    def _range_settings(timeline: Timeline, window: FrameRange | None) -> dict[str, Any]:
        if window is None:
            return {}
        first, last = marks_of(timeline, window)
        return {"SelectAllFrames": False, "MarkIn": first, "MarkOut": last}

    def _configure(
        self, project: Project, name: str, spec: RenderSpec, range_settings: Mapping[str, Any]
    ) -> None:
        require(
            project.SetCurrentRenderFormatAndCodec(spec.format, spec.codec),
            f"choose {spec.format}/{spec.codec} for rendering",
        )
        chosen = project.GetCurrentRenderFormatAndCodec()
        if chosen != {"format": spec.format, "codec": spec.codec}:
            raise ResolveError(
                f"Resolve chose the render format {chosen}, not {spec.format}/{spec.codec}"
            )
        require(project.SetCurrentRenderMode(SINGLE_CLIP), "render as a single clip")
        if project.GetCurrentRenderMode() != SINGLE_CLIP:
            raise ResolveError("Resolve did not switch to single-clip rendering")
        settings = {
            **spec.settings,
            **range_settings,
            "TargetDir": str(self._directory),
            "CustomName": name,
        }
        require(
            project.SetRenderSettings(cast("RenderSettings", settings)),
            "apply the render settings",
        )

    def _expected_record(
        self, timeline: Timeline, target: Path, spec: RenderSpec
    ) -> dict[str, Any]:
        # Where the file lands comes first in a refusal, since a wrong target is the costly miss.
        return {
            "TimelineName": timeline.GetName(),
            "TargetDir": str(self._directory),
            "OutputFilename": target.name,
            **spec.record,
        }

    def _queue_and_start(
        self,
        project: Project,
        timeline: Timeline,
        wanted: Mapping[str, Any],
        subject: str,
        window: FrameRange | None,
    ) -> str:
        job = project.AddRenderJob()
        require(job, f"queue a render job for {subject}")
        problems = "; ".join(job_problems(self._record_of(project, job), wanted, timeline, window))
        if problems:
            raise ResolveError(
                f"render job {job} for {subject} is not what was asked for ({problems}); "
                "it was not started and stays in the queue"
            )
        # Neither answer of the start is trusted: only the job's own status says whether it began.
        project.StartRendering([job], False)
        if self._status_of(project, job).get("JobStatus") == "Ready":
            raise ResolveError(
                f"Resolve would not start render job {job} for {subject}; it stays in the queue"
            )
        return job

    @staticmethod
    def _record_of(project: Project, job: str) -> RenderJobInfo:
        for record in project.GetRenderJobList() or []:
            if record.get("JobId") == job:
                return record
        raise ResolveError(f"Resolve has no record of render job {job}")

    @staticmethod
    def _status_of(project: Project, job: str) -> Mapping[str, Any]:
        status = project.GetRenderJobStatus(job)
        if not status:
            raise ResolveError(f"Resolve gave no status for render job {job}")
        return status

    def _wait(self, project: Project, job: str, subject: str) -> None:
        status: Mapping[str, Any] = {}

        def finished() -> bool:
            nonlocal status
            status = self._status_of(project, job)
            return status.get("JobStatus") in FINISHED

        self._session.wait_until(
            finished, self._timeout_s, f"the render of {subject}", self._poll_s
        )
        if status.get("JobStatus") != "Complete":
            raise ResolveError(
                f"the render of {subject} ended as {status.get('JobStatus')}: "
                f"{status.get('Error') or 'Resolve gave no reason'}"
            )
