"""Runs the render of a plan and checks what came out: Resolve writes it, ffprobe judges it."""

from __future__ import annotations

import json
import logging
import shlex
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from dvrkit.deliver import MediaFacts
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.probe_rules import QcFinding
from dvrkit.readings import Read, Reading, Unread, attempt
from dvrkit.render_facts import check_master, probe_finding, shown
from dvrkit.render_plan import RenderPlan
from dvrkit.render_reader import SessionReader, answering
from dvrkit.renders import Renderer
from dvrkit.session import ResolveSession
from dvrkit.validate import require_positive

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

LOG = logging.getLogger(__name__)

WATCH_INTERVAL_S = 1.0
# The pages OpenPage was measured to take and read back; Resolve is returned only to these.
RESTORED_PAGES = ("edit", "color")


class SoundJudge(Protocol):
    """Judges the sound of a finished master from its probed facts; `before` reads, ahead of the
    render, what the master is judged against. dvrkit.render_sound makes one."""

    def before(self, timeline: Timeline) -> None: ...

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]: ...


class PictureJudge(Protocol):
    """Judges the pictures of a finished master from its probed facts. dvrkit.cut_frames makes
    one."""

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]: ...


class ReportError(ResolveError):
    """The report of a run could not be written; the master it describes is untouched."""


def _fail(code: str, message: str) -> QcFinding:
    LOG.warning("render run: %s: %s", code, message)
    return QcFinding("fail", code, message)


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("render run: %s: %s", code, message)
    return QcFinding("warn", code, message)


@dataclass(frozen=True)
class RunOutcome:
    """What a run did; `findings` are the plan's warnings first, then what the run found."""

    plan: RenderPlan
    # True when the renderer saw the job through and found the file written.
    rendered: bool
    # The queue record of the job this run queued, and the status Resolve gave it at the end.
    job: Mapping[str, Mapping[str, object]] | None
    size: int | None
    facts: MediaFacts | None
    findings: tuple[QcFinding, ...]

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)


@dataclass(frozen=True)
class _Ending:
    """How the render call ended; `running` is Resolve rendering on after a call that gave up."""

    done: bool
    running: bool = False


def _size_of(path: Path) -> int | None:
    """The bytes of a regular file, or None when there is no such file."""
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


