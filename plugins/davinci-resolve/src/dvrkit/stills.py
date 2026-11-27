"""Stills of a timeline at chosen frames, written into a folder and never over an existing file."""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.timecode import to_frames, to_timecode

if TYPE_CHECKING:
    from DaVinciResolveScript import Project, Timeline

logger = logging.getLogger(__name__)

# Measured: a still is refused on the Deliver page, where every render leaves Resolve.
STILL_PAGE = "edit"
# Resolve has to land on the new frame before it can export it.
SETTLE_S = 0.4
WRITE_POLLS = 40
WRITE_POLL_S = 0.1
LABEL_PATTERN = re.compile(r"[A-Za-z0-9 _.-]{1,80}")


def _has_data(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


class StillGrabber:
    """Exports single frames of a timeline as PNG files named after a label and the frame."""

    def __init__(
        self,
        session: ResolveSession,
        timeline: Timeline,
        folder: Path,
        fps: int,
        *,
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(folder, Path) or not folder.is_absolute():
            raise ValueError(f"the still folder must be an absolute path, got {folder!r}")
        if timeline is None:
            raise ValueError(f"a timeline is needed for stills, got {timeline!r}")
        if not callable(pause):
            raise ValueError(f"the pause must be a function taking seconds, got {pause!r}")
        # Refuses a rate that is not whole before Resolve is touched; reading the start timecode
        # below refuses a drop-frame one.
        to_timecode(0, fps)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ValueError(f"the still folder {folder} cannot be created: {error}") from error
        self._open(session, timeline)
        self._session = session
        self._timeline = timeline
        self._folder = folder
        self._fps = fps
        self._pause = pause
        self._start = to_frames(timeline.GetStartTimecode(), fps)
        self._length = timeline.GetEndFrame() - timeline.GetStartFrame()
        logger.info("taking stills of timeline %r into %s", timeline.GetName(), folder)

    @staticmethod
    def _open(session: ResolveSession, timeline: Timeline) -> None:
        try:
            session.activate(timeline)
            session.open_page(STILL_PAGE)
        except ResolveError as error:
            logger.error("stills of timeline %r cannot start: %s", timeline.GetName(), error)
            raise

    def grab(self, frame: int, label: str) -> Path:
        """Exports the frame to `<label>_<frame>.png` and checks the file exists and holds data."""
        try:
            return self._grab(frame, label)
        except ResolveError as error:
            logger.error("still of frame %d failed: %s", frame, error)
            raise

    def _grab(self, frame: int, label: str) -> Path:
        target = self._target(frame, label)
        project = self._session.project
        self._require_view(project)
        self._move_playhead(frame)
        require(
            project.ExportCurrentFrameAsStill(str(target)), f"export the still of frame {frame}"
        )
        self._wait_for(target)
        logger.info("still of frame %d written to %s", frame, target)
        return target

    def _target(self, frame: int, label: str) -> Path:
        if isinstance(frame, bool) or not isinstance(frame, int):
            raise ValueError(f"a frame is a whole number counted from the start, got {frame!r}")
        if not 0 <= frame < self._length:
            raise ValueError(
                f"frame {frame} is outside the {self._length} frames "
                f"of {self._timeline.GetName()!r}"
            )
        if not isinstance(label, str) or not LABEL_PATTERN.fullmatch(label):
            raise ValueError(
                "a still label is 1-80 letters, digits, spaces, dots, dashes or underscores, "
                f"got {label!r}"
            )
        target = self._folder / f"{label}_{frame:04d}.png"
        # lexists: a dangling symlink is not `exists()`, yet Resolve would write through it.
        if os.path.lexists(target):
            raise ResolveError(f"a still is already there, not overwriting it: {target}")
        return target

    def _move_playhead(self, frame: int) -> None:
        wanted = to_timecode(self._start + frame, self._fps)
        require(self._timeline.SetCurrentTimecode(wanted), f"move the playhead to frame {frame}")
        self._pause(SETTLE_S)
        # A True answer may mean nothing moved, and the export would then show the old frame.
        shown = self._timeline.GetCurrentTimecode()
        if shown != wanted:
            raise ResolveError(
                f"the playhead is at {shown}, not at {wanted} (frame {frame}): "
                "the still would show another frame"
            )

    def _require_view(self, project: Project) -> None:
        """A render leaves Resolve on Deliver, and an export takes whichever timeline is open."""
        page = self._session.resolve.GetCurrentPage()
        if page != STILL_PAGE:
            raise ResolveError(
                f"Resolve shows the {page!r} page, where a still is refused: "
                "make a new StillGrabber, which opens the edit page"
            )
        current = project.GetCurrentTimeline()
        name = self._timeline.GetName()
        if current is None or current.GetName() != name:
            shown = current.GetName() if current is not None else None
            raise ResolveError(
                f"Resolve shows timeline {shown!r}, not {name!r}: "
                "the still would be of another timeline"
            )

    def _wait_for(self, target: Path) -> None:
        for _ in range(WRITE_POLLS):
            if _has_data(target):
                return
            self._pause(WRITE_POLL_S)
        # Checked again: the file may land during the last pause.
        if not _has_data(target):
            raise ResolveError(f"Resolve answered the export but wrote no still to {target}")
