"""SHT-093: a view that faces the outdoors says its own light when its place is lit indoors."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.package import Location
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The plugin's own short lists; words outside them are not read, so the rule misses rather than
# invents. UNTESTED against a corpus of packages.
_OUTDOORS = (
    "apron|street|terrace|yard|courtyard|garden|quay|pier|dock|deck|balcony|roof|rooftop|"
    "outside|outdoors|open air|open water|beach|runway|tarmac|road|square|field"
)
_INDOOR_LIGHT = (
    "table lamp|desk lamp|floor lamp|reading lamp|candle|candles|bulb|bulbs|fluorescent|"
    "chandelier|ceiling|cabin|interior|indoor|neon|firelight|fireplace|screen glow"
)
_OUTDOOR_WORDS = re.compile(rf"\b(?:{_OUTDOORS})\b", re.IGNORECASE)
_INDOOR_WORDS = re.compile(rf"\b(?:{_INDOOR_LIGHT})\b", re.IGNORECASE)


def view_light(subject: Subject) -> list[Issue]:
    """SHT-093: a view whose framing is outdoors (an apron, a street, a terrace) and that names no
    `light` of its own is drawn and staged lit by the lamps of an indoor place.
    """
    package = subject.package
    views = [
        (position, asset)
        for position, asset in enumerate(package.assets)
        if asset.place_view is not None and package.location(asset.subject_id or "") is not None
    ]
    if not views:
        raise Unavailable("no asset of a place has a place_view")
    issues: list[Issue] = []
    for position, asset in views:
        view, place = asset.place_view, package.location(asset.subject_id or "")
        if view is None or place is None or view.light is not None:
            continue
        outdoors, indoors = _OUTDOOR_WORDS.search(view.faces), _lamps_of(place)
        if outdoors and indoors:
            issues.append(_issue(position, asset.id, place, outdoors.group(), indoors))
    LOG.debug("%d of %d views face outdoors under an indoor light", len(issues), len(views))
    return issues


def _lamps_of(place: Location) -> str | None:
    """The words of the place's light that name an indoor source, or None."""
    said = [place.lighting or "", *(each.source for each in place.light)]
    found = _INDOOR_WORDS.search(" ".join(said))
    return None if found is None else found.group()


def _issue(position: int, asset_id: str, place: Location, outdoors: str, lamp: str) -> Issue:
    return Issue(
        f"assets[{position}].place_view.light",
        f"The view {shown(asset_id)} faces the outdoors and says no light of its own, so it is "
        f"lit as the place {shown(place.id)} is, indoors.",
        f"assets[{position}].place_view.faces names {shown(outdoors)} and the light of the "
        f"location {shown(place.id)} names {shown(lamp)}; place_view.light is absent",
        FixKind.CREATIVE,
        "Give the view a place_view.light in words for how it is lit outside (daylight, dusk, "
        "a street lamp), which replaces the place's lighting in the view's plate and in the "
        "takes staged from it.",
    )
