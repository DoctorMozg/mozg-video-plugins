"""The mix a timeline holds now, read at the places the plan names: each sound item's live gain,
fades and switch and its track's layout. Source ranges come from the plan, since the item was
found where the plan puts it; an item missing from its place, or one the plan does not place, is
named and left out."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.audio_items import volume_of
from dvrkit.conform_model import ConformPlan
from dvrkit.mix_gains import MAX_RAISE_DB
from dvrkit.mix_sum import LAYOUTS, Layout, NotModelled, SumItem
from dvrkit.report import quoted
from dvrkit.track_items import PlannedItem, clips_on, placed_items, planned_items, whole

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class LiveMix:
    """The items the render should play as the timeline holds them, those left out and why, and
    each item that sits where the plan has none or is missing where the plan has one."""

    items: tuple[SumItem, ...]
    not_modelled: tuple[NotModelled, ...]
    unmatched: tuple[str, ...]


def _samples(frames: int, rate: int, fps: int) -> int:
    return round(Fraction(frames * rate, fps))


class _Reader:
    """Reads one timeline against one plan; each track's layout is asked for once."""

    def __init__(self, timeline: Timeline, plan: ConformPlan) -> None:
        self._timeline = timeline
        self._plan = plan
        self._rate = plan.project.audio_rate
        self._fps = plan.project.timeline_fps
        self._media = {each.key: each for each in plan.media}
        self._layouts: dict[int, object] = {}

    def layout(self, track: int) -> object:
        if track not in self._layouts:
            self._layouts[track] = self._timeline.GetTrackSubType("audio", track)
        return self._layouts[track]

    def item(self, planned: PlannedItem, clip: TimelineItem) -> SumItem | NotModelled | None:
        """The item as it plays, why it cannot be modelled, or None when it is switched off."""
        label = planned.key.label
        # Only False is off: a dropped handle answers None, which proves nothing either way.
        enabled = clip.GetClipEnabled()
        if enabled is False:
            return None
        if enabled is not True:
            return NotModelled(label, f"its switch reads {enabled!r}: whether it plays is unknown")
        length = whole(clip.GetDuration())
        if length != planned.frames:
            return NotModelled(
                label,
                f"its length reads {length} frames where the plan has {planned.frames}, and its "
                "source range is read from the plan",
            )
        gain = volume_of(clip)
        if gain is None:
            return NotModelled(label, "its volume reads no number")
        # The measured range of AudioVolume ends at +12 dB; what Resolve does above is UNTESTED.
        if gain > MAX_RAISE_DB:
            return NotModelled(
                label, f"its volume reads {gain:+.1f} dB, above the measured {MAX_RAISE_DB:+g} dB"
            )
        fades = self._fades(clip, planned.frames)
        if isinstance(fades, str):
            return NotModelled(label, fades)
        read = self.layout(planned.key.track)
        layout = next((each for each in LAYOUTS if each == read), None)
        channels = self._media[planned.media_key].audio_channels
        if layout is None or channels is None:
            return NotModelled(
                label,
                f"its file holds {channels} channel(s) and its track reads {read!r}, so the "
                "render level is unknown",
            )
        # A channel law nobody measured is named by the sum, which leaves the item out.
        return self._sum_item(planned, layout, channels, gain, fades)

    def _fades(self, clip: TimelineItem, frames: int) -> tuple[int, int] | str:
        read = clip.GetFades() or {}
        ends = (whole(read.get("FadeIn")), whole(read.get("FadeOut")))
        if ends[0] is None or ends[1] is None or ends[0] + ends[1] > frames:
            return f"its fades read {dict(read)!r}, no whole frames that fit its {frames}"
        return ends[0], ends[1]

    def _sum_item(
        self,
        planned: PlannedItem,
        layout: Layout,
        channels: int,
        gain: float,
        fades: tuple[int, int],
    ) -> SumItem:
        rate, fps = self._rate, self._fps
        return SumItem(
            label=planned.key.label,
            path=Path(self._media[planned.media_key].path),
            start=_samples(planned.key.start_frame, rate, fps),
            source_start=_samples(planned.source_in, rate, fps),
            length=_samples(planned.frames, rate, fps),
            channels=channels,
            layout=layout,
            gain_db=gain,
            fade_in=_samples(fades[0], rate, fps),
            fade_out=_samples(fades[1], rate, fps),
        )

    def strays(self) -> list[str]:
        """Each clip on an audio track at a start the plan does not give that track."""
        origin = self._timeline.GetStartFrame()
        planned: dict[int, set[int]] = {}
        for each in planned_items(self._plan):
            if each.key.kind == "audio":
                planned.setdefault(each.key.track, set()).add(each.key.start_frame)
        count = whole(self._timeline.GetTrackCount("audio")) or 0
        found: list[str] = []
        for track in range(1, count + 1):
            for clip in clips_on(self._timeline, "audio", track):
                start = whole(clip.GetStart())
                if start is None:
                    found.append(f"A{track}: an item whose start reads no whole frame")
                elif start - origin not in planned.get(track, set()):
                    found.append(f"A{track}@{start - origin}: an item the plan does not place")
        return found


def read_live_mix(timeline: Timeline, plan: ConformPlan) -> LiveMix:
    """The mix the timeline holds at the plan's places; source ranges are the plan's."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    reader = _Reader(timeline, plan)
    placed = {
        each.planned.key.label: each.clip
        for each in placed_items(timeline, plan)
        if each.planned.key.kind == "audio"
    }
    items: list[SumItem] = []
    left_out: list[NotModelled] = []
    unmatched: list[str] = []
    for planned in planned_items(plan):
        if planned.key.kind != "audio":
            continue
        clip = placed.get(planned.key.label)
        if clip is None:
            unmatched.append(f"{planned.key.label}: no item where the plan puts it")
            continue
        found = reader.item(planned, clip)
        if isinstance(found, SumItem):
            items.append(found)
        elif isinstance(found, NotModelled):
            left_out.append(found)
    unmatched += reader.strays()
    LOG.info(
        "live mix: %d item(s) modelled, %d not modelled, %d unmatched",
        len(items),
        len(left_out),
        len(unmatched),
    )
    if unmatched:
        LOG.warning("items that do not match the plan: %s", "; ".join(unmatched))
    return LiveMix(tuple(items), tuple(left_out), tuple(unmatched))
