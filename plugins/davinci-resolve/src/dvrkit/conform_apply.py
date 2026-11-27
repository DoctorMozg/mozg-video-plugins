"""`dvr-conform apply`: an approved plan becomes a new timeline in the open Resolve project.

The plan is the only input and the manifest is never read. Before Resolve is touched the plan is
loaded, must not be blocked, and every file it lists must be as it was planned. Then, under the
dialog watchdog: connect without switching projects, check the names are free, make the bin
"dvr <run>", build, read everything back, save, read back again. A failure after the bin exists
parks the timeline and still writes the report. No backup is taken here: run dvr-backup first.
"""

from __future__ import annotations

import logging
import os
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.conform_audit import AuditScope, TimelineAuditor, has_failed
from dvrkit.conform_build import (
    TIMELINE_ROLE,
    LutShelf,
    Target,
    TimelineBuilder,
    audio_track_problem,
    video_track_problem,
)
from dvrkit.conform_files import Hasher, sha256_of_file
from dvrkit.conform_inputs import load_json
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_report import (
    ConformReport,
    Counts,
    ItemRef,
    PlanRef,
    Status,
    TimelineRef,
    write_new_file,
)
from dvrkit.conform_run import shown_path
from dvrkit.conform_values import MediaFile, PlannedLook
from dvrkit.dialogs import dialog_watchdog, end_script
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from dvrkit.names import RunNames
from dvrkit.report import capped, quoted
from dvrkit.session import ResolveSession
from dvrkit.stage import Connector, RunStage
from dvrkit.stamps import utc_stamp_at
from dvrkit.track_items import placed_items
from dvrkit.validate import require_positive, require_text

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

LOG = logging.getLogger(__name__)

SHOWN_PROBLEMS = 5
REPORT_SUFFIX = ".conform_report.json"
SRT_SUFFIX = ".srt"
PAGE = "edit"
# Resolve's LUT folder on Linux, where SetLUT finds a LUT (ledger colour-lut-must-be-in-library).
RESOLVE_LUTS = Path("/opt/resolve/LUT")


def _resolve_id(clip: TimelineItem) -> str | None:
    """Resolve's own id of a clip, None when it answers no text; a hint, never what finds it."""
    answer = clip.GetUniqueId()
    return answer if isinstance(answer, str) and answer.strip() else None


def _item_refs(timeline: Timeline, plan: ConformPlan) -> tuple[tuple[ItemRef, ...], list[Finding]]:
    """The clips at the places the plan names; a timeline that cannot be read gives none and a
    warning, so the report is still written."""
    try:
        found = placed_items(timeline, plan)
        refs = tuple(
            ItemRef(each.planned.key, each.planned.role, _resolve_id(each.clip)) for each in found
        )
    except Exception as error:
        LOG.exception("the items of the timeline could not be read for the report")
        message = f"the report lists no items: reading the timeline failed: {error}"
        return (), [Finding("warn", "items_unread", "", message)]
    return refs, []


class ApplyRefused(ResolveError):
    """The apply stopped before Resolve was changed, because the call could not run as asked."""


class InputRefused(ApplyRefused):
    """The apply stopped before Resolve was changed, because the plan or its files are at fault."""


@dataclass(frozen=True)
class ApplyRequest:
    """What one apply is asked to do; the report and the caption file go into `work_dir`."""

    plan_path: Path
    project: str
    run: str
    work_dir: Path

    def __post_init__(self) -> None:
        for name in ("plan_path", "work_dir"):
            if not isinstance(getattr(self, name), Path):
                raise ValueError(f"{name} must be a Path, got {quoted(getattr(self, name))}")
        require_text(self.project, "project")
        # The bin and timeline names are built from the run; a bad one fails here, not in Resolve.
        RunNames(self.run)


