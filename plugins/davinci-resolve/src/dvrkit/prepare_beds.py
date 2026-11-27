"""Stems baked again as beds that dip under a stem above them and under an own or duck insert,
on the planned layout; the dip is resolve-audio's duck-bed recipe."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from dvrkit.conform_manifest import ManifestView
from dvrkit.conform_run import MAX_PLAN_SECONDS
from dvrkit.planned_layout import Span, duck_windows, lowering_inserts, planned_layout
from dvrkit.prepare_estimate import estimate_bytes
from dvrkit.prepare_facts import sound_seconds
from dvrkit.prepare_model import (
    DUCK_BED,
    MAX_CHANNELS,
    Action,
    Duck,
    PlanItem,
    Recipe,
    shown,
)
from dvrkit.report import capped
from dvrkit.stem_span import Sounding, through_file
from dvrkit.timecode import seconds_to_frames, whole_rate

LOG = logging.getLogger(__name__)

# A stem dips only when it has a duck_priority, so that is the reason of every bed.
DUCK_PRIORITY = "duck_priority"
BED_SUFFIX = ".ducked.wav"
MAX_WINDOWS_SHOWN = 4


def file_frames(item: PlanItem, fps: int) -> int | None:
    """How many frames the stem's file fills, counted as the conform counts them."""
    seconds = None if item.facts is None else sound_seconds(item.facts)
    if seconds is None:
        return None
    return max(1, seconds_to_frames(min(seconds, MAX_PLAN_SECONDS), fps))


def _channels(item: PlanItem) -> int | None:
    """The channels of the plain copy of a stem: its recipe's, else those of its file."""
    if item.recipe is not None:
        return item.recipe.audio_channels
    audio = None if item.facts is None else item.facts.audio
    return None if audio is None else audio.channels


def _action(duck: Duck, runs: int) -> Action:
    frames = [f"{start}-{end}" for start, end in duck.windows]
    # A bed laid in runs dips in its file's own frames, which the timeline's no longer match.
    where = "the planned layout" if runs == 1 else f"its file laid in {runs} runs of its scenes"
    detail = (
        f"a copy {duck.depth_db:g} dB down in frames {capped(frames, MAX_WINDOWS_SHOWN)} of "
        f"{where}, {duck.attack_s:g} s attack, {duck.release_s:g} s release, after "
        "resolve-audio's duck-bed recipe (UNTESTED on a film)"
    )
    return Action(DUCK_BED, (DUCK_PRIORITY,), detail)


def _bed(stem: PlanItem, recipe: Recipe, action: Action, out: Path) -> PlanItem:
    return PlanItem(
        key=stem.key,
        kind="bed",
        source=stem.source,
        outcome="prepare",
        actions=(action,),
        recipe=recipe,
        target=out / f"{stem.key}{BED_SUFFIX}",
        estimated_bytes=estimate_bytes(stem.facts, recipe),
        facts=stem.facts,
    )


def bed_items(
    items: Sequence[PlanItem], view: ManifestView, out: Path, audio_rate: int
) -> list[PlanItem]:
    """A bed for every stem that dips somewhere on the planned layout; the stem itself stays
    as planned, so the conform can place the plain copy when the bed no longer fits."""
    fps = whole_rate(view.project.timeline_fps)
    layout = planned_layout(view, fps)
    # A stem the rules let through is placed by the conform, whether or not it can be a bed.
    placed = {
        item.key: item
        for item in items
        if item.kind == "stem" and item.outcome != "refused" and item.facts is not None
    }
    pieces: dict[str, tuple[Sounding[int], ...]] = {}
    for stem in view.stems:
        item = placed.get(stem.stem_id)
        laid = () if item is None else layout.stem_pieces(stem, file_frames(item, fps))
        if laid:
            pieces[stem.stem_id] = laid
    spans = {key: [Span(piece.start, piece.end) for piece in laid] for key, laid in pieces.items()}
    beds: list[PlanItem] = []
    priorities = {stem.stem_id: stem.duck_priority for stem in view.stems}
    lowering = lowering_inserts(view, layout)
    for key, windows in duck_windows(priorities, spans, lowering).items():
        laid = pieces[key]
        if laid[0].source_in:
            # A bed dips from its file's start; the conform plays this stem from inside its file.
            LOG.info("stem %s starts inside its file, its lead cut at frame 0: no bed", shown(key))
            continue
        channels = _channels(placed[key])
        if channels not in (1, MAX_CHANNELS):
            LOG.warning("stem %s dips, but a bed is written in 1 or 2 channels: none", shown(key))
            continue
        dips = through_file(laid, ((each.start, each.end) for each in windows))
        duck = Duck(dips, laid[0].start, fps)
        recipe = Recipe("wav", None, "pcm", audio_rate, channels, duck=duck)
        beds.append(_bed(placed[key], recipe, _action(duck, len(laid)), out))
        LOG.info("stem %s dips in %d window(s): a bed is baked", shown(key), len(windows))
    LOG.info("beds: %d of %d placed stem(s) dip", len(beds), len(spans))
    return beds
