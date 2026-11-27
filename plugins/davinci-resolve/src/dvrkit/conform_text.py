"""Turns cues into captions, and the titles and on-screen texts into markers; a cue's place."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Cue
from dvrkit.conform_run import RunContext
from dvrkit.conform_values import Caption, Marker

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Shown:
    """A caption and the cue it came from, so a finding can point at the manifest."""

    cue: Cue
    caption: Caption


class CuePlacer:
    """Gives each cue a place on the timeline, or leaves it out with a reason."""

    def __init__(self, ctx: RunContext, layout: PictureLayout) -> None:
        self._ctx = ctx
        self._layout = layout

    def place(self, cues: Iterable[Cue]) -> tuple[Caption, ...]:
        """The captions by start; the cues that are not captions become markers on the way."""
        shown: list[_Shown] = []
        for cue in cues:
            # A logo and a title template are graphics, placed by the graphics planner.
            if cue.logo is not None or cue.template is not None:
                continue
            span = self.span(cue)
            if span is None:
                continue
            start, end = span
            if cue.kind != "caption":
                self._ctx.mark(Marker(start, "Yellow", f"TEXT {cue.cue_id}", cue.text, end - start))
            elif cue.text.strip():
                shown.append(_Shown(cue, Caption(cue.cue_id, start, end, cue.text)))
            else:
                self._left_out(cue, "its text is blank")
        return self._ordered(shown)

    def _left_out(self, cue: Cue, why: str) -> None:
        self._ctx.warn("cue_dropped", cue.pointer, f"cue {cue.cue_id} is left out: {why}")

    def span(self, cue: Cue) -> tuple[int, int] | None:
        """First and end frame of a cue, cut to the pictures; None when nothing of it is left."""
        ctx = self._ctx
        base = 0
        if cue.shot_id is not None:
            if self._layout.was_skipped(cue.shot_id):
                self._left_out(cue, f"its shot {cue.shot_id} was skipped")
                return None
            placed = self._layout.start_of(cue.shot_id)
            if placed is None:
                raise ValueError(
                    f"cue {cue.cue_id!r} names the shot {cue.shot_id!r}, which the layout lacks"
                )
            base = placed
        start = base + ctx.frames(cue.start_s, f"start_s of cue {cue.cue_id!r}")
        # A cue shorter than a frame still shows for one frame.
        end = max(start + 1, base + ctx.frames(cue.end_s, f"end_s of cue {cue.cue_id!r}"))
        length = self._layout.length
        if start >= length:
            self._left_out(
                cue,
                f"it starts at frame {start}, at or after the end of the pictures at {length}",
            )
            return None
        if end > length:
            ctx.warn(
                "cue_trimmed",
                cue.pointer,
                f"cue {cue.cue_id} runs past the last picture and is cut at frame {length}",
            )
            end = length
        LOG.debug("cue %s: frames %d to %d", cue.cue_id, start, end)
        return start, end

    def _ordered(self, shown: list[_Shown]) -> tuple[Caption, ...]:
        """Captions by start; one that starts inside an earlier caption gets a warn."""
        ordered = sorted(shown, key=lambda item: (item.caption.start_frame, item.cue.index))
        latest_end = 0
        for item in ordered:
            if item.caption.start_frame < latest_end:
                self._ctx.warn(
                    "cue_overlap",
                    item.cue.pointer,
                    f"caption {item.cue.cue_id} starts at frame {item.caption.start_frame}, "
                    f"before a caption ahead of it ends at frame {latest_end}",
                )
            latest_end = max(latest_end, item.caption.end_frame)
        return tuple(item.caption for item in ordered)
