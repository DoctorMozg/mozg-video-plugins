"""Fades dvr-mix suggests for the sound items of a conform plan when the user asks for them: taste
values with no source claimed, UNTESTED, which the user keeps or drops."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass

from dvrkit.audio_items import Fades
from dvrkit.conform_model import ConformPlan
from dvrkit.report import quoted
from dvrkit.track_items import PlannedItem, planned_items

LOG = logging.getLogger(__name__)

# Taste values, UNTESTED: a sound that starts out of silence or ends into it, one that butts
# against the next sound on its own track, and one that runs into the end of the timeline.
INTO_SILENCE_FRAMES = 6
BUTT_CUT_FRAMES = 2
END_FADE_S = 1.0
RULE = (
    f"{INTO_SILENCE_FRAMES} frames out of or into silence, {BUTT_CUT_FRAMES} at a cut against "
    f"the next sound on the track, {END_FADE_S:g} s into the end of the timeline"
)


@dataclass(frozen=True)
class SuggestedFade:
    """The fades suggested for one planned sound item."""

    planned: PlannedItem
    fades: Fades

    @property
    def label(self) -> str:
        return self.planned.key.label


@dataclass(frozen=True)
class _Edges:
    """Where the playing sound items of one track start and stop."""

    starts: frozenset[int]
    stops: frozenset[int]


def _span(item: PlannedItem) -> tuple[int, int]:
    return item.key.start_frame, item.key.start_frame + item.frames


def _fitted(fade_in: int, fade_out: int, frames: int) -> Fades:
    """Two fades never cross: on a short item the fade in keeps at most half of it."""
    if fade_in + fade_out <= frames:
        return Fades(fade_in, fade_out)
    fade_in = min(fade_in, frames // 2)
    return Fades(fade_in, min(fade_out, frames - fade_in))


def _suggest(item: PlannedItem, edges: _Edges, length: int, end_frames: int) -> Fades:
    start, stop = _span(item)
    fade_in = BUTT_CUT_FRAMES if start in edges.stops else INTO_SILENCE_FRAMES
    if stop >= length:
        fade_out = end_frames
    else:
        fade_out = BUTT_CUT_FRAMES if stop in edges.starts else INTO_SILENCE_FRAMES
    return _fitted(fade_in, fade_out, item.frames)


def suggest_fades(plan: ConformPlan) -> tuple[SuggestedFade, ...]:
    """A fade at each end of every sound item that plays, in key order; a muted item gets none
    and counts as silence beside its neighbours."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    playing = [item for item in planned_items(plan) if item.key.kind == "audio" and not item.muted]
    spans: defaultdict[int, list[tuple[int, int]]] = defaultdict(list)
    for item in playing:
        spans[item.key.track].append(_span(item))
    edges = {
        track: _Edges(frozenset(a for a, _ in found), frozenset(b for _, b in found))
        for track, found in spans.items()
    }
    end_frames = round(END_FADE_S * plan.project.timeline_fps)
    found = tuple(
        SuggestedFade(item, _suggest(item, edges[item.key.track], plan.totals.frames, end_frames))
        for item in playing
    )
    LOG.info("suggested fades for %d sound item(s), UNTESTED taste values", len(found))
    return found
