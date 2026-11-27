"""TIM-021: the end card closes each cut it belongs to and holds long enough to be read."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.audio_timing import PLACEMENT_TOLERANCE_S, Placed, Timeline
from dramakit.budget_common import seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay, Package, VersionCut
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Card:
    place: int
    overlay: Overlay
    # Seconds of its shot the card covers, from the start of the shot.
    first_s: float
    last_s: float
    placed: Placed


def end_card_hold(subject: Subject) -> list[Issue]:
    """TIM-021: each end card sits at the end of the master or of the version it closes and holds
    at least the family's `end_card_s` there.
    """
    floor = subject.params.end_card_s
    if floor is None:
        raise Unavailable("the family table gives no hold for an end card")
    package = subject.package
    timeline = Timeline(package)
    cards = list(_cards(package, timeline))
    if not cards:
        raise Unavailable("no overlay is an end card that sits on a shot of the piece")
    issues = [
        issue
        for card in cards
        if card.overlay.version is None
        for issue in _master(card, timeline, floor)
    ]
    for cut in package.versions:
        issues.extend(_in_version(cut, cards, package, floor))
    LOG.debug("%d end cards held to %g s: %d faults", len(cards), floor, len(issues))
    return issues


def _cards(package: Package, timeline: Timeline) -> Iterator[_Card]:
    for place, overlay in enumerate(package.overlays):
        if overlay.kind is not OverlayKind.END_CARD:
            continue
        placed = timeline.place(overlay.shot_id, overlay.range_s)
        # A card on no shot is for the reference checks to name.
        if placed is None:
            continue
        span = overlay.range_s
        if span is None or overlay.version is not None:
            # The range of a version's own card counts on the timeline of the version.
            yield _Card(place, overlay, 0.0, placed.shot.planned_s, placed)
        else:
            yield _Card(
                place, overlay, span.start_s - placed.start_s, span.end_s - placed.start_s, placed
            )


def _master(card: _Card, timeline: Timeline, floor: float) -> Iterator[Issue]:
    end_s = max(each.end_s for each in timeline.placed if not each.shot.is_insert)
    card_end = card.placed.start_s + card.last_s
    if card_end < end_s - PLACEMENT_TOLERANCE_S:
        yield _not_last(
            card, f"ends at {seconds(card_end)}, before the master ends at {seconds(end_s)}"
        )
    yield from _short(card, card.last_s - card.first_s, "the master", floor)


def _in_version(
    cut: VersionCut, cards: list[_Card], package: Package, floor: float
) -> Iterator[Issue]:
    kept = {each.shot_id: each for each in cut.shots}
    card = next((each for each in cards if each.overlay.version == cut.id), None) or next(
        (each for each in cards if each.overlay.version is None and each.overlay.shot_id in kept),
        None,
    )
    if card is None:
        # A version with no card is PKG-021's to name.
        return
    shot_id = card.placed.shot.id
    if cut.shots[-1].shot_id != shot_id:
        yield _not_last(
            card,
            f"sits on shot {shown(shot_id)}, and the version {shown(cut.id)} ends on another shot",
        )
    window = kept.get(shot_id)
    if window is None:
        return
    start = window.in_s or 0.0
    end = card.placed.shot.planned_s if window.out_s is None else window.out_s
    held = max(0.0, min(end, card.last_s) - max(start, card.first_s))
    if card.overlay.version is not None and card.overlay.range_s is not None:
        held = card.overlay.range_s.end_s - card.overlay.range_s.start_s
    yield from _short(card, held, f"the version {shown(cut.id)}", floor)


def _not_last(card: _Card, where: str) -> Issue:
    path = f"overlays[{card.place}]"
    return Issue(
        path,
        f"The end card {shown(card.overlay.id)} {where}, and an end card closes its cut.",
        f"{path} {where}",
        FixKind.CREATIVE,
        "Put the end card on the last shot of the cut, or move that shot to the end.",
    )


def _short(card: _Card, held: float, cut: str, floor: float) -> Iterator[Issue]:
    if held >= floor - PLACEMENT_TOLERANCE_S:
        return
    path = f"overlays[{card.place}]"
    yield Issue(
        path,
        f"The end card {shown(card.overlay.id)} holds {seconds(held)} in {cut}, under the "
        f"{seconds(floor)} the family gives an end card to be read.",
        f"{path} holds {held:g} s in {cut}; family end_card_s is {floor:g}",
        FixKind.CREATIVE,
        f"Hold the end card at least {seconds(floor)}: lengthen its shot or its range, or keep "
        "more of its shot in the version.",
    )