class MasterRun:
    """Renders the plan through the guarded renderer, then reads back the job and the file."""

    def __init__(
        self,
        session: ResolveSession,
        probe: Callable[[Path], MediaFacts],
        on_stuck: Callable[[], None],
        watch_s: float = WATCH_INTERVAL_S,
        sound: SoundJudge | None = None,
        cuts: PictureJudge | None = None,
    ) -> None:
        if not isinstance(session, ResolveSession):
            raise ValueError(f"a run needs a ResolveSession, got {session!r}")
        if sound is not None and not (callable(sound) and callable(getattr(sound, "before", None))):
            raise ValueError(f"the sound check must be callable and have before, got {sound!r}")
        if cuts is not None and not callable(cuts):
            raise ValueError(f"the cut check must be callable, got {cuts!r}")
        self._session = session
        self._probe = probe
        self._on_stuck = on_stuck
        self._watch_s = require_positive(watch_s, "the dialog watch interval in seconds")
        self._sound = sound
        self._cuts = cuts

    def run(self, plan: RenderPlan, timeout_s: float) -> RunOutcome:
        """Renders and checks; a ResolveError out of here means Resolve was changed in no way."""
        self._require_runnable(plan)
        renderer = Renderer(self._session, plan.directory, timeout_s=timeout_s)
        reader = SessionReader(self._session.resolve)
        findings = list(plan.findings)
        with dialog_watchdog(self._session.dialogs, self._watch_s, self._on_stuck):
            # Read first: the render, and a read of the render mode, move the screen to Deliver.
            found = attempt("the page before the render", self._session.resolve.GetCurrentPage)
            timeline = self._session.require_timeline(plan.timeline.name)
            if self._sound is not None:
                # Read before the render, so the expectation is what the render plays.
                self._sound.before(timeline)
            before = self._queued_ids(reader)
            ending = self._render(renderer, timeline, plan, reader, findings)
            job = self._job_of(reader, plan, before, ending.done, findings)
            findings.extend(self._restore_page(found, ending))
        if ending.running and job is not None:
            findings.append(self._still_rendering(plan))
        size, facts = self._file_of(plan, ending, findings)
        outcome = RunOutcome(plan, ending.done, job, size, facts, tuple(findings))
        LOG.info(
            "run of %r ended: rendered=%s, %d finding(s), %s",
            plan.timeline.name,
            ending.done,
            len(findings),
            "failed" if outcome.failed else "passed",
        )
        return outcome

    def _require_runnable(self, plan: RenderPlan) -> None:
        if not isinstance(plan, RenderPlan):
            raise ValueError(f"a run needs a RenderPlan, got {plan!r}")
        if plan.failed:
            raise ValueError("a plan with a failing finding is never run")
        if plan.project != self._session.project_name:
            raise ValueError(
                f"the plan is for project {plan.project!r}, the session is bound to "
                f"{self._session.project_name!r}"
            )

    def _page_now(self) -> str:
        now = attempt("the page after the render", self._session.resolve.GetCurrentPage)
        return f"the {shown(now.value)} page" if isinstance(now, Read) else "a page it cannot name"

    def _restore_page(self, found: Reading[object], ending: _Ending) -> list[QcFinding]:
        """Returns Resolve to the edit or color page it was on and reads that back; any other page
        it was on is named, since OpenPage was measured only for those two."""
        if isinstance(found, Unread) or not isinstance(found.value, str):
            why = found.problem if isinstance(found, Unread) else f"it read {found.value!r}"
            return [
                _warn(
                    "page_not_restored",
                    f"the page before the render is unknown ({why}), so Resolve is left on "
                    f"{self._page_now()}",
                )
            ]
        page = found.value
        if page not in RESTORED_PAGES:
            if page == "deliver":
                return []
            return [
                _warn(
                    "page_not_restored",
                    f"Resolve was on the {shown(page)} page before the render and is left on "
                    f"{self._page_now()}: only the edit and color pages are returned to",
                )
            ]
        if ending.running:
            # Opening a page while Resolve renders is UNTESTED: the sandbox opened one only after
            # the job had ended.
            return [
                _warn(
                    "page_not_restored",
                    f"Resolve still renders, so it is left on {self._page_now()} and not "
                    f"returned to the {page} page it was on",
                )
            ]
        opened = attempt(f"the return to the {page} page", lambda: self._session.open_page(page))
        if isinstance(opened, Unread):
            return [
                _warn(
                    "page_not_restored",
                    f"Resolve was not returned to the {page} page it was on: {opened.problem}",
                )
            ]
        LOG.info("returned Resolve to the %s page it was on before the render", page)
        return []

    @staticmethod
    def _queued_ids(reader: SessionReader) -> set[str]:
        reading = attempt("the render queue before the render", reader.records)
        if isinstance(reading, Unread):
            # An unreadable queue counts as an empty one: name and folder alone then pick the job.
            return set()
        return {str(record.get("JobId")) for record in reading.value}

    @staticmethod
    def _render(
        renderer: Renderer,
        timeline: Timeline,
        plan: RenderPlan,
        reader: SessionReader,
        findings: list[QcFinding],
    ) -> _Ending:
        LOG.info("rendering timeline %r to %s", plan.timeline.name, plan.target)
        try:
            answering(
                f"rendering timeline {shown(plan.timeline.name)}",
                lambda: renderer.render(timeline, plan.name, plan.spec, plan.frame_range),
            )
        except ResolveError as error:
            findings.append(_fail("render_failed", f"the render did not finish cleanly: {error}"))
            asked = attempt("whether Resolve still renders", reader.rendering)
            return _Ending(done=False, running=isinstance(asked, Read) and asked.value)
        return _Ending(done=True)

    @staticmethod
    def _still_rendering(plan: RenderPlan) -> QcFinding:
        return _fail(
            "still_rendering",
            "Resolve is still rendering, perhaps this job: wait for it to end, then run "
            f"dvr-render status --file {shlex.quote(str(plan.target))}",
        )

    @staticmethod
    def _job_of(
        reader: SessionReader,
        plan: RenderPlan,
        before: set[str],
        rendered: bool,
        findings: list[QcFinding],
    ) -> dict[str, dict[str, object]] | None:
        reading = attempt("the render queue after the render", reader.records)
        if isinstance(reading, Unread):
            findings.append(
                _warn("job_record_unread", f"the render queue could not be read: {reading.problem}")
            )
            return None
        # Jobs that were queued before this run, even for the same name, are not its own.
        ours = [
            record
            for record in reading.value
            if record.get("OutputFilename") == plan.target.name
            and record.get("TargetDir") == str(plan.directory)
            and str(record.get("JobId")) not in before
        ]
        if not ours:
            if rendered:
                findings.append(
                    _warn(
                        "job_record_missing",
                        f"the render queue holds no new job for {shown(plan.target.name)}",
                    )
                )
            return None
        if len(ours) > 1:
            findings.append(
                _warn(
                    "job_record_ambiguous",
                    f"{len(ours)} new queue entries name {shown(plan.target.name)}; "
                    "the last is recorded",
                )
            )
        record = ours[-1]
        status = attempt("the job status", lambda: reader.status_of(str(record.get("JobId"))))
        return {"record": record, "status": status.value if isinstance(status, Read) else {}}

    def _file_of(
        self, plan: RenderPlan, ending: _Ending, findings: list[QcFinding]
    ) -> tuple[int | None, MediaFacts | None]:
        size = _size_of(plan.target)
        if ending.done and not size:
            findings.append(
                _fail(
                    "master_missing",
                    f"{shown(plan.target)} is missing or empty, though the render ended",
                )
            )
        # A file Resolve is still writing has no index yet, so ffprobe would only misjudge it.
        if not size or ending.running:
            return size, None
        return size, self._look_at(plan, findings)

    def _look_at(self, plan: RenderPlan, findings: list[QcFinding]) -> MediaFacts | None:
        reading = attempt(f"ffprobe of {plan.target.name}", lambda: self._probe(plan.target))
        if isinstance(reading, Unread):
            findings.append(probe_finding(ResolveError(reading.problem)))
            return None
        findings.extend(check_master(plan.master, reading.value))
        if self._sound is not None:
            findings.extend(self._judge_sound(self._sound, plan.target, reading.value))
        if self._cuts is not None:
            findings.extend(self._judge_cuts(self._cuts, plan.target, reading.value))
        return reading.value

    @staticmethod
    def _judge_sound(sound: SoundJudge, target: Path, facts: MediaFacts) -> list[QcFinding]:
        judged = attempt(f"the sound of {target.name}", lambda: sound(target, facts))
        if isinstance(judged, Unread):
            return [_warn("sound_unchecked", f"the sound check did not finish: {judged.problem}")]
        return judged.value

    @staticmethod
    def _judge_cuts(cuts: PictureJudge, target: Path, facts: MediaFacts) -> list[QcFinding]:
        judged = attempt(f"the cuts of {target.name}", lambda: cuts(target, facts))
        if isinstance(judged, Unread):
            return [_warn("cuts_unchecked", f"the cut check did not finish: {judged.problem}")]
        return judged.value


