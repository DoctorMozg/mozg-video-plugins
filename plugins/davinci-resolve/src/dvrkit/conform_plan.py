"""`dvr-conform plan`: a manifest, an optional prepare report and the media files become a plan.
Nothing is written and Resolve is never touched; `describe()` is the text a person approves.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from dvrkit.conform_audio import StemPlacer, channel_findings
from dvrkit.conform_files import FileInspector, Hasher, Prober, sha256_of_file
from dvrkit.conform_fills import FillAudit
from dvrkit.conform_graphics import GraphicsPlacer
from dvrkit.conform_inputs import LoadedJson, PreparedReport, load_json, read_report
from dvrkit.conform_inserts import InsertPlacer, give_sound_lanes
from dvrkit.conform_layout import PictureLayouter
from dvrkit.conform_manifest import ManifestView, read_manifest
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_pictures import PictureChooser
from dvrkit.conform_run import (
    STALE_MODES,
    PlanRefused,
    RunContext,
    RunSettings,
    StaleMode,
    refusal,
    shown_path,
)
from dvrkit.conform_series import SeriesFramer
from dvrkit.conform_size import TimelineSizer
from dvrkit.conform_text import CuePlacer
from dvrkit.conform_uncut import UncutAudit
from dvrkit.conform_values import ManifestRef, PreparedRef, ProjectInfo
from dvrkit.manifest import CheckReport, ManifestChecker
from dvrkit.manifest_checks import HASH_PREFIX, Finding, media_path
from dvrkit.pacing import UncutLimit
from dvrkit.probe_rules import ProbeRules
from dvrkit.report import capped, quoted
from dvrkit.stamps import utc_stamp_at
from dvrkit.timecode import whole_rate

__all__ = [
    "ConformPlanner",
    "Hasher",
    "PlanOptions",
    "PlanRefused",
    "Prober",
    "sha256_of_file",
]

LOG = logging.getLogger(__name__)

SHOWN_FAILURES = 3


@dataclass(frozen=True)
class PlanOptions:
    """What the person chose for one run."""

    prepared: Path | None = None
    stale: StaleMode = "gap"
    shot_markers: bool = False

    def __post_init__(self) -> None:
        if self.prepared is not None and not isinstance(self.prepared, Path):
            raise ValueError(f"prepared must be a Path or None, got {quoted(self.prepared)}")
        if self.stale not in STALE_MODES:
            raise ValueError(
                f"stale must be one of {', '.join(STALE_MODES)}, got {quoted(self.stale)}"
            )
        if not isinstance(self.shot_markers, bool):
            raise ValueError(f"shot_markers must be true or false, got {quoted(self.shot_markers)}")


class ConformPlanner:
    """Plans a conform; the prober, the hasher, the clock and the rules are handed in, and the
    limit on uncut picture is the shipped one unless another is given."""

    def __init__(
        self,
        prober: Prober,
        hasher: Hasher,
        clock: Callable[[], float],
        rules: ProbeRules,
        *,
        uncut: UncutLimit | None = None,
    ) -> None:
        if not callable(getattr(prober, "probe", None)):
            raise ValueError(f"prober must have a probe(path) method, got {quoted(prober)}")
        if not callable(hasher):
            raise ValueError(f"hasher must be a function of a path, got {quoted(hasher)}")
        if not callable(clock):
            raise ValueError(f"clock must be a function giving seconds, got {quoted(clock)}")
        if not isinstance(rules, ProbeRules):
            raise ValueError(f"rules must be ProbeRules, got {quoted(rules)}")
        if uncut is not None and not isinstance(uncut, UncutLimit):
            raise ValueError(f"uncut must be an UncutLimit, got {quoted(uncut)}")
        self._prober = prober
        self._hasher = hasher
        self._clock = clock
        self._rules = rules
        self._uncut = UncutLimit.load() if uncut is None else uncut
        self._checker: ManifestChecker | None = None

    def plan(self, manifest_path: Path, options: PlanOptions) -> ConformPlan:
        """The plan for a manifest; a blocked plan is returned, an unusable input is refused."""
        if not isinstance(manifest_path, Path):
            raise ValueError(f"manifest_path must be a Path, got {quoted(manifest_path)}")
        if not isinstance(options, PlanOptions):
            raise ValueError(f"options must be PlanOptions, got {quoted(options)}")
        manifest = load_json(manifest_path, "the manifest")
        checked = self._check(manifest)
        view = read_manifest(cast("dict[str, object]", manifest.document))
        report = None if options.prepared is None else read_report(options.prepared)
        ctx = RunContext(self._settings(view, options))
        self._carry_checks(ctx, checked)
        if report is not None:
            self._check_fresh(ctx, report, manifest)
        plan = self._build(ctx, view, manifest, report)
        self._log(plan)
        return plan

    def _check(self, manifest: LoadedJson) -> CheckReport:
        if self._checker is None:
            self._checker = ManifestChecker.bundled()
        checked = self._checker.check_document(manifest.document, manifest.path.parent)
        if checked.failed:
            fails = [finding for finding in checked.findings if finding.level == "fail"]
            listed = capped(
                [
                    f"{finding.code} at {finding.path or '(whole manifest)'}: {finding.message}"
                    for finding in fails
                ],
                SHOWN_FAILURES,
                "; ",
            )
            raise refusal(
                f"the manifest {shown_path(manifest.path)} fails its checks, so there is "
                f"nothing to plan ({len(fails)} problem(s)): {listed}"
            )
        return checked

    @staticmethod
    def _settings(view: ManifestView, options: PlanOptions) -> RunSettings:
        project = view.project
        info = ProjectInfo(
            name=project.name,
            timeline_fps=whole_rate(project.timeline_fps),
            width=project.width,
            height=project.height,
            audio_rate=project.audio_rate,
            fit=project.fit,
            take_sound=project.take_sound,
            graded=tuple(shot.shot_id for shot in view.shots if shot.graded),
        )
        return RunSettings(info, project.timeline_fps, options.stale, options.shot_markers)

    @staticmethod
    def _carry_checks(ctx: RunContext, checked: CheckReport) -> None:
        """The checker's warnings go into the plan; a fractional rate becomes a blocker."""
        whole = ctx.fps
        for finding in checked.findings:
            if finding.code != "fractional_fps":
                ctx.carry(finding)
                continue
            ctx.carry(
                Finding(
                    "fail",
                    finding.code,
                    finding.path,
                    f"{finding.message}; this plan counts {whole} fps and cannot be applied: "
                    "set timeline_fps to a whole number",
                )
            )

    @staticmethod
    def _check_fresh(ctx: RunContext, report: PreparedReport, manifest: LoadedJson) -> None:
        if report.manifest_sha256 is None or report.manifest_sha256 == manifest.sha256:
            return
        ctx.fail(
            "report_stale",
            "",
            f"the prepare report was made from a manifest with sha256 "
            f"{report.manifest_sha256[:HASH_PREFIX]} and the manifest now has "
            f"{manifest.sha256[:HASH_PREFIX]}: run dvr-prepare again",
        )

    def _build(
        self,
        ctx: RunContext,
        view: ManifestView,
        manifest: LoadedJson,
        report: PreparedReport | None,
    ) -> ConformPlan:
        document = cast("dict[str, object]", manifest.document)

        def locate(file: str) -> Path:
            return media_path(document, manifest.path.parent, file)

        inspector = FileInspector(self._prober, self._hasher, locate, report)
        TimelineSizer(ctx, inspector).settle(view.main_line)
        chooser = PictureChooser(ctx, inspector, self._rules)
        layout = PictureLayouter(ctx, chooser).lay_out(view.main_line)
        if not layout.segments:
            ctx.fail(
                "empty_plan",
                "",
                "no shot has a place on the timeline, so there is nothing to build",
            )
        layout = InsertPlacer(ctx, chooser).place(layout, view.inserts)
        stems = StemPlacer(ctx, inspector, layout, view.shots).place(view.stems)
        FillAudit(ctx, layout, view.main_line).check(view.stems, stems.placements)
        UncutAudit(ctx, self._uncut, layout, view.shots).check()
        cue_placer = CuePlacer(ctx, layout)
        captions = cue_placer.place(view.cues)
        inserts, insert_lanes = give_sound_lanes(layout, stems.tracks)
        top_insert = max((insert.track for insert in inserts), default=1)
        logos, titles = GraphicsPlacer(ctx, cue_placer, inspector, top_insert + 1).place(view.cues)
        plan = ConformPlan(
            created_at=utc_stamp_at(self._clock()),
            manifest=ManifestRef(str(manifest.path), manifest.sha256, view.manifest_id),
            prepared=None if report is None else PreparedRef(str(report.path), report.sha256),
            project=ctx.settings.project,
            media=(*layout.media.values(), *stems.media.values()),
            segments=layout.segments,
            inserts=inserts,
            logos=logos,
            titles=titles,
            skipped=layout.skipped,
            audio_tracks=(*stems.tracks, *insert_lanes),
            stems=stems.placements,
            captions=captions,
            markers=ctx.markers,
            findings=ctx.findings,
        )
        framer = SeriesFramer(ctx.settings, self._prober, self._hasher, locate, report)
        plan = framer.frame(plan, view.project.series)
        # Each track's channels are known only once every sound has its track, the series' too.
        refused = channel_findings(plan)
        return replace(plan, findings=(*plan.findings, *refused)) if refused else plan

    @staticmethod
    def _log(plan: ConformPlan) -> None:
        totals = plan.totals
        LOG.info(
            "planned %d frame(s): %d shot(s) placed, %d gap(s), %d skipped, %d insert(s), "
            "%d stem(s), %d caption(s), %d marker(s)",
            totals.frames,
            totals.placed,
            totals.gaps,
            totals.skipped,
            totals.inserts,
            len(plan.stems),
            len(plan.captions),
            len(plan.markers),
        )
        if plan.blocked:
            LOG.warning("the plan is blocked by %d problem(s)", len(plan.blockers))
