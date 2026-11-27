"""The render half of Resolve's project API as measured; anything else stops a test."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from resolve_fakes.timeline import FakeTimeline

# SetRenderSettings keys that took, each on its own and all together.
ACCEPTED_KEYS = frozenset(
    {
        "SelectAllFrames",
        "TargetDir",
        "CustomName",
        "UseUniqueFilenames",
        "ExportVideo",
        "ExportAudio",
        "FormatWidth",
        "FormatHeight",
        "FrameRate",
        "PixelAspectRatio",
        "AudioCodec",
        "AudioBitDepth",
        "AudioSampleRate",
        "ColorSpaceTag",
        "GammaTag",
        # Measured on image sequences (three frames per range); a ProRes master with marks is
        # UNTESTED, and so is the record of such a job.
        "MarkIn",
        "MarkOut",
    }
)
# A job queued without one of these was never tried, so the fake does not guess the outcome.
REQUIRED_KEYS = (
    "TargetDir",
    "CustomName",
    "ExportVideo",
    "ExportAudio",
    "AudioCodec",
    "AudioBitDepth",
    "AudioSampleRate",
)
# Keys that were answered False whatever the value, so a dict holding one is refused as a whole.
REFUSED_KEYS = frozenset({"ExportAlpha", "ReplaceExistingFilesInPlace"})
# The one format and codec pair that was set, and what a project that never chose one reads.
MASTER_FORMAT = {"format": "mov", "codec": "ProRes422HQ"}
UNKNOWN_FORMAT = {"format": "unknown", "codec": ""}
# How a queued job's record names that format.
MASTER_FORMAT_NAMES = {"VideoFormat": "QuickTime", "VideoCodec": "Apple ProRes 422 HQ"}

RenderOutput = Callable[["FakeTimeline", dict[str, Any], Path], None]


def write_placeholder(timeline: FakeTimeline, settings: dict[str, Any], target: Path) -> None:
    target.write_bytes(b"render")


class FakeUi:
    """Which page Resolve shows: starting a render leaves it on Deliver, and a still is refused."""

    def __init__(self) -> None:
        self.page = "edit"


@dataclass
class FakeJob:
    record: dict[str, Any]
    timeline: FakeTimeline
    settings: dict[str, Any]
    status: str = "Ready"
    polls_left: int = 0
    error: str = ""

    def reply(self) -> dict[str, Any]:
        """The shapes Resolve answered with: a queued job, and a finished one with its time."""
        if self.status == "Complete":
            return {
                "JobStatus": "Complete",
                "CompletionPercentage": 100,
                "TimeTakenToRenderInMs": 696,
            }
        reply: dict[str, Any] = {"JobStatus": self.status, "CompletionPercentage": 0}
        if self.status == "Failed":
            reply["Error"] = self.error
        return reply


class FakeMediaStorage:
    def __init__(self, volumes: list[str]) -> None:
        self.volumes = volumes

    def GetMountedVolumeList(self) -> list[str]:
        return list(self.volumes)


class FakeRenderApi:
    """What a project does with render settings and jobs; FakeProject takes it as a base."""

    current: FakeTimeline | None
    ui: FakeUi

    def __init__(self, fps: int, size: tuple[int, int]) -> None:
        self.fps = fps
        self.size = size
        self.render_format = dict(UNKNOWN_FORMAT)
        self.render_mode = 1
        self.render_settings: dict[str, Any] = {}
        self.render_jobs: dict[str, FakeJob] = {}
        # What a finished job writes to its target; tests of a bad render replace it.
        self.render_output: RenderOutput = write_placeholder
        # Status polls a started job spends rendering before it completes.
        self.render_polls = 2
        # Documented for Resolve but never seen here, so each stays off until a test turns it on.
        self.refuse_add_job = False
        self.render_error = ""

    def SetCurrentRenderFormatAndCodec(self, format: str, codec: str) -> bool:
        if {"format": format, "codec": codec} != MASTER_FORMAT:
            raise AssertionError(f"the fake has not measured the format {format}/{codec}")
        self.render_format = dict(MASTER_FORMAT)
        return True

    def GetCurrentRenderFormatAndCodec(self) -> dict[str, str]:
        return dict(self.render_format)

    def SetCurrentRenderMode(self, renderMode: int) -> bool:
        if renderMode != 1:
            raise AssertionError(f"the fake has not measured render mode {renderMode}")
        self.render_mode = renderMode
        return True

    def GetCurrentRenderMode(self) -> int:
        return self.render_mode

    def SetRenderSettings(self, settings: dict[str, Any]) -> bool:
        unknown = set(settings) - ACCEPTED_KEYS - REFUSED_KEYS
        if unknown:
            raise AssertionError(f"the fake has not measured the key(s) {sorted(unknown)}")
        if set(settings) & REFUSED_KEYS:
            return False
        self.render_settings.update(settings)
        return True

    def AddRenderJob(self) -> str:
        if self.refuse_add_job or self.current is None:
            return ""
        job_id = str(uuid.UUID(int=len(self.render_jobs) + 1))
        settings = dict(self.render_settings)
        record = self._record(job_id, self.current, settings)
        self.render_jobs[job_id] = FakeJob(record, self.current, settings)
        return job_id

    def StartRendering(self, jobIds: list[str], isInteractiveMode: bool = False) -> bool:
        if isInteractiveMode:
            raise AssertionError(
                "the fake has not measured interactive rendering, which reports errors in dialogs"
            )
        if not jobIds or any(job_id not in self.render_jobs for job_id in jobIds):
            return False
        for job_id in jobIds:
            job = self.render_jobs[job_id]
            job.status, job.polls_left = "Rendering", self.render_polls
        self.ui.page = "deliver"
        return True

    def GetRenderJobStatus(self, jobId: str) -> dict[str, Any]:
        job = self.render_jobs.get(jobId)
        if job is None:
            raise AssertionError(f"the fake has not measured the status of job {jobId}")
        if job.status == "Rendering":
            job.polls_left -= 1
            if job.polls_left <= 0:
                self._finish(job)
        return job.reply()

    def GetRenderJobList(self) -> list[dict[str, Any]]:
        return [dict(job.record) for job in self.render_jobs.values()]

    def IsRenderingInProgress(self) -> bool:
        return any(job.status == "Rendering" for job in self.render_jobs.values())

    def _finish(self, job: FakeJob) -> None:
        if self.render_error:
            job.status, job.error = "Failed", self.render_error
            return
        target = Path(job.record["TargetDir"]) / job.record["OutputFilename"]
        self.render_output(job.timeline, job.settings, target)
        job.status = "Complete"

    def _record(
        self, job_id: str, timeline: FakeTimeline, settings: dict[str, Any]
    ) -> dict[str, Any]:
        for key in REQUIRED_KEYS:
            if key not in settings:
                raise AssertionError(f"the fake has not measured a job queued without {key}")
        whole = settings.get("SelectAllFrames") is True
        if not whole and not {"MarkIn", "MarkOut"} <= set(settings):
            raise AssertionError("the fake has not measured a job on a marked range without marks")
        if settings["ExportVideo"] is not True:
            raise AssertionError("the fake does not model a job without video")
        if self.render_format != MASTER_FORMAT:
            raise AssertionError(
                f"the fake has not measured a video job with the format {self.render_format}"
            )
        width, height = self.size
        record: dict[str, Any] = {
            "JobId": job_id,
            "RenderJobName": f"Job {len(self.render_jobs) + 1}",
            "TimelineName": timeline.GetName(),
            "TargetDir": settings["TargetDir"],
            "IsExportVideo": settings["ExportVideo"],
            "IsExportAudio": settings["ExportAudio"],
            "FormatWidth": settings.get("FormatWidth", width),
            "FormatHeight": settings.get("FormatHeight", height),
            "FrameRate": str(self.fps),
            "PixelAspectRatio": 1.0,
            # The marks are ignored while SelectAllFrames is True, as the stubs say.
            "MarkIn": timeline.GetStartFrame() if whole else settings["MarkIn"],
            "MarkOut": timeline.GetEndFrame() - 1 if whole else settings["MarkOut"],
            "AudioBitDepth": settings["AudioBitDepth"],
            "AudioSampleRate": settings["AudioSampleRate"],
            "ExportAlpha": False,
            "OutputFilename": f"{settings['CustomName']}.mov",
            "RenderMode": "Single clip",
            "AudioCodec": settings["AudioCodec"],
            "NetworkOptimization": False,
            "ClipStartFrame": 1,
            "TimelineStartTimecode": "01:00:00:00",
        }
        # The queue read "Audio Only" here on masters too, and nothing reads it.
        record["PresetName"] = "Audio Only"
        record.update(MASTER_FORMAT_NAMES)
        return record