def _serialised(document: Mapping[str, object]) -> bytes:
    try:
        text = json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    except (TypeError, ValueError) as error:
        raise ReportError(f"the report cannot be written as JSON: {error}") from error
    # A lone surrogate is no UTF-8, but its escape is the JSON spelling of that very character.
    return text.encode("utf-8", errors="backslashreplace")


def write_report(path: Path, document: Mapping[str, object]) -> None:
    """Writes the report to a file that must not exist; a link, even a dangling one, is refused."""
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError(f"the report path must be an absolute Path, got {path!r}")
    if not isinstance(document, Mapping):
        raise ValueError(f"the report must be a mapping, got {document!r}")
    data = _serialised(document)
    created = False
    try:
        # Exclusive create, so a parallel run cannot slip in between a check and the write.
        with path.open("xb") as handle:
            created = True
            handle.write(data)
    except FileExistsError as error:
        raise ReportError(f"{shown(path)} already exists and is never overwritten") from error
    except OSError as error:
        if created:
            _remove_partial(path)
        raise ReportError(f"cannot write the report {shown(path)}: {error}") from error
    LOG.info("wrote the report %s (%d bytes)", path, len(data))


def _remove_partial(path: Path) -> None:
    # The file was created by this very call, so removing what is left of it deletes no work.
    try:
        path.unlink()
    except OSError as error:
        LOG.warning("could not remove the half-written report %s: %s", path, error)
