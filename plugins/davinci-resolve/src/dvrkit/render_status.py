"""What `dvr-render status` shows: the render queue now and, on request, the file being rendered.

Each source is read on its own, so one that fails hides none of the others."""

from __future__ import annotations

import logging
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.deliver import MediaFacts
from dvrkit.dialogs import DialogProbe
from dvrkit.probe_rules import QcFinding
from dvrkit.readings import Read, Silent, Unread, attempt, attempt_within
from dvrkit.render_facts import shown
from dvrkit.render_reader import JobList, NoProjectError, SessionReader
from dvrkit.validate import require_positive

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

LOG = logging.getLogger(__name__)

# A call into a Resolve behind a dialog never returns, so each read waits this long at most.
READ_LIMIT_S = 30.0


def _fail(code: str, message: str) -> QcFinding:
    LOG.warning("render status: %s: %s", code, message)
    return QcFinding("fail", code, message)


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("render status: %s: %s", code, message)
    return QcFinding("warn", code, message)


@dataclass(frozen=True)
class StatusSources:
    """Everything the status reads, passed in so that tests need neither Resolve nor ffprobe."""

    connect: Callable[[], Resolve]
    dialogs: DialogProbe
    probe: Callable[[Path], MediaFacts]
    which: Callable[[str], str | None]
    clock: Callable[[], float]
    read_limit_s: float = READ_LIMIT_S

    def __post_init__(self) -> None:
        require_positive(self.read_limit_s, "the limit of a read in seconds")


@dataclass(frozen=True)
class QueueView:
    """The open project, whether Resolve renders, and the newest jobs of its queue."""

    project: str
    rendering: bool
    jobs: JobList


@dataclass(frozen=True)
class FileView:
    """A file as it is now; `age` is the seconds since it was last written."""

    path: Path
    size: int
    age: float
    facts: MediaFacts | None


@dataclass(frozen=True)
class StatusView:
    """What was read; a source that could not be read is a finding, not a missing view."""

    queue: QueueView | None
    file: FileView | None
    findings: tuple[QcFinding, ...]

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)


class StatusReader:
    """Reads Resolve and a file without changing either."""

    def __init__(self, sources: StatusSources) -> None:
        if not isinstance(sources, StatusSources):
            raise ValueError(f"the status reader needs StatusSources, got {sources!r}")
        self._sources = sources

    def read(self, file: Path | None = None) -> StatusView:
        if file is not None and not isinstance(file, Path):
            raise ValueError(f"the file to look at must be a Path, got {file!r}")
        findings: list[QcFinding] = []
        queue = self._queue(findings)
        seen = None if file is None else self._file(file, findings)
        LOG.info("status read: %d finding(s)", len(findings))
        return StatusView(queue, seen, tuple(findings))

    def _queue(self, findings: list[QcFinding]) -> QueueView | None:
        sources = self._sources
        if self._dialog_open(findings):
            return None
        connected = attempt_within(
            "the connection to Resolve", sources.read_limit_s, sources.connect
        )
        if not isinstance(connected, Read):
            findings.append(
                self._unreached(connected, "resolve_unreachable", "cannot reach Resolve")
            )
            return None
        read = attempt_within(
            "the render queue", sources.read_limit_s, lambda: self._read_queue(connected.value)
        )
        if not isinstance(read, Read):
            findings.append(self._unreached(read, "queue_unread", "cannot read the render queue"))
            return None
        if read.value is None:
            findings.append(
                _warn("no_project", "no project is open in Resolve, so there is no queue to show")
            )
        return read.value

    def _dialog_open(self, findings: list[QcFinding]) -> bool:
        looked = attempt("the dialog check", self._sources.dialogs.is_open)
        if isinstance(looked, Unread):
            # Not being able to look is not the same as no dialog; the bounded reads are the net.
            LOG.warning("going on without the dialog check: %s", looked.problem)
            return False
        if looked.value:
            findings.append(
                _fail(
                    "dialog_open",
                    "a dialog is open in Resolve and would freeze every call: dismiss it, "
                    "then run again",
                )
            )
        return looked.value

    def _unreached(self, reading: Unread, code: str, what: str) -> QcFinding:
        if isinstance(reading, Silent):
            return _fail(
                "resolve_silent",
                f"Resolve gave no answer within {self._sources.read_limit_s:g} s: a dialog may "
                "be blocking it; dismiss it and run again",
            )
        return _fail(code, f"{what}: {reading.problem}")

    @staticmethod
    def _read_queue(resolve: Resolve) -> QueueView | None:
        reader = SessionReader(resolve)
        try:
            project = reader.project_name()
        except NoProjectError:
            return None
        return QueueView(project, reader.rendering(), reader.jobs())

    def _file(self, path: Path, findings: list[QcFinding]) -> FileView | None:
        try:
            info = path.stat()
        except FileNotFoundError:
            findings.append(
                _warn(
                    "file_missing", f"{shown(path)} does not exist; has the render written it yet?"
                )
            )
            return None
        except (OSError, ValueError) as error:
            findings.append(_warn("file_unreadable", f"cannot look at {shown(path)}: {error}"))
            return None
        if not stat.S_ISREG(info.st_mode):
            findings.append(_warn("file_not_a_file", f"{shown(path)} is not a regular file"))
            return None
        age = max(self._sources.clock() - info.st_mtime, 0.0)
        if info.st_size == 0:
            findings.append(_warn("file_empty", f"{shown(path)} holds no bytes yet"))
            return FileView(path, 0, age, None)
        return FileView(path, info.st_size, age, self._facts(path, findings))

    def _facts(self, path: Path, findings: list[QcFinding]) -> MediaFacts | None:
        if not self._sources.which("ffprobe"):
            findings.append(
                _warn("ffprobe_missing", "ffprobe is not installed, so only the size is shown")
            )
            return None
        reading = attempt(f"ffprobe of {path.name}", lambda: self._sources.probe(path))
        if isinstance(reading, Unread):
            # A master being written has no index yet, so ffprobe fails on it until the end.
            findings.append(
                _warn(
                    "file_unreadable",
                    f"ffprobe cannot read {shown(path.name)}: {shown(reading.problem, 100)}; "
                    "a file still being written has no index yet",
                )
            )
            return None
        return reading.value
