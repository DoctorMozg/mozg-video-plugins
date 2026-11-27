"""SND-019: a legal super holds long enough for its words to be read, in every cut it reaches."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.audio_timing import PLACEMENT_TOLERANCE_S, Placed, Timeline
from dramakit.budget_common import seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay, VersionCut
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# BCAP 8.3 gives the longer recognition time from 10 words on, as supers.recognition_long_s says.
LONG_SUPER_WORDS = 10


@dataclass(frozen=True)
class _Super:
    place: int
    overlay: Overlay
    words: int
    placed: Placed
    # Seconds of its shot the super covers, from the start of the shot.
    first_s: float
    last_s: float


def super_hold(subject: Subject) -> list[Issue]:
    """SND-019: each legal super holds its words at `supers.seconds_per_word` plus the recognition
    time of its length, in the master and, over the part of its shot a version keeps, in each
    version."""
    rates = subject.catalog.rates
    per_word = rates.get("supers.seconds_per_word").number
    short = rates.get("supers.recognition_short_s").number
    long = rates.get("supers.recognition_long_s").number

    def needed(words: int) -> float:
        return words * per_word + (long if words >= LONG_SUPER_WORDS else short)

    supers = list(_supers(subject))
    if not supers:
        raise Unavailable("no legal super names a line of the brief and sits on a shot")
    issues = [
        issue
        for each in supers
        if each.overlay.version is None
        for issue in _short(each, each.last_s - each.first_s, "the master", needed(each.words))
    ]
    for cut in subject.package.versions:
        for each, held in _in_version(cut, supers):
            issues.extend(_short(each, held, f"the version {shown(cut.id)}", needed(each.words)))
    LOG.debug("%d legal supers, %d held too briefly", len(supers), len(issues))
    return issues


def _supers(subject: Subject) -> Iterator[_Super]:
    lines = {line.id: line.text for line in subject.brief.legal}
    package = subject.package
    timeline = Timeline(package)
    for place, overlay in enumerate(package.overlays):
        text = lines.get(overlay.legal_id or "")
        if overlay.kind is not OverlayKind.LEGAL or text is None:
            continue
        placed = timeline.place(overlay.shot_id, overlay.range_s)
        if placed is None:
            continue
        span = overlay.range_s
        words = len(text.split())
        if span is None or overlay.version is not None:
            # The range of a version's own super counts on the timeline of the version.
            first, last = 0.0, placed.shot.planned_s
            if span is not None:
                first, last = 0.0, span.end_s - span.start_s
            yield _Super(place, overlay, words, placed, first, last)
        else:
            start = placed.start_s
            yield _Super(place, overlay, words, placed, span.start_s - start, span.end_s - start)


def _in_version(cut: VersionCut, supers: list[_Super]) -> Iterator[tuple[_Super, float]]:
    kept = {each.shot_id: each for each in cut.shots}
    for each in supers:
        if each.overlay.version == cut.id:
            yield each, each.last_s - each.first_s
            continue
        window = kept.get(each.placed.shot.id)
        if each.overlay.version is not None or window is None:
            continue
        start = window.in_s or 0.0
        end = each.placed.shot.planned_s if window.out_s is None else window.out_s
        yield each, max(0.0, min(end, each.last_s) - max(start, each.first_s))


def _short(each: _Super, held: float, cut: str, needed: float) -> Iterator[Issue]:
    if held >= needed - PLACEMENT_TOLERANCE_S:
        return
    path = f"overlays[{each.place}]"
    yield Issue(
        path,
        f"The legal super {shown(each.overlay.id)} holds {seconds(held)} in {cut}, and its "
        f"{each.words} words need {seconds(needed)} to be read.",
        f"{path} holds {held:g} s in {cut}; {each.words} words need {needed:g} s",
        FixKind.CREATIVE,
        f"Hold the super at least {seconds(needed)}: lengthen its range or its shot, keep more "
        "of the shot in the version, or ask the user for a shorter line.",
    )