@dataclass(frozen=True)
class ApplySources:
    """What the apply reaches outside itself, handed in so that tests can replace each part;
    without `luts` a plan that carries a series LUT is not built."""

    connect: Connector
    hasher: Hasher
    clock: Callable[[], float]
    on_stuck: Callable[[], None]
    watch_s: float
    luts: LutShelf | None = None

    def __post_init__(self) -> None:
        for name in ("connect", "hasher", "clock", "on_stuck"):
            if not callable(getattr(self, name)):
                raise ValueError(f"{name} must be callable, got {quoted(getattr(self, name))}")
        require_positive(self.watch_s, "watch_s")
        if self.luts is not None and not isinstance(self.luts, LutShelf):
            raise ValueError(f"luts must be a LutShelf, got {quoted(self.luts)}")

    @classmethod
    def system(cls) -> ApplySources:
        return cls(
            connect=ResolveSession.connect,
            hasher=sha256_of_file,
            clock=time.time,
            on_stuck=end_script,
            watch_s=1.0,
            luts=LutShelf(RESOLVE_LUTS),
        )


@dataclass(frozen=True)
class ApplyResult:
    """The report of a run that changed Resolve, and where it was written, if it could be."""

    report: ConformReport
    report_path: Path | None
    report_error: str | None

    @property
    def succeeded(self) -> bool:
        return not self.report.failed and self.report_error is None


@dataclass(frozen=True)
class LoadedPlan:
    plan: ConformPlan
    ref: PlanRef


@dataclass(frozen=True)
class Targets:
    """The files a run writes; the caption file is used only when the plan has captions."""

    report: Path
    srt: Path


