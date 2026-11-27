"""Frames the plan of an episode with its series: the intro before the main line, the outro after
it, and the LUT the build puts on the pictures. The main line is planned first, as for any piece,
and then moves as a whole by the intro's length, so every place in it keeps its distance to the
others and to the beds dvr-prepare baked for it."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from dvrkit.conform_files import FileInspector, Hasher, Prober
from dvrkit.conform_inputs import PreparedReport
from dvrkit.conform_layout import PictureLayouter
from dvrkit.conform_manifest import Series, SeriesClip, SeriesLook, Shot
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_pictures import PictureChooser
from dvrkit.conform_run import RunContext, RunSettings, merge_markers, shown_path
from dvrkit.conform_values import (
    SERIES_INTRO,
    SERIES_OUTRO,
    SERIES_SCENE,
    Marker,
    MediaFile,
    PlannedLook,
    Segment,
)
from dvrkit.manifest_checks import HASH_PREFIX, Finding
from dvrkit.probe_rules import ProbeRules

LOG = logging.getLogger(__name__)

Part = Literal["intro", "outro"]
LOOK_POINTER = "/project/series/look"


@dataclass(frozen=True, kw_only=True)
class SeriesShot(Shot):
    """The intro or the outro as a shot of the main line, so its file is checked as a shot's is;
    its findings point at the series block, not at a shot of the manifest."""

    part: Part

    @property
    def pointer(self) -> str:
        return f"/project/series/{self.part}"


def series_shot(part: Part, clip: SeriesClip) -> SeriesShot:
    """A finished clip of the series: placed whole from its first frame with its own sound, and
    the plan stops when it cannot be."""
    return SeriesShot(
        index=-1,
        shot_id=SERIES_INTRO if part == "intro" else SERIES_OUTRO,
        scene_id=SERIES_SCENE,
        order=0,
        origin="footage",
        status="ok",
        planned_s=clip.length_s,
        file=clip.file,
        sha256=clip.sha256,
        source_frames=None,
        source_seconds=(0.0, clip.length_s),
        transition_in="cut",
        audio_content="none",
        audio_stated=False,
        criticality="must",
        fallback="black",
        part=part,
    )


def shifted(plan: ConformPlan, frames: int) -> ConformPlan:
    """The plan with everything on its timeline `frames` later."""
    if frames == 0:
        return plan
    return replace(
        plan,
        segments=tuple(replace(s, start_frame=s.start_frame + frames) for s in plan.segments),
        inserts=tuple(replace(i, start_frame=i.start_frame + frames) for i in plan.inserts),
        logos=tuple(replace(g, start_frame=g.start_frame + frames) for g in plan.logos),
        titles=tuple(replace(g, start_frame=g.start_frame + frames) for g in plan.titles),
        stems=tuple(replace(s, start_frame=s.start_frame + frames) for s in plan.stems),
        captions=tuple(
            replace(c, start_frame=c.start_frame + frames, end_frame=c.end_frame + frames)
            for c in plan.captions
        ),
        markers=tuple(replace(m, frame=m.frame + frames) for m in plan.markers),
    )


@dataclass(frozen=True)
class _Laid:
    """A series clip on V1 at its place, with what laying it found and marked."""

    segment: Segment
    media: tuple[MediaFile, ...]
    findings: tuple[Finding, ...]
    markers: tuple[Marker, ...]


class SeriesFramer:
    """Puts the series around a planned main line; with a prepare report its clips are the files
    dvr-prepare made of them, as for any shot, and without one the files the manifest names."""

    def __init__(
        self,
        settings: RunSettings,
        prober: Prober,
        hasher: Hasher,
        locate: Callable[[str], Path],
        report: PreparedReport | None,
    ) -> None:
        self._settings = settings
        self._hasher = hasher
        self._locate = locate
        self._inspector = FileInspector(prober, hasher, locate, report)
        self._rules = ProbeRules()
        self._findings: list[Finding] = []

    def frame(self, plan: ConformPlan, series: Series | None) -> ConformPlan:
        """The plan of the episode, the intro first and the outro last; a piece that is no episode
        keeps its plan as it is."""
        if series is None:
            return plan
        self._findings = []
        taken = {
            *(segment.shot_id for segment in plan.segments),
            *(insert.shot_id for insert in plan.inserts),
            *(entry.shot_id for entry in plan.skipped),
        }
        look = self._look(series.look)
        intro = self._clip("intro", series.intro, 0, taken)
        lead = 0 if intro is None else intro.segment.frames
        moved = shifted(plan, lead)
        outro = self._clip("outro", series.outro, lead + plan.length, taken)
        laid = [clip for clip in (intro, outro) if clip is not None]
        LOG.info(
            "series %s, episode %d: intro %s, outro %s, look %s",
            series.series_id,
            series.episode,
            f"{lead} frame(s)",
            "none" if outro is None else f"{outro.segment.frames} frame(s)",
            "none" if look is None else look.path,
        )
        return replace(
            moved,
            project=replace(
                plan.project,
                look=look,
                intro=None if intro is None else intro.segment.shot_id,
                outro=None if outro is None else outro.segment.shot_id,
            ),
            media=(*moved.media, *(file for clip in laid for file in clip.media)),
            segments=(
                *(() if intro is None else (intro.segment,)),
                *moved.segments,
                *(() if outro is None else (outro.segment,)),
            ),
            markers=merge_markers((*moved.markers, *(m for clip in laid for m in clip.markers))),
            findings=(
                *moved.findings,
                *self._findings,
                *(finding for clip in laid for finding in clip.findings),
            ),
        )

    def _clip(self, part: Part, clip: SeriesClip | None, at: int, taken: set[str]) -> _Laid | None:
        if clip is None:
            return None
        shot = series_shot(part, clip)
        if shot.shot_id in taken:
            self._fail(
                "series_shot_taken",
                shot.pointer,
                f"a shot of the manifest is named {shot.shot_id}, the id the series {part} takes "
                "in the plan: rename that shot",
            )
            return None
        ctx = RunContext(self._settings)
        layout = PictureLayouter(ctx, PictureChooser(ctx, self._inspector, self._rules)).lay_out(
            [shot]
        )
        # A shot that must be in the film is never skipped: it gets its picture or a gap.
        (segment,) = layout.segments
        return _Laid(
            replace(segment, start_frame=at),
            tuple(layout.media.values()),
            ctx.findings,
            tuple(replace(marker, frame=marker.frame + at) for marker in ctx.markers),
        )

    def _look(self, look: SeriesLook | None) -> PlannedLook | None:
        """The LUT as planned, its bytes the ones the manifest recorded; a changed or missing LUT
        stops the plan, since the episode would come out of the series' look."""
        if look is None:
            return None
        if look.kind != "lut":
            self._findings.append(
                Finding(
                    "warn",
                    "look_not_applied",
                    LOOK_POINTER,
                    f"the series look {look.file} is a grade still ({look.kind}), and the "
                    "conform applies a LUT only: the pictures are left as they are",
                )
            )
            return None
        path = Path(os.path.abspath(self._locate(look.file)))
        try:
            found = self._hasher(path) if path.is_file() else None
        except OSError as error:
            self._fail(
                "look_unreadable",
                LOOK_POINTER,
                f"the series LUT {shown_path(path)} cannot be read ({error.strerror or error})",
            )
            return None
        if found is None:
            self._fail(
                "look_missing",
                LOOK_POINTER,
                f"the series LUT {shown_path(path)} is missing or not a regular file",
            )
            return None
        if found != look.sha256:
            self._fail(
                "look_changed",
                LOOK_POINTER,
                f"the series LUT {shown_path(path)} hashes to {found[:HASH_PREFIX]}…, the "
                f"manifest records {look.sha256[:HASH_PREFIX]}…",
            )
            return None
        return PlannedLook(str(path), found)

    def _fail(self, code: str, path: str, message: str) -> None:
        LOG.info("blocker %s at %s: %s", code, path, message)
        self._findings.append(Finding("fail", code, path, message))
