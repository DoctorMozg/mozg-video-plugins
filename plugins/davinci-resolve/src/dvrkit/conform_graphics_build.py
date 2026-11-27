"""Places the logos and the title templates of a conform plan; every answer of Resolve is read back.

A logo is a still on its own track: its length comes from marks on the pool item, its place from
Pan, Tilt and zoom, its fades from two dissolves. A title is a carrier timeline holding a Text+
whose composition is replaced by the template, with the text slots filled; the carrier is then
nested on the cut.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from dvrkit import fusion
from dvrkit.conform_run import shown_path
from dvrkit.conform_values import LogoPlacement, TitlePlacement
from dvrkit.errors import ResolveError, require
from dvrkit.graphics import Template, logo_transform, read_template, slot_values, wrap_comp
from dvrkit.report import quoted
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage
from dvrkit.timecode import to_timecode
from dvrkit.track_items import clips_on, whole

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AppendClipInfo,
        ImportClipInfo,
        MediaPoolItem,
        Timeline,
        TimelineItem,
        TimelineItemProperties,
        TransitionOptions,
    )

    from dvrkit.conform_model import ConformPlan

LOG = logging.getLogger(__name__)

PICTURE_ONLY = 1
# A PNG imports as a Still (sandbox 2026-11-06).
PICTURE_TYPES = ("Still", "Video", "Video + Audio")
TITLE_KIND = "Text+"
# Pan, Tilt and zoom read back as the float Resolve keeps; a hundredth of a pixel is far below
# what a frame shows.
PROPERTY_TOLERANCE = 0.001
# Measured in the sandbox: a fade is a Cross Dissolve at each end of the still.
FADE_IN: TransitionOptions = {
    "type": "Cross Dissolve",
    "category": "simple",
    "position": "start",
    "alignment": "right",
}
FADE_OUT: TransitionOptions = {
    "type": "Cross Dissolve",
    "category": "simple",
    "position": "end",
    "alignment": "left",
}


class _Settings(Protocol):
    def SetSetting(self, key: str, value: str) -> bool: ...


class GraphicsBuildError(ResolveError):
    """A logo or a title could not be placed or did not read back as planned."""


class GraphicsBuilder:
    """Prepares the logos and titles of a plan before the cut exists, then lays them on it."""

    def __init__(self, session: ResolveSession, stage: RunStage, plan: ConformPlan) -> None:
        self._session = session
        self._stage = stage
        self._plan = plan
        self._logos: dict[str, MediaPoolItem] = {}
        self._carriers: dict[str, MediaPoolItem] = {}

    def prepare(self) -> None:
        """Imports the logo pictures and makes one carrier timeline per title. The carriers are
        made first, because making one opens it and the cut is opened last."""
        for logo in self._plan.logos:
            if logo.file not in self._logos:
                self._logos[logo.file] = self._import_logo(logo)
        for number, title in enumerate(self._plan.titles, start=1):
            self._carriers[title.cue_id] = self._make_carrier(number, title)
        LOG.info("prepared %d logo file(s), %d carrier(s)", len(self._logos), len(self._carriers))

    def place(self, timeline: Timeline, origin: int) -> tuple[int, int]:
        """Lays every logo and title on the cut; returns how many of each were placed."""
        for logo in self._plan.logos:
            self._place_logo(timeline, origin, logo)
        for title in self._plan.titles:
            self._place_title(timeline, origin, title)
        return len(self._plan.logos), len(self._plan.titles)

    def _import_logo(self, logo: LogoPlacement) -> MediaPoolItem:
        answer = self._session.pool.ImportMedia(cast("list[ImportClipInfo]", [logo.file]))
        what = f"the logo {shown_path(Path(logo.file))}"
        if not answer or len(answer) != 1 or answer[0] is None:
            raise GraphicsBuildError(f"Resolve did not import {what}")
        kind = answer[0].GetClipProperty("Type")
        if kind not in PICTURE_TYPES:
            raise GraphicsBuildError(
                f"{what} is a picture, but Resolve made a {quoted(kind)} clip of it"
            )
        return answer[0]

    def _make_carrier(self, number: int, title: TitlePlacement) -> MediaPoolItem:
        template = self._template(title)
        name = self._stage.names.timeline(f"title {number}")
        carrier = self._session.pool.CreateEmptyTimeline(name)
        require(carrier, f"create the carrier timeline {name!r}")
        for key, value in self._plan.settings:
            require(cast(_Settings, carrier).SetSetting(key, value), f"set {key} on {name!r}")
        self._session.activate(carrier)
        item = self._insert_text(carrier, title.frames)
        self._load_template(item, template, title)
        pool_item = carrier.GetMediaPoolItem()
        require(pool_item, f"read the media pool item of the carrier {name!r}")
        assert pool_item is not None
        return pool_item

    def _template(self, title: TitlePlacement) -> Template:
        return read_template(Path(title.file).read_text(encoding="utf-8"))

    def _insert_text(self, carrier: Timeline, frames: int) -> TimelineItem:
        """A Text+ as long as the title, put at the start of the carrier."""
        require(carrier.SetMarkInOut(0, frames - 1), "mark the length of the title")
        start = whole(carrier.GetStartFrame())
        if start is None:
            raise GraphicsBuildError("Resolve reported no start frame for the carrier timeline")
        fps = self._plan.project.timeline_fps
        require(carrier.SetCurrentTimecode(to_timecode(start, fps)), "move the playhead")
        item = carrier.InsertFusionTitleIntoTimeline(TITLE_KIND)
        carrier.ClearMarkInOut()
        require(item, f"insert a {TITLE_KIND} into the carrier")
        length = whole(item.GetDuration())
        if length != frames:
            raise GraphicsBuildError(
                f"the carrier title lasts {length} frames, the plan says {frames}"
            )
        return item

    def _load_template(self, item: TimelineItem, template: Template, title: TitlePlacement) -> None:
        """Imports the template as a composition of the item and fills its text slots."""
        rate = self._plan.project.timeline_fps
        comp_text = wrap_comp(template, title.frames, rate)
        # The import reads a file, and the folder is gone once the call has returned.
        with tempfile.TemporaryDirectory(prefix="dvr-title-") as folder:
            path = Path(folder) / f"{template.macro}.comp"
            path.write_text(comp_text, encoding="utf-8")
            comp = item.ImportFusionComp(str(path))
        require(comp, f"import the template {template.macro} for title {title.cue_id}")
        macro = fusion.find_tool(cast("fusion.FusionComp", comp), template.macro)
        values = slot_values(template, title.text, title.fields)
        fusion.put_all(macro, values)

    def _place_logo(self, timeline: Timeline, origin: int, logo: LogoPlacement) -> None:
        what = f"logo {logo.cue_id}"
        pool_item = self._logos[logo.file]
        # A still ignores startFrame and endFrame, so its length is set on the pool item.
        require(pool_item.SetMarkInOut(0, logo.frames - 1, "video"), f"mark the length of {what}")
        try:
            info: AppendClipInfo = {
                "mediaPoolItem": pool_item,
                "mediaType": PICTURE_ONLY,
                "trackIndex": logo.track,
                "recordFrame": origin + logo.start_frame,
            }
            placed = self._session.pool.AppendToTimeline([info])
        finally:
            pool_item.ClearMarkInOut("all")
        item = self._placed(placed, what)
        self._check_span(item, logo.frames, what)
        self._set_look(item, logo)
        self._fade(item, logo, what)

    def _set_look(self, item: TimelineItem, logo: LogoPlacement) -> None:
        size = dict(self._plan.settings)
        frame = (int(size["timelineResolutionWidth"]), int(size["timelineResolutionHeight"]))
        fit = self._plan.project.fit or "fit"
        move = logo_transform(logo.position, logo.size, (logo.width, logo.height), frame, fit)
        wanted = {"Pan": move.pan, "Tilt": move.tilt, "ZoomX": move.zoom, "ZoomY": move.zoom}
        properties = cast("TimelineItemProperties", wanted)
        require(item.SetProperties(properties), f"place logo {logo.cue_id}")
        read = item.GetProperties()
        for key, value in wanted.items():
            found = read.get(key)
            if not isinstance(found, int | float) or abs(found - value) > PROPERTY_TOLERANCE:
                raise GraphicsBuildError(
                    f"logo {logo.cue_id} reads {key}={found!r} back, not {value:.4f}"
                )

    @staticmethod
    def _fade(item: TimelineItem, logo: LogoPlacement, what: str) -> None:
        for frames, options, end in (
            (logo.fade_in, FADE_IN, "in"),
            (logo.fade_out, FADE_OUT, "out"),
        ):
            if frames and item.AddTransition({**options, "duration": frames}) is None:
                raise GraphicsBuildError(
                    f"Resolve refused the fade {end} of {what} ({frames} frames)"
                )

    def _place_title(self, timeline: Timeline, origin: int, title: TitlePlacement) -> None:
        what = f"title {title.cue_id}"
        info: AppendClipInfo = {
            "mediaPoolItem": self._carriers[title.cue_id],
            "mediaType": PICTURE_ONLY,
            "trackIndex": title.track,
            "recordFrame": origin + title.start_frame,
        }
        item = self._placed(self._session.pool.AppendToTimeline([info]), what)
        self._check_span(item, title.frames, what)
        found = [
            c for c in clips_on(timeline, "video", title.track) if c.GetStart() == item.GetStart()
        ]
        if len(found) != 1:
            raise GraphicsBuildError(f"{what} is not the one item at its place on V{title.track}")

    @staticmethod
    def _placed(answer: list[TimelineItem] | None, what: str) -> TimelineItem:
        if not isinstance(answer, list) or len(answer) != 1 or answer[0] is None:
            raise GraphicsBuildError(
                f"Resolve placed {len(answer or [])} item(s) for {what}, not one"
            )
        return answer[0]

    @staticmethod
    def _check_span(item: TimelineItem, frames: int, what: str) -> None:
        length = whole(item.GetDuration())
        if length != frames:
            raise GraphicsBuildError(
                f"{what} lasts {length} frames on the cut, the plan says {frames}"
            )
