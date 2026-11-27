"""The project block of a manifest: the timeline rate, the size of the frame and the disclosure."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit.export_context import ExportContext
from dramakit.export_frame import Frame
from dramakit.export_model import JsonObject, needed
from dramakit.export_text import tidy_number
from dramakit.package_terms import Origin
from dramakit.text import counted, title_of

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Run:
    """Some seconds of the picture that one kind of source makes at one frame rate."""

    origin: Origin
    fps: float
    seconds: float


@dataclass(frozen=True)
class _Rate:
    fps: int | float
    reason: str


def build_project(ctx: ExportContext) -> JsonObject | None:
    """The project block, or None where the frame or the timeline rate cannot be told."""
    frame = ctx.frame()
    rate = _timeline_rate(ctx)
    if frame is None or rate is None:
        return None
    generated = any(shot.origin is Origin.GENERATED for shot in ctx.package.shots)
    if generated and frame.derived:
        ctx.tally.note("brief.resolution", _derived_note(ctx, frame))
    return {
        "name": title_of(ctx.package.package_id),
        "timeline_fps": rate.fps,
        "fps_reason": rate.reason,
        "width": frame.width,
        "height": frame.height,
        "language": ctx.brief.language,
        "disclosure": {"ai_generated": generated},
    }


def _derived_note(ctx: ExportContext, frame: Frame) -> str:
    brief = ctx.brief
    named = brief.generator_profile.split("@")[0] if brief.generator_profile else "the generator"
    size = f"{frame.width}x{frame.height}"
    return (
        f"{brief.resolution} at {brief.aspect_ratio} is worked out as {size}, "
        f"because {named} records no measured size for it (UNTESTED)"
    )


def _timeline_rate(ctx: ExportContext) -> _Rate | None:
    """The rate most of the picture runs at, since the conform has to give the rest this rate."""
    runs = _runs(ctx)
    if not runs:
        shots = ctx.package.shots
        # A package with no shot at all is told once, by the manifest.
        if shots and not any(s.origin in (Origin.GENERATED, Origin.FOOTAGE) for s in shots):
            ctx.tally.problem("shots", "no generated or footage shot sets the rate of the timeline")
        return None
    seconds: dict[float, float] = {}
    for run in runs:
        seconds[run.fps] = seconds.get(run.fps, 0) + run.seconds
    # A tie goes to the rate that comes first in the order the shots play.
    fps = max(seconds, key=lambda each: seconds[each])
    origins = {run.origin for run in runs if run.fps == fps}
    rate = tidy_number(fps)
    LOG.info(
        "timeline rate %s fps from %g of %g seconds", rate, seconds[fps], sum(seconds.values())
    )
    return _Rate(rate, _reason(origins, rate, len(seconds) > 1))


def _reason(origins: set[Origin], fps: int | float, mixed: bool) -> str:
    if origins == {Origin.GENERATED}:
        who = "the generator renders"
    elif origins == {Origin.FOOTAGE}:
        who = "the camera shot"
    else:
        who = "the generator renders and the camera shot"
    return f"{who} at {fps} fps" + (" for most of the picture" if mixed else "")


def _runs(ctx: ExportContext) -> list[_Run]:
    """The shots that have a rate of their own, in the order they play."""
    generated_fps = _generator_fps(ctx)
    runs = []
    for listed in ctx.index.shots:
        shot = listed.shot
        if shot.origin is Origin.GENERATED and generated_fps is not None:
            runs.append(_Run(Origin.GENERATED, generated_fps, shot.planned_s))
        elif shot.origin is Origin.FOOTAGE:
            fps = _clip_fps(ctx, shot.clip_id)
            if fps is not None:
                runs.append(_Run(Origin.FOOTAGE, fps, shot.planned_s))
    return runs


def _generator_fps(ctx: ExportContext) -> float | None:
    count = sum(1 for shot in ctx.package.shots if shot.origin is Origin.GENERATED)
    if not count:
        return None
    profile = needed(
        ctx.tally,
        "brief.generator_profile",
        lambda: ctx.subject.generator,
        f"the rate of {counted(count, 'generated shot')} is not known",
    )
    return None if profile is None else profile.output_fps


def _clip_fps(ctx: ExportContext, clip_id: str | None) -> float | None:
    """The rate of a clip; a clip the package lacks is the shots' problem, not the project's."""
    clip = None if clip_id is None else ctx.package.clip(clip_id)
    if clip is None:
        return None
    if clip.fps is None:
        place = next(i for i, each in enumerate(ctx.package.footage) if each.id == clip.id)
        ctx.tally.problem(
            f"footage[{place}].fps", f"{clip.id} names no fps, and the timeline rate comes from it"
        )
    return clip.fps
