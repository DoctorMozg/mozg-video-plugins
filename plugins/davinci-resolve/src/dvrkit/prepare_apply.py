"""Runs a plan: one ffmpeg process per file, each file checked before it gets its name."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from dvrkit.cli_io import PART_SUFFIX, claim, part_path, place, remove_own
from dvrkit.prepare_ffmpeg import Conversion, Converter, FfmpegError, FfmpegUnavailableError
from dvrkit.prepare_io import Hasher, PrepareInputError, Prober
from dvrkit.prepare_model import (
    Conflict,
    ConflictProblem,
    Plan,
    PlanItem,
    Recipe,
    shown,
)
from dvrkit.prepare_plan import blockers
from dvrkit.prepare_report import PrepareReport, ReportItem, write_report
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts, ProbeError
from dvrkit.probe_rules import QcFinding
from dvrkit.stamps import utc_stamp_at

LOG = logging.getLogger(__name__)

# The codes of the failures found here; a verification failure keeps the code of its check.
SOURCE_CHANGED = "source_changed"
SOURCE_UNREADABLE = "source_unreadable"
TARGET_EXISTS: ConflictProblem = "target_exists"
PART_LEFTOVER: ConflictProblem = "part_leftover"
FFMPEG_FAILED = "ffmpeg_failed"
FFMPEG_MISSING = "ffmpeg_unavailable"
PREPARED_UNREADABLE = "prepared_unreadable"
IO_ERROR = "io_error"
SHARED_FAILED = "shared_file_failed"


class _Failure(Exception):
    """A file that could not be made; `findings` are what verification found, if it got that far."""

    def __init__(
        self,
        code: str,
        message: str,
        findings: tuple[QcFinding, ...] = (),
        after: MediaFacts | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.findings = findings
        self.after = after


def _target_of(item: PlanItem) -> tuple[Recipe, Path, MediaFacts | None]:
    """What an item is made by; a title card alone has no facts, since it is drawn."""
    recipe = item.recipe
    drawn = recipe is not None and recipe.made is not None and recipe.made.kind == "title"
    if recipe is None or item.target is None or (item.facts is None and not drawn):
        raise ValueError(
            f"item {item.key!r} is to be prepared and needs a recipe, target and facts"
        )
    return recipe, item.target, item.facts


def _check_items(items: tuple[PlanItem, ...]) -> None:
    """Refuses a plan that cannot be run whole, so that nothing is made and then abandoned."""
    makers: set[tuple[str, str]] = set()
    for item in items:
        if item.outcome != "prepare":
            continue
        if item.shares is None:
            _target_of(item)
            makers.add((item.kind, item.key))
        elif (item.kind, item.shares) not in makers:
            raise ValueError(
                f"item {item.key!r} shares {item.shares!r}, which the plan does not make before it"
            )


def _facts_of(item: PlanItem) -> dict[str, object] | None:
    return None if item.facts is None else item.facts.as_dict()


class Applier:
    """Makes the files of a plan and writes the report; the originals are only read."""

    def __init__(
        self,
        prober: Prober,
        hasher: Hasher,
        converter: Converter,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._prober = prober
        self._hasher = hasher
        self._converter = converter
        self._clock = clock
        self._verifier = Verifier()

    def apply(self, plan: Plan) -> PrepareReport:
        """Runs every item in plan order; a file that fails is reported and the run goes on."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {type(plan).__name__}")
        if not plan.startable:
            raise ValueError(f"the plan cannot be started: {'; '.join(blockers(plan))}")
        _check_items(plan.items)
        self._make_folder(plan.out)
        entries: list[ReportItem] = []
        for item in plan.items:
            entries.append(self._entry(item, entries))
        report = PrepareReport(
            created_at=utc_stamp_at(self._clock()),
            out=plan.out,
            silence=plan.silence,
            audio_rate=plan.audio_rate,
            items=tuple(entries),
            skipped=plan.skipped,
            manifest=plan.manifest,
        )
        self._write(report)
        LOG.info("run ended: %s", ", ".join(f"{n} {name}" for name, n in report.counts().items()))
        return report

    @staticmethod
    def _make_folder(out: Path) -> None:
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise PrepareInputError(
                f"the target folder {shown(out)} cannot be made ({error.strerror or error})"
            ) from error

    @staticmethod
    def _write(report: PrepareReport) -> None:
        try:
            write_report(report, report.out)
        except OSError as error:
            LOG.error("the report could not be written: %s", error)
            raise PrepareInputError(
                f"the report could not be written ({error.strerror or error}); "
                f"the prepared files are in {shown(report.out)}"
            ) from error

    def _entry(self, item: PlanItem, done: list[ReportItem]) -> ReportItem:
        if item.outcome == "refused":
            return self._refused(item)
        if item.outcome == "unchanged":
            return self._unchanged(item)
        if item.shares is not None:
            return self._shared(item, done)
        try:
            return self._make(item)
        except FfmpegUnavailableError as error:
            # With nothing made yet the call could not run; later on the report must still be kept.
            if not any(each.status == "prepared" for each in done):
                raise
            return self._failed(item, _Failure(FFMPEG_MISSING, str(error)))

    def _refused(self, item: PlanItem) -> ReportItem:
        why = QcFinding("fail", item.reason_code or "refused", item.reason or "refused")
        return ReportItem(
            key=item.key,
            kind=item.kind,
            status="refused",
            source=item.source.path,
            source_sha256=item.source.sha256,
            facts_before=_facts_of(item),
            findings=(why, *(each for each in item.findings if each != why)),
        )

    def _unchanged(self, item: PlanItem) -> ReportItem:
        LOG.info("%s %s needs nothing: it stays where it is", item.kind, shown(item.key))
        return ReportItem(
            key=item.key,
            kind=item.kind,
            status="unchanged",
            source=item.source.path,
            source_sha256=item.source.sha256,
            prepared=item.source.path,
            prepared_sha256=item.source.sha256,
            facts_before=_facts_of(item),
            facts_after=_facts_of(item),
            findings=item.findings,
        )

    def _shared(self, item: PlanItem, done: list[ReportItem]) -> ReportItem:
        owner = next(each for each in done if (each.kind, each.key) == (item.kind, item.shares))
        if owner.status != "prepared":
            message = f"the file shared with {owner.key!r} was not made: {owner.reason}"
            return self._failed(item, _Failure(SHARED_FAILED, message), shares=owner.key)
        LOG.info("%s %s uses the file of %s", item.kind, shown(item.key), shown(owner.key))
        return ReportItem(
            key=item.key,
            kind=item.kind,
            status="prepared",
            source=item.source.path,
            source_sha256=item.source.sha256,
            prepared=owner.prepared,
            prepared_sha256=owner.prepared_sha256,
            actions=item.actions,
            facts_before=_facts_of(item),
            facts_after=owner.facts_after,
            findings=item.findings,
            shares=owner.key,
        )

    def _make(self, item: PlanItem) -> ReportItem:
        recipe, target, before = _target_of(item)
        part = part_path(target)
        try:
            self._recheck(item, target)
            sha256, after, findings = self._build(item, recipe, before, part)
        except _Failure as failure:
            return self._failed(item, failure)
        except FfmpegUnavailableError:
            raise
        except FfmpegError as error:
            return self._failed(item, _Failure(FFMPEG_FAILED, str(error)))
        except ProbeError as error:
            return self._failed(item, _Failure(PREPARED_UNREADABLE, str(error)))
        except OSError as error:
            return self._failed(item, _Failure(IO_ERROR, f"{error.strerror or error}"))
        LOG.info("%s %s prepared: %s", item.kind, shown(item.key), shown(target))
        return ReportItem(
            key=item.key,
            kind=item.kind,
            status="prepared",
            source=item.source.path,
            source_sha256=item.source.sha256,
            prepared=target,
            prepared_sha256=sha256,
            actions=item.actions,
            facts_before=_facts_of(item),
            facts_after=replace(after, path=target).as_dict(),
            findings=(*item.findings, *findings),
            duck=recipe.duck,
        )

    def _recheck(self, item: PlanItem, target: Path) -> None:
        """Stops when the source changed or the target name was taken since the plan was made."""
        try:
            found = self._hasher.hash_file(item.source.path)
        except OSError as error:
            message = f"the source cannot be read ({error.strerror or error})"
            raise _Failure(SOURCE_UNREADABLE, message) from error
        if found != item.source.sha256:
            raise _Failure(SOURCE_CHANGED, "the source changed since the plan: its SHA-256 differs")
        if os.path.lexists(target):
            raise _Failure(TARGET_EXISTS, Conflict(target, TARGET_EXISTS).message)

    def _build(
        self, item: PlanItem, recipe: Recipe, before: MediaFacts | None, part: Path
    ) -> tuple[str, MediaFacts, tuple[QcFinding, ...]]:
        """Converts into the claimed `.part`, checks it and gives it its name, or removes it."""
        target = part.with_name(part.name.removesuffix(PART_SUFFIX))
        try:
            claim(part)
        except FileExistsError as error:
            raise _Failure(PART_LEFTOVER, Conflict(part, PART_LEFTOVER).message) from error
        try:
            seconds = None if before is None else before.duration_s
            conversion = Conversion(item.source.path, part, recipe, seconds)
            self._converter.convert(conversion)
            after = self._prober.probe(part)
            found = self._verifier.verify(before, recipe, after)
            first = next((each for each in found if each.level == "fail"), None)
            if first is not None:
                raise _Failure(first.code, first.message, found, after)
            sha256 = self._hasher.hash_file(part)
            try:
                place(part, target)
            except FileExistsError as error:
                raise _Failure(TARGET_EXISTS, Conflict(target, TARGET_EXISTS).message) from error
        except BaseException:
            remove_own(part)
            raise
        return sha256, after, found

    def _failed(self, item: PlanItem, failure: _Failure, shares: str | None = None) -> ReportItem:
        LOG.warning(
            "%s %s failed (%s): %s", item.kind, shown(item.key), failure.code, failure.message
        )
        why = QcFinding("fail", failure.code, failure.message)
        others = (*failure.findings, *item.findings)
        return ReportItem(
            key=item.key,
            kind=item.kind,
            status="failed",
            source=item.source.path,
            source_sha256=item.source.sha256,
            actions=item.actions,
            facts_before=_facts_of(item),
            facts_after=None if failure.after is None else failure.after.as_dict(),
            findings=(why, *(each for each in others if each != why)),
            shares=shares,
        )
