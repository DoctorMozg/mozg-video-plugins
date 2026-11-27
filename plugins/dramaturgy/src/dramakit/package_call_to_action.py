"""PKG-021: an end card shows the brief's call to action; one closes the master and each cut."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence

from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay, Package, VersionCut
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_Card = tuple[int, Overlay]


def call_to_action(subject: Subject) -> list[Issue]:
    """PKG-021: no end card without a call to action in the brief; with one, the master has
    exactly one, and each version ends on exactly one, its own or the master's over a kept shot.
    """
    package = subject.package
    cards = [
        (place, overlay)
        for place, overlay in enumerate(package.overlays)
        if overlay.kind is OverlayKind.END_CARD
    ]
    if subject.brief.call_to_action is None:
        if not cards:
            raise Unavailable("the brief gives no call to action, and no overlay is an end card")
        return [_no_action(place) for place, _ in cards]
    asked = {each.id for each in subject.brief.versions}
    issues = [_unknown_version(place, card) for place, card in cards if _strays(card, asked)]
    issues.extend(_master(cards))
    issues.extend(issue for cut in package.versions for issue in _version(cut, cards, package))
    LOG.debug("%d end cards, %d faults", len(cards), len(issues))
    return issues


def _strays(card: Overlay, asked: set[str]) -> bool:
    return card.version is not None and card.version not in asked


def _master(cards: Sequence[_Card]) -> Iterator[Issue]:
    master = [place for place, card in cards if card.version is None]
    if not master:
        yield Issue(
            "overlays",
            "The brief asks the viewer for an action, but no end card of the master shows it.",
            "brief.call_to_action is set; no overlay of kind end_card is without a version",
            FixKind.CREATIVE,
            "Add one overlay of kind end_card over the last shot of the master; it shows the "
            "brief's call to action in the user's words and carries no text of its own.",
        )
    for place in master[1:]:
        yield Issue(
            f"overlays[{place}]",
            f"The master has {len(master)} end cards, and one closes a cut.",
            f"overlays[{master[0]}] is already an end card of the master",
            FixKind.CREATIVE,
            "Keep the end card over the last shot and take out the others.",
        )


def _version(cut: VersionCut, cards: Sequence[_Card], package: Package) -> Iterator[Issue]:
    kept = {each.shot_id for each in cut.shots}
    own = [place for place, card in cards if card.version == cut.id]
    carried = [place for place, card in cards if card.version is None and card.shot_id in kept]
    # A second card of the master is the master's fault, named there, so it counts once here.
    showing = len(own) + min(len(carried), 1)
    shown_id = shown(cut.id)
    where = f"versions[{package.versions.index(cut)}]"
    if not showing:
        yield Issue(
            where,
            f"The version {shown_id} ends on no end card.",
            f"no end card names the version {shown_id}, and none of the master is over a shot "
            "it keeps",
            FixKind.CREATIVE,
            f"Add an overlay of kind end_card with version {cut.id} over the last shot the "
            "version keeps, or keep the master's last shot in the version.",
        )
    elif showing > 1:
        places = ", ".join(f"overlays[{place}]" for place in [*own, *carried[:1]])
        yield Issue(
            where,
            f"The version {shown_id} shows {showing} end cards, and one closes a cut.",
            f"{places} are end cards of the version {shown_id}",
            FixKind.CREATIVE,
            "Keep one end card for the version: its own, or the master's over a shot it keeps.",
        )


def _no_action(place: int) -> Issue:
    return Issue(
        f"overlays[{place}]",
        "An end card shows the brief's call to action, and the brief gives none.",
        f"overlays[{place}].kind is end_card; brief.call_to_action is not set",
        FixKind.CREATIVE,
        "Ask the user for the action and where it points and record it in brief.call_to_action, "
        "or take the end card out; the tools never write a call to action.",
    )


def _unknown_version(place: int, card: Overlay) -> Issue:
    version = shown(str(card.version))
    return Issue(
        f"overlays[{place}].version",
        f"The end card belongs to the version {version}, which the brief does not ask for.",
        f"overlays[{place}].version is {version}; brief.versions has no such id",
        FixKind.CREATIVE,
        "Name a version of brief.versions, or take the version out to make the card the master's.",
    )
