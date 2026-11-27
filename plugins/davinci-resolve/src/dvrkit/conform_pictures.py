"""Decides, for one shot, whether a picture can be placed and how much of its file is used."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from dvrkit.conform_files import (
    AAC_FAIL,
    Candidate,
    FileInspector,
    Source,
    Unusable,
    status_reason,
)
from dvrkit.conform_manifest import Shot
from dvrkit.conform_run import RunContext
from dvrkit.probe_rules import Expectation, ProbeRules, QcFinding

LOG = logging.getLogger(__name__)

RATE_FAIL = (
    "the conform does not retime in v1, mixed frame rate handling is not measured, ledger "
    "assemble-ai-media-mixed-frame-rate-none: set project.timeline_fps to the clip rate or "
    "convert the clip"
)
# Gate warnings that stop the plan when the file is placed: the picture would be silent or retimed.
RAISED = ("aac_audio", "frame_rate_not_timeline")
TITLE_NO_FILE = "a title shot has no file; dvr-prepare draws its card from the shot's title cue"


@dataclass(frozen=True)
class PlacedPicture:
    """A shot whose file is usable: the range of its frames that goes on the timeline."""

    candidate: Candidate
    source_in: int
    source_out: int

    @property
    def frames(self) -> int:
        return self.source_out - self.source_in


def _may_stand_in(shot: Shot) -> bool:
    """A title shot shows its card; a shot without a picture its fallback, unless it must be in
    the film, which stops the plan instead."""
    if shot.origin == "title":
        return True
    return shot.fallback in ("hold", "title") and shot.criticality != "must"


class PictureChooser:
    """Runs the file, the gate and the length rules for the shots of one planning run."""

    def __init__(self, ctx: RunContext, inspector: FileInspector, rules: ProbeRules) -> None:
        self._ctx = ctx
        self._inspector = inspector
        self._rules = rules

    def choose(self, shot: Shot) -> PlacedPicture | Unusable:
        """The shot's own file, else the clip dvr-prepare made in its place when it may have one."""
        own = self._own(shot)
        if isinstance(own, PlacedPicture) or not _may_stand_in(shot):
            return own
        return self._stand_in(shot, own)

    def _stand_in(self, shot: Shot, own: Unusable) -> PlacedPicture | Unusable:
        made = self._inspector.stand_in(shot.shot_id)
        if made is None:
            return own
        if isinstance(made, Unusable):
            return self._unused(shot, own, made.detail)
        # The clip is made to the planned length and carries none of the shot's sound.
        wanted = replace(self._expectation(shot), planned_s=shot.planned_s, audio_content="none")
        findings = self._rules.findings_for(made.facts, wanted)
        failure = next((finding for finding in findings if finding.level == "fail"), None)
        video = made.facts.video
        if failure is not None or video is None or not video.frames:
            return self._unused(
                shot, own, "it has no frames" if failure is None else failure.message
            )
        self._report(
            shot, [finding for finding in findings if finding.level == "warn"], placed=True
        )
        LOG.info("shot %s: the clip dvr-prepare made stands in for it", shot.shot_id)
        return PlacedPicture(made, 0, video.frames)

    def _unused(self, shot: Shot, own: Unusable, why: str) -> Unusable:
        self._ctx.warn(
            "stand_in_unusable",
            shot.pointer,
            f"the clip dvr-prepare made in place of shot {shot.shot_id} is not used: {why}",
        )
        return own

    def _own(self, shot: Shot) -> PlacedPicture | Unusable:
        # A refused take whose clean window bind named is still the picture of its shot.
        reason = (
            None
            if shot.clean_window is not None
            else status_reason(shot.status, self._ctx.settings.stale)
        )
        if reason is not None:
            return Unusable(reason, f"its status is {shot.status}")
        if shot.origin == "title" and shot.file is None:
            return Unusable("no_file", TITLE_NO_FILE)
        found = self._inspector.inspect(Source("shot", shot.shot_id, shot.file, shot.sha256))
        if isinstance(found, Unusable):
            return found
        findings = self._rules.findings_for(found.facts, self._expectation(shot))
        warnings = [finding for finding in findings if finding.level == "warn"]
        failure = next((finding for finding in findings if finding.level == "fail"), None)
        outcome = self._outcome(shot, found, failure)
        placed = isinstance(outcome, PlacedPicture)
        self._report(shot, warnings, placed=placed)
        if placed and shot.status == "stale":
            self._ctx.warn(
                "stale_used", shot.pointer, f"shot {shot.shot_id} is stale and used as asked"
            )
        if placed and shot.clean_window is not None:
            self._warn_clean_fill(shot, shot.clean_window)
        return outcome

    def _warn_clean_fill(self, shot: Shot, window: tuple[float, float]) -> None:
        self._ctx.warn("clean_window_fill", shot.pointer, shot.clean_fill_text(window))
        LOG.info("shot %s: filled from the clean window of a refused take", shot.shot_id)

    def _expectation(self, shot: Shot) -> Expectation:
        project = self._ctx.settings.project
        return Expectation(
            # A window shows part of a longer take, so the length of the file says nothing of it.
            planned_s=None if shot.window is not None else shot.planned_s,
            fps=self._ctx.settings.declared_fps,
            size=(project.width, project.height),
            audio_rate=project.audio_rate,
            audio_content=shot.audio_content,
            origin=shot.origin,
        )

    def _outcome(
        self, shot: Shot, found: Candidate, failure: QcFinding | None
    ) -> PlacedPicture | Unusable:
        if failure is not None:
            return Unusable(failure.code, failure.message)
        if found.facts.kind == "image":
            return Unusable(
                "image_not_supported",
                "the file is a picture, which the conform places only as the clip dvr-prepare "
                "loops from it",
            )
        video = found.facts.video
        # The gate fails both cases first; a lenient rule set must not make a clip of zero frames.
        if video is None:
            return Unusable("no_video", "the file has no picture")
        if video.frames is None:
            return Unusable("no_frames", "the file does not say how many frames it has")
        frames = video.frames
        start, end = self._range(shot, frames)
        if not 0 <= start < end <= frames:
            return Unusable(
                "source_range_invalid",
                f"it reads frames {start} to {end} of a file that has {frames} frames",
            )
        return PlacedPicture(found, start, end)

    def _range(self, shot: Shot, frames: int) -> tuple[int, int]:
        """The frames of the file to place; footage and a window say which, others take the plan."""
        ctx = self._ctx
        if shot.origin != "footage":
            return self._generated_range(shot, frames)
        planned = max(1, ctx.frames(shot.planned_s, f"planned_s of shot {shot.shot_id!r}"))
        if shot.source_frames is not None:
            return shot.source_frames
        if shot.source_seconds is not None:
            first, last = shot.source_seconds
            return (
                ctx.frames(first, f"in_s of shot {shot.shot_id!r}"),
                ctx.frames(last, f"out_s of shot {shot.shot_id!r}"),
            )
        end = min(frames, planned)
        ctx.warn(
            "footage_range_assumed",
            shot.pointer,
            f"shot {shot.shot_id} states no source range, so frames 0 to {end} of its file "
            "are used",
        )
        return 0, end

    def _generated_range(self, shot: Shot, frames: int) -> tuple[int, int]:
        """A generated shot shows its window of the take, else the take's start for the plan."""
        ctx = self._ctx
        window = shot.window
        if window is None:
            planned = max(1, ctx.frames(shot.planned_s, f"planned_s of shot {shot.shot_id!r}"))
            return self._followed(shot, 0, min(frames, planned), "is not footage")
        first = ctx.frames(window[0], f"in_s of shot {shot.shot_id!r}")
        last = ctx.frames(window[1], f"out_s of shot {shot.shot_id!r}")
        return self._followed(
            shot, first, last, f"states a window of {window[0]:g} to {window[1]:g} s"
        )

    def _followed(self, shot: Shot, start: int, end: int, why: str) -> tuple[int, int]:
        """The frames a generated shot places; a differing range written on it is not followed."""
        stated = shot.source_frames
        if stated is not None and stated != (start, end):
            self._ctx.warn(
                "source_range_ignored",
                shot.pointer,
                f"shot {shot.shot_id} {why}, so its source range {stated[0]} to "
                f"{stated[1]} is ignored and frames {start} to {end} are placed",
            )
        return start, end

    def _report(self, shot: Shot, warnings: list[QcFinding], *, placed: bool) -> None:
        """Carries the gate's warnings; two of them stop the plan if the file is placed."""
        for warning in warnings:
            if placed and warning.code in RAISED:
                self._ctx.fail(warning.code, shot.pointer, self._raised(warning))
            else:
                self._ctx.warn(warning.code, shot.pointer, warning.message)

    @staticmethod
    def _raised(warning: QcFinding) -> str:
        if warning.code == "aac_audio":
            return AAC_FAIL
        # The first clause of the gate's text states the two rates; the rest is replaced.
        return f"{warning.message.partition(';')[0]}; {RATE_FAIL}"