def load_plan(path: Path) -> LoadedPlan:
    """Reads a plan file; the SHA-256 in the result is that of the bytes the plan came from."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    loaded = load_json(path, "the plan")
    plan = ConformPlan.from_json(loaded.text)
    return LoadedPlan(plan, PlanRef(str(loaded.path), loaded.sha256))


class InputChecker:
    """Everything that can be settled before Resolve is touched."""

    def __init__(self, hasher: Hasher) -> None:
        self._hasher = hasher

    @staticmethod
    def check_plan(plan: ConformPlan) -> None:
        blockers = plan.blockers
        if blockers:
            listed = capped(
                [
                    f"{finding.code} at {finding.path or '<plan>'}: {finding.message}"
                    for finding in blockers
                ],
                SHOWN_PROBLEMS,
                "; ",
            )
            raise InputRefused(
                f"the plan is blocked by {len(blockers)} failure(s), so nothing was changed: "
                f"{listed}"
            )
        if plan.totals.placed == 0:
            raise InputRefused("the plan places no picture, so there is nothing to build")
        problem = audio_track_problem(plan) or video_track_problem(plan)
        if problem is not None:
            raise InputRefused(problem)

    @staticmethod
    def targets(request: ApplyRequest, plan: ConformPlan) -> Targets:
        folder = Path(os.path.abspath(request.work_dir))
        if not folder.is_dir():
            raise ApplyRefused(f"the work folder {shown_path(folder)} is not an existing folder")
        # The run name keeps a second try, under a new run name, from meeting the first one's files.
        stem = f"{request.plan_path.stem}.{request.run}"
        targets = Targets(folder / f"{stem}{REPORT_SUFFIX}", folder / f"{stem}{SRT_SUFFIX}")
        wanted = (targets.report, targets.srt) if plan.captions else (targets.report,)
        # lexists: a dangling symlink is a path too, and writing through it would create its target.
        taken = [shown_path(path) for path in wanted if os.path.lexists(path)]
        if taken:
            raise ApplyRefused(
                f"apply never overwrites, and {', '.join(taken)} already exists: move it, or use "
                "another --work-dir or run name"
            )
        return targets

    def check_media(self, plan: ConformPlan) -> None:
        """Every file must be there, as large and with the content it had when the plan was made."""
        digests: dict[Path, str] = {}
        problems = [
            problem
            for media in plan.media
            if (problem := self._problem(media, digests)) is not None
        ]
        look = plan.project.look
        if look is not None and (problem := self._look_problem(look)) is not None:
            problems.append(problem)
        if problems:
            raise InputRefused(
                f"{len(problems)} file(s) of the plan are not as they were planned, so nothing "
                f"was changed: {capped(problems, SHOWN_PROBLEMS, '; ')}; plan again"
            )
        LOG.info("all %d file(s) of the plan are as planned", len(plan.media))

    def _problem(self, media: MediaFile, digests: dict[Path, str]) -> str | None:
        path = Path(media.path)
        shown = f"{media.key}: {shown_path(path)}"
        try:
            info = path.stat()
        except FileNotFoundError:
            return f"{shown} is gone"
        except OSError as error:
            return f"{shown} cannot be read ({error.strerror or error})"
        if not stat.S_ISREG(info.st_mode):
            return f"{shown} is not a file"
        if info.st_size != media.bytes:
            return f"{shown} has {info.st_size} bytes, the plan says {media.bytes}"
        try:
            digest = digests.get(path)
            if digest is None:
                digest = digests[path] = self._hasher(path)
        except OSError as error:
            return f"{shown} cannot be read ({error.strerror or error})"
        return None if digest == media.sha256 else f"{shown} has other content than when planned"

    def _look_problem(self, look: PlannedLook) -> str | None:
        path = Path(look.path)
        shown = f"the series LUT {shown_path(path)}"
        try:
            digest = self._hasher(path) if path.is_file() else None
        except OSError as error:
            return f"{shown} cannot be read ({error.strerror or error})"
        if digest is None:
            return f"{shown} is gone or not a file"
        return None if digest == look.sha256 else f"{shown} has other content than when planned"


@dataclass(frozen=True)
class _Job:
    request: ApplyRequest
    names: RunNames
    loaded: LoadedPlan
    targets: Targets


class ConformApplier:
    """Applies one plan; every part that reaches outside is handed in through the sources."""

    def __init__(self, sources: ApplySources) -> None:
        if not isinstance(sources, ApplySources):
            raise ValueError(f"sources must be ApplySources, got {quoted(sources)}")
        self._sources = sources
        self._inputs = InputChecker(sources.hasher)

    def apply(self, request: ApplyRequest) -> ApplyResult:
        """Builds the timeline; ApplyRefused before Resolve is touched, else the report."""
        if not isinstance(request, ApplyRequest):
            raise ValueError(f"request must be an ApplyRequest, got {quoted(request)}")
        loaded = load_plan(request.plan_path)
        self._inputs.check_plan(loaded.plan)
        targets = self._inputs.targets(request, loaded.plan)
        self._inputs.check_media(loaded.plan)
        job = _Job(request, RunNames(request.run), loaded, targets)
        session = self._sources.connect(request.project, open_if_needed=False)
        # A different open project ends the run here, before a page or a name is touched.
        open_project = session.project.GetName()
        LOG.info("applying %s to project %r as run %r", loaded.ref.path, open_project, request.run)
        with dialog_watchdog(session.dialogs, self._sources.watch_s, self._sources.on_stuck):
            return self._run(session, job)

    def _run(self, session: ResolveSession, job: _Job) -> ApplyResult:
        session.open_page(PAGE)
        session.assert_timelines_free([job.names.timeline(TIMELINE_ROLE)])
        stage = RunStage(session, job.names, ())
        builder = TimelineBuilder(
            session, stage, job.loaded.plan, job.targets.srt, luts=self._sources.luts
        )
        with stage.run_bin(create=True):
            findings, failure = self._build(session, builder, job.loaded.plan)
            parked_as = None
            if failure is not None or has_failed(findings):
                parked_as = self._park(stage, builder, findings)
        report = self._report(job, builder, (*findings, *self._failure(failure)), parked_as)
        return self._write(report, job.targets.report)

    @staticmethod
    def _build(
        session: ResolveSession, builder: TimelineBuilder, plan: ConformPlan
    ) -> tuple[list[Finding], Exception | None]:
        try:
            target = builder.build()
            found = ConformApplier._verified(session, builder, target, plan)
        except Exception as error:
            # Whatever broke after the bin exists, the timeline is parked and the report written.
            LOG.exception("the conform failed")
            return list(builder.progress.findings), error
        return [*builder.progress.findings, *found], None

    @staticmethod
    def _verified(
        session: ResolveSession, builder: TimelineBuilder, target: Target, plan: ConformPlan
    ) -> tuple[Finding, ...]:
        progress = builder.progress
        scope = AuditScope(target.origin, progress.captions, tuple(progress.markers))
        auditor = TimelineAuditor(plan, scope)
        found = auditor.audit(target.timeline)
        if has_failed(found):
            return found
        session.save()
        # A save has dropped items before (ledger timeline-append-errored-chunk-lost-on-save).
        return auditor.audit(target.timeline)

    @staticmethod
    def _failure(failure: Exception | None) -> tuple[Finding, ...]:
        if failure is None:
            return ()
        text = str(failure).strip() or "no message"
        shown = text if isinstance(failure, ResolveError) else f"{type(failure).__name__}: {text}"
        return (Finding("fail", "build_failed", "", shown),)

    def _park(
        self, stage: RunStage, builder: TimelineBuilder, findings: list[Finding]
    ) -> str | None:
        """Renames the failed timeline; the clips stay in the bin, nothing is deleted."""
        timeline = builder.progress.timeline
        if timeline is None:
            return None
        try:
            stamp = time.strftime("%H%M%S", time.gmtime(self._sources.clock()))
            before = timeline.GetName()
            stage.park(timeline, stamp)
            after = timeline.GetName()
        except Exception as error:
            LOG.exception("could not park the failed timeline")
            message = f"the failed timeline was not renamed: {error}"
            findings.append(Finding("warn", "park_failed", "", message))
            return None
        if after == before:
            message = "the failed timeline kept its name: remove it by hand"
            findings.append(Finding("warn", "park_failed", "", message))
            return None
        return after

    def _report(
        self,
        job: _Job,
        builder: TimelineBuilder,
        findings: tuple[Finding, ...],
        parked_as: str | None,
    ) -> ConformReport:
        plan, progress = job.loaded.plan, builder.progress
        info = plan.project
        timeline = None
        items: tuple[ItemRef, ...] = ()
        if progress.timeline is not None:
            name = job.names.timeline(TIMELINE_ROLE)
            shape = (info.timeline_fps, info.width, info.height)
            timeline = TimelineRef(name, parked_as, progress.origin, *shape)
            items, unread = _item_refs(progress.timeline, plan)
            findings = (*findings, *unread)
        counts = Counts(
            pictures=progress.pictures,
            gaps=plan.totals.gaps,
            inserts=progress.inserts,
            inserts_left_out=plan.totals.inserts_skipped,
            stems=progress.stems,
            captions=len(plan.captions) if progress.captions else 0,
            markers_placed=len(progress.markers),
            markers_refused=progress.refused_markers,
        )
        status: Status = "failed" if has_failed(findings) else "built"
        LOG.info("run %r finished: %s", job.request.run, status)
        return ConformReport(
            created_at=utc_stamp_at(self._sources.clock()),
            status=status,
            plan=job.loaded.ref,
            project=job.request.project,
            run=job.request.run,
            bin=job.names.bin,
            timeline=timeline,
            counts=counts,
            items=items,
            findings=findings,
        )

    @staticmethod
    def _write(report: ConformReport, path: Path) -> ApplyResult:
        try:
            write_new_file(path, report.to_json())
        except OSError as error:
            LOG.error("could not write the report %s: %s", path, error)
            reason = error.strerror or str(error)
            return ApplyResult(
                report, None, f"the report could not be written to {shown_path(path)}: {reason}"
            )
        return ApplyResult(report, path, None)
