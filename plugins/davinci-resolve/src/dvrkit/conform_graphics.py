"""Plans the logo cues and the title-template cues of a manifest as graphics over the pictures."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from dvrkit.conform_files import FileInspector, Unusable
from dvrkit.conform_manifest import Cue
from dvrkit.conform_run import RunContext
from dvrkit.conform_text import CuePlacer
from dvrkit.conform_values import LogoPlacement, TitlePlacement
from dvrkit.graphics import GraphicsError, read_template, slot_values

LOG = logging.getLogger(__name__)

# Resolve centres a dissolve on a cut, so a fade shorter than two frames is made two.
MIN_FADE_FRAMES = 2


class GraphicsPlacer:
    """Gives each logo and template cue a place and a video track above the inserts."""

    def __init__(
        self, ctx: RunContext, cues: CuePlacer, inspector: FileInspector, first_track: int
    ) -> None:
        self._ctx = ctx
        self._cues = cues
        self._inspector = inspector
        self._first_track = first_track
        self._free: dict[int, int] = {}

    def place(
        self, cues: Sequence[Cue]
    ) -> tuple[tuple[LogoPlacement, ...], tuple[TitlePlacement, ...]]:
        """The logos and the titles, each by start; a cue that cannot be shown is left out with a
        warning, and a template that is unsafe or lacks a field blocks the plan."""
        logos: list[LogoPlacement] = []
        titles: list[TitlePlacement] = []
        for cue in cues:
            if cue.logo is None and cue.template is None:
                continue
            span = self._cues.span(cue)
            if span is None:
                continue
            start, end = span
            track = self._track(start, end)
            placed = (
                self._logo(cue, start, end, track)
                if cue.logo
                else self._title(cue, start, end, track)
            )
            if placed is None:
                continue
            self._free[track] = end
            (logos if isinstance(placed, LogoPlacement) else titles).append(placed)  # type: ignore[arg-type]
        self._warn_fit(logos)
        LOG.info("planned %d logo(s) and %d title(s)", len(logos), len(titles))
        order = lambda item: (item.start_frame, item.cue_id)  # noqa: E731
        return tuple(sorted(logos, key=order)), tuple(sorted(titles, key=order))

    def _warn_fit(self, logos: Sequence[LogoPlacement]) -> None:
        """The placement was measured under the fits fit and fill, not under crop."""
        if logos and self._ctx.settings.project.fit == "crop":
            self._ctx.warn(
                "logo_fit_unmeasured",
                "/project/fit",
                "the project crops pictures of another size to the frame, and where a logo "
                "lands under that is UNTESTED",
            )

    def _track(self, start: int, end: int) -> int:
        track = self._first_track
        while self._free.get(track, 0) > start:
            track += 1
        return track

    def _left_out(self, cue: Cue, why: str) -> None:
        self._ctx.warn("graphic_dropped", cue.pointer, f"cue {cue.cue_id} is left out: {why}")

    def _logo(self, cue: Cue, start: int, end: int, track: int) -> LogoPlacement | None:
        logo = cue.logo
        assert logo is not None
        found = self._inspector.picture(logo.file, logo.sha256)
        if isinstance(found, Unusable):
            self._left_out(cue, f"its logo file cannot be used ({found.detail})")
            return None
        video = found.facts.video
        if video is None or not video.width or not video.height:
            self._left_out(cue, f"{found.path.name} has no picture to show")
            return None
        frames = end - start
        fade_in, fade_out = self._fades(cue, frames, logo.fade_in_s, logo.fade_out_s)
        return LogoPlacement(
            cue_id=cue.cue_id,
            file=str(found.path),
            sha256=found.sha256,
            width=video.width,
            height=video.height,
            track=track,
            start_frame=start,
            frames=frames,
            position=logo.position,
            size=logo.size,
            fade_in=fade_in,
            fade_out=fade_out,
        )

    def _fades(
        self, cue: Cue, frames: int, seconds_in: float, seconds_out: float
    ) -> tuple[int, int]:
        wanted = [self._fade_frames(seconds) for seconds in (seconds_in, seconds_out)]
        if sum(wanted) > frames:
            self._ctx.warn(
                "fade_trimmed",
                cue.pointer,
                f"logo {cue.cue_id} fades over {sum(wanted)} frames but shows for {frames}: "
                "the fades are shortened to fit",
            )
            half = frames // 2
            wanted = [min(fade, half) for fade in wanted]
            wanted = [fade if fade >= MIN_FADE_FRAMES else 0 for fade in wanted]
        return wanted[0], wanted[1]

    def _fade_frames(self, seconds: float) -> int:
        if seconds <= 0:
            return 0
        return max(MIN_FADE_FRAMES, self._ctx.frames(seconds, "a logo fade"))

    def _title(self, cue: Cue, start: int, end: int, track: int) -> TitlePlacement | None:
        block = cue.template
        assert block is not None
        found = self._inspector.verified(block.file, block.sha256)
        if isinstance(found, Unusable):
            self._left_out(cue, f"its template file cannot be used ({found.detail})")
            return None
        try:
            template = read_template(Path(found).read_text(encoding="utf-8"))
            slot_values(template, cue.text, block.fields)
        except (GraphicsError, UnicodeDecodeError, OSError) as error:
            self._ctx.fail("template_unusable", cue.pointer, f"cue {cue.cue_id}: {error}")
            return None
        return TitlePlacement(
            cue_id=cue.cue_id,
            file=str(found),
            sha256=block.sha256,
            text=cue.text,
            fields=dict(block.fields),
            track=track,
            start_frame=start,
            frames=end - start,
        )
