"""Reads the open project of a running Resolve into the plain values the render tool works with.

Only getters are called here, so reading never changes a page, a setting or the current timeline."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from dvrkit.errors import ResolveError
from dvrkit.render_facts import TimelineFacts, shown
from dvrkit.report import clipped
from dvrkit.track_items import clips_on
from dvrkit.validate import require_text

if TYPE_CHECKING:
    from DaVinciResolveScript import Project, Resolve, Timeline

LOG = logging.getLogger(__name__)

T = TypeVar("T")

# A queue left over from many renders would flood a page; the last ones show what just happened.
MAX_JOBS = 20
# A word of Resolve's on a page is data and may be endless, so it is cut there.
MAX_WORD = 240
# A record kept for a report keeps its words whole, but not without end.
MAX_RECORD_TEXT = 1000


class NoProjectError(ResolveError):
    """Resolve answers, but no project is open, so there is nothing to read."""


def answering(what: str, action: Callable[[], T]) -> T:
    """Runs one call into Resolve; a dead handle raises plain TypeError or AttributeError."""
    try:
        return action()
    except ResolveError:
        raise
    except Exception as error:
        LOG.error("Resolve broke off while %s: %s: %s", what, type(error).__name__, error)
        raise ResolveError(
            f"Resolve stopped answering while {what} ({type(error).__name__}: {error})"
        ) from error


def _capped(text: str) -> str:
    return text if len(text) <= MAX_RECORD_TEXT else text[: MAX_RECORD_TEXT - 1] + "…"


def _is_plain(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return value is None or isinstance(value, int)


def plain(record: Mapping[str, object]) -> dict[str, object]:
    """A record cut down to what JSON holds; any other value is kept as text."""
    if not isinstance(record, Mapping):
        raise ResolveError(f"Resolve gave a record that is no mapping: {record!r}")
    kept: dict[str, object] = {}
    for key, value in record.items():
        if isinstance(value, str):
            kept[str(key)] = _capped(value)
        elif _is_plain(value):
            kept[str(key)] = value
        else:
            kept[str(key)] = _capped(str(value))
    return kept


def _text(value: object) -> str:
    return "" if value is None else clipped(str(value), MAX_WORD)


def _percent(value: object) -> float | None:
    try:
        number = float(str(value))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _setting_number(settings: Mapping[str, object], key: str, timeline: str) -> float:
    value = settings.get(key)
    number = _percent(value)
    if number is None:
        raise ResolveError(
            f"timeline {shown(timeline)} states no usable {key}: Resolve gave {value!r}"
        )
    return number


def _setting_whole(settings: Mapping[str, object], key: str, timeline: str) -> int:
    number = _setting_number(settings, key, timeline)
    if not number.is_integer():
        value = settings.get(key)
        raise ResolveError(
            f"timeline {shown(timeline)} states no whole number for {key}: Resolve gave {value!r}"
        )
    return int(number)


@dataclass(frozen=True)
class JobView:
    """One entry of the render queue; every word is Resolve's own and is never interpreted."""

    job_id: str
    status: str
    percent: float | None
    timeline: str
    directory: str
    output: str
    error: str


@dataclass(frozen=True)
class JobList:
    """The newest jobs of the queue and how many the queue holds in all."""

    total: int
    jobs: tuple[JobView, ...]


class SessionReader:
    """Reads the project that is open right now; it holds no project name of its own."""

    def __init__(self, resolve: Resolve) -> None:
        if resolve is None:
            raise ValueError("a Resolve object is needed to read from, got None")
        self._resolve = resolve

    def project_name(self) -> str:
        name = answering("reading the project name", lambda: self._project().GetName())
        if not isinstance(name, str) or not name.strip():
            raise ResolveError(f"Resolve gave no usable project name ({name!r})")
        return name

    def timeline(self, name: str) -> TimelineFacts:
        """The named timeline's facts; ResolveError when it is missing or states no size."""
        require_text(name, "the timeline name")
        return answering(f"reading timeline {shown(name)}", lambda: self._read_timeline(name))

    def volumes(self) -> list[str]:
        return answering("listing the Media Storage volumes", self._read_volumes)

    def rendering(self) -> bool:
        return answering("asking whether Resolve renders", self._read_rendering)

    def records(self) -> list[dict[str, object]]:
        """Every record of the render queue, in the order Resolve lists them."""
        return answering("reading the render queue", self._read_records)

    def status_of(self, job_id: str) -> dict[str, object]:
        """What Resolve says of one job; empty when it says nothing."""
        require_text(job_id, "the job id")
        return answering(f"reading the status of job {shown(job_id)}", lambda: self._status(job_id))

    def jobs(self) -> JobList:
        """The queue as a page shows it: the newest jobs, each with the status Resolve gives."""
        records = self.records()
        return JobList(len(records), tuple(self._view(record) for record in records[-MAX_JOBS:]))

    def _project(self) -> Project:
        project = self._resolve.GetProjectManager().GetCurrentProject()
        if project is None:
            raise NoProjectError("no project is open in Resolve: open the project to render first")
        return project

    def _read_volumes(self) -> list[str]:
        storage = self._resolve.GetMediaStorage()
        listed = storage.GetMountedVolumeList() if storage else []
        return [str(volume) for volume in listed or []]

    def _read_rendering(self) -> bool:
        return bool(self._project().IsRenderingInProgress())

    def _read_records(self) -> list[dict[str, object]]:
        return [plain(record) for record in self._project().GetRenderJobList() or []]

    def _status(self, job_id: str) -> dict[str, object]:
        status = self._project().GetRenderJobStatus(job_id)
        return plain(status) if status else {}

    def _view(self, record: Mapping[str, object]) -> JobView:
        job_id = _text(record.get("JobId"))
        status = self.status_of(job_id) if job_id else {}
        return JobView(
            job_id=job_id,
            status=_text(status.get("JobStatus")),
            percent=_percent(status.get("CompletionPercentage")),
            timeline=_text(record.get("TimelineName")),
            directory=_text(record.get("TargetDir")),
            output=_text(record.get("OutputFilename")),
            error=_text(status.get("Error")),
        )

    def _read_timeline(self, name: str) -> TimelineFacts:
        project = self._project()
        for index in range(1, project.GetTimelineCount() + 1):
            candidate = project.GetTimelineByIndex(index)
            if candidate is not None and candidate.GetName() == name:
                return self._facts_of(candidate, name)
        raise ResolveError(f"timeline {shown(name)} is not in project {shown(project.GetName())}")

    def _facts_of(self, timeline: Timeline, name: str) -> TimelineFacts:
        settings = timeline.GetSettings()
        if not isinstance(settings, Mapping):
            raise ResolveError(f"Resolve gave no settings for timeline {shown(name)}: {settings!r}")
        space = settings.get("colorSpaceOutput")
        try:
            return TimelineFacts(
                name=name,
                width=_setting_whole(settings, "timelineResolutionWidth", name),
                height=_setting_whole(settings, "timelineResolutionHeight", name),
                rate=_setting_number(settings, "timelineFrameRate", name),
                frames=timeline.GetEndFrame() - timeline.GetStartFrame(),
                video_items=self._video_items(timeline),
                output_space=space if isinstance(space, str) else "",
                start_frame=timeline.GetStartFrame(),
            )
        except ValueError as error:
            raise ResolveError(
                f"timeline {shown(name)} states facts that no master can match: {error}"
            ) from error

    @staticmethod
    def _video_items(timeline: Timeline) -> int:
        tracks = timeline.GetTrackCount("video")
        return sum(len(clips_on(timeline, "video", index)) for index in range(1, tracks + 1))
