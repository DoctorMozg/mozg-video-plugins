"""Makes the resolve section of the review page from a manifest, a conform plan and a render."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from dvrkit.cli_io import shown_path
from dvrkit.conform_inputs import load_json
from dvrkit.conform_manifest import ManifestView, read_manifest
from dvrkit.conform_model import ConformPlan, PlanFormatError
from dvrkit.errors import ResolveError
from dvrkit.report import quoted
from dvrkit.review_page_io import CONTRACT_VERSION, Gate, ReviewFolder
from dvrkit.review_page_links import FileLinks
from dvrkit.review_page_manifest import ManifestTimeline
from dvrkit.review_page_plan import PlanTimeline
from dvrkit.review_page_qc import read_render
from dvrkit.review_page_values import (
    NEED_LEVELS,
    Need,
    Render,
    RenderDraft,
    Timeline,
    TimelineDraft,
    present,
)
from dvrkit.stamps import utc_stamp_at

LOG = logging.getLogger(__name__)

SECTION = "resolve"


class SectionInputError(ResolveError):
    """A file given for the section cannot be used as it is; the message says which and why."""


@dataclass(frozen=True)
class SectionSources:
    """The files a section is made from; a render comes with the QC report of its delivery."""

    manifest: Path
    plan: Path | None = None
    render: Path | None = None
    qc: Path | None = None

    def __post_init__(self) -> None:
        for name in ("manifest", "plan", "render", "qc"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, Path):
                raise ValueError(f"{name} must be a Path or None, got {quoted(value)}")
        if not isinstance(self.manifest, Path):
            raise ValueError("a section needs the manifest of the film")
        if (self.render is None) != (self.qc is None):
            raise ValueError("a render and its QC report go together: give both or neither")


@dataclass(frozen=True)
class Section:
    """The section as values, and the document that is written from them."""

    timeline: Timeline
    render: Render | None
    needs: tuple[Need, ...]
    document: dict[str, object]

    @property
    def counts(self) -> dict[str, int]:
        clips = [clip for track in self.timeline.tracks for clip in track.clips]
        gaps = sum(1 for clip in clips if clip.state == "gap")
        return {
            "tracks": len(self.timeline.tracks),
            "clips": len(clips) - gaps,
            "gaps": gaps,
            "qc_rows": 0 if self.render is None else len(self.render.qc),
            "needs": len(self.needs),
        }


class SectionBuilder:
    """Reads the sources and makes the section; the clock and the writer's name are given, so that
    the same sources give the same document.
    """

    def __init__(
        self, folder: ReviewFolder, clock: Callable[[], float], writer: str | None = None
    ) -> None:
        if not isinstance(folder, ReviewFolder):
            raise ValueError(f"folder must be a ReviewFolder, got {quoted(folder)}")
        if not callable(clock):
            raise ValueError("clock must be a function that gives the time in seconds")
        self._folder = folder
        self._clock = clock
        self._writer = writer

    def build(self, sources: SectionSources, gate: Gate | None = None) -> Section:
        if not isinstance(sources, SectionSources):
            raise ValueError(f"sources must be SectionSources, got {quoted(sources)}")
        if gate is not None and not isinstance(gate, Gate):
            raise ValueError(f"gate must be a Gate or None, got {quoted(gate)}")
        links = FileLinks(self._folder)
        manifest = load_json(sources.manifest, "the manifest")
        view = _view_of(manifest.document, manifest.path)
        if sources.plan is None:
            document = cast("dict[str, object]", manifest.document)
            drawn = ManifestTimeline(document, view, manifest.path.parent, links).draft()
        else:
            drawn = self._plan_timeline(sources.plan, view, links)
        if sources.render is not None and sources.qc is not None:
            rendered = read_render(sources.render, sources.qc, links)
        else:
            rendered = RenderDraft(None)
        return self._section(drawn, rendered, gate)

    @staticmethod
    def _plan_timeline(path: Path, view: ManifestView, links: FileLinks) -> TimelineDraft:
        loaded = load_json(path, "the conform plan")
        try:
            plan = ConformPlan.from_json(loaded.text)
        except PlanFormatError as error:
            raise SectionInputError(
                f"the conform plan {shown_path(path)} is not one this version reads: {error}"
            ) from error
        if plan.manifest.manifest_id != view.manifest_id:
            raise SectionInputError(
                f"the conform plan {shown_path(path)} was made from the manifest "
                f"{quoted(plan.manifest.manifest_id)}, not {quoted(view.manifest_id)}"
            )
        return PlanTimeline(plan, links, [shot.shot_id for shot in view.shots]).draft()

    def _section(self, drawn: TimelineDraft, rendered: RenderDraft, gate: Gate | None) -> Section:
        # Most serious first; the sort is stable, so each source keeps its own order.
        needs = tuple(
            sorted((*drawn.needs, *rendered.needs), key=lambda need: NEED_LEVELS.index(need.level))
        )
        document = present(
            {
                "contract_version": CONTRACT_VERSION,
                "section": SECTION,
                "written_at": utc_stamp_at(self._clock()),
                "writer": self._writer,
                "gate": None if gate is None else gate.as_dict(),
                "needs": [need.as_dict() for need in needs],
                "timeline": drawn.timeline.as_dict(),
                "render": None if rendered.render is None else rendered.render.as_dict(),
            }
        )
        section = Section(drawn.timeline, rendered.render, needs, document)
        LOG.info("resolve section made: %s", section.counts)
        return section


def _view_of(document: object, path: Path) -> ManifestView:
    if not isinstance(document, dict):
        raise SectionInputError(f"the manifest {shown_path(path)} is not a JSON object")
    try:
        return read_manifest(document)
    except ValueError as error:
        raise SectionInputError(
            f"the manifest {shown_path(path)} cannot be read: {error}"
        ) from error
