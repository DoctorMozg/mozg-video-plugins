"""The timeline size of a plan: the manifest's, unless the takes show its tier rounded otherwise."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable

from dvrkit.conform_files import FileInspector, Source, Unusable, status_reason
from dvrkit.conform_manifest import Shot
from dvrkit.conform_run import RunContext, StaleMode

LOG = logging.getLogger(__name__)

# Resolve read width 256 after 144 was set (2026-11-19, one run); other smaller sizes are untried.
MIN_SIDE = 256


def _same_tier(declared: tuple[int, int], made: tuple[int, int]) -> bool:
    """The same short side and the same orientation: only the long side is rounded otherwise."""
    return (
        declared != made
        and min(declared) == min(made)
        and (declared[0] < declared[1]) == (made[0] < made[1])
    )


class TimelineSizer:
    """Settles the size of the timeline before any picture is judged against it."""

    def __init__(self, ctx: RunContext, inspector: FileInspector) -> None:
        self._ctx = ctx
        self._inspector = inspector

    def settle(self, shots: Iterable[Shot]) -> None:
        """Takes the takes' size when the declared one is only rounded otherwise, then blocks a
        size Resolve cannot set."""
        self._take_size_from_takes(shots)
        self._refuse_unsettable()

    def _take_size_from_takes(self, shots: Iterable[Shot]) -> None:
        """Takes the most common size of the shots' files for the project when it is the declared
        size's tier with another long side; a larger or smaller timeline is a choice and stays."""
        project = self._ctx.settings.project
        declared = (project.width, project.height)
        counts = Counter(size for shot in shots if (size := self._size_of(shot)) is not None)
        ranked = counts.most_common(2)
        if not ranked or (len(ranked) == 2 and ranked[0][1] == ranked[1][1]):
            return
        made = ranked[0][0]
        if not _same_tier(declared, made):
            return
        LOG.info("timeline size %dx%d from the takes, manifest said %dx%d", *made, *declared)
        self._ctx.set_size(made)
        self._ctx.warn(
            "timeline_size_from_takes",
            "/project/height",
            f"the manifest says {declared[0]}x{declared[1]} and most takes are "
            f"{made[0]}x{made[1]}, so the timeline is {made[0]}x{made[1]}",
        )

    def _refuse_unsettable(self) -> None:
        """Blocks a size Resolve would round on apply, before any timeline is made."""
        project = self._ctx.settings.project
        if min(project.width, project.height) < MIN_SIDE:
            self._ctx.fail(
                "timeline_size_unsettable",
                "/project/width",
                f"the timeline is {project.width}x{project.height}, and Resolve does not take a "
                f"side below {MIN_SIDE} (it read width 256 after 144 was set): "
                "set a larger project size",
            )

    def _size_of(self, shot: Shot) -> tuple[int, int] | None:
        stale: StaleMode = self._ctx.settings.stale
        if status_reason(shot.status, stale) is not None:
            return None
        found = self._inspector.inspect(Source("shot", shot.shot_id, shot.file, shot.sha256))
        if isinstance(found, Unusable):
            return None
        video = found.facts.video
        if video is None or video.width is None or video.height is None:
            return None
        return video.width, video.height
