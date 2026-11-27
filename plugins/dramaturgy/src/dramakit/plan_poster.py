"""TIM-025: an explainer opens on a finished title card, so its poster frame is not blank."""

from __future__ import annotations

import logging

from dramakit.audio_timing import PLACEMENT_TOLERANCE_S, Timeline
from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)


def poster_frame(subject: Subject) -> list[Issue]:
    """TIM-025: a title overlay is on screen from the first frame of the master, with the brand's
    logo when the brief gives one, and no logo there fades in from blank.
    """
    package = subject.package
    timeline = Timeline(package)
    if not timeline.placed:
        raise Unavailable("the package holds no shot to open on")
    opening = [
        (place, overlay)
        for place, overlay in enumerate(package.overlays)
        if overlay.version is None and _starts_at_zero(overlay, timeline)
    ]
    issues: list[Issue] = []
    if not any(overlay.kind is OverlayKind.TITLE for _, overlay in opening):
        issues.append(_missing("a title overlay", "title card"))
    brand = subject.brief.brand
    wants_logo = brand is not None and brand.logo is not None
    if wants_logo and not any(o.logo is not None and o.logo.brand for _, o in opening):
        issues.append(_missing("the brand's logo overlay", "logo of brief.brand"))
    issues.extend(_fading(place, overlay) for place, overlay in opening if _fades_in(overlay))
    LOG.debug("poster frame: %d faults over %d overlays at 0 s", len(issues), len(opening))
    return issues


def _starts_at_zero(overlay: Overlay, timeline: Timeline) -> bool:
    placed = timeline.place(overlay.shot_id, overlay.range_s)
    if placed is None:
        return False
    start = placed.start_s if overlay.range_s is None else overlay.range_s.start_s
    return start <= PLACEMENT_TOLERANCE_S


def _fades_in(overlay: Overlay) -> bool:
    fade = None if overlay.logo is None else overlay.logo.fade
    return fade is not None and fade.in_s is not None and fade.in_s > 0


def _missing(what: str, label: str) -> Issue:
    return Issue(
        "overlays",
        f"The master of an explainer opens with no {label} on screen from its first frame, so the "
        "poster frame of a player is blank.",
        f"overlays[] holds none that starts at 0 s and is {what}",
        FixKind.CREATIVE,
        f"Start {what} at 0 s of the master, on the first shot or with a range that begins at 0.",
    )


def _fading(place: int, overlay: Overlay) -> Issue:
    fade = overlay.logo.fade.in_s if overlay.logo is not None and overlay.logo.fade else None
    return Issue(
        f"overlays[{place}].logo.fade.in_s",
        f"The logo overlay {overlay.id!r} is on screen at 0 s but fades in over {fade} s, so the "
        "poster frame shows it blank.",
        f"overlays[{place}].logo.fade.in_s is {fade} on an overlay that starts at 0 s",
        FixKind.CREATIVE,
        "Remove the fade-in of the logo that opens the master, or start it after the opening.",
    )
