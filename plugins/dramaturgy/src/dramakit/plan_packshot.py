"""SHT-097: an ad that sells a product closes on a packshot of it alone, in the master and in each
version."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot, VersionCut
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The packshot may sit under the end card, or just before the shot that carries it.
_CLOSING_SHOTS = 2


def packshot(subject: Subject) -> list[Issue]:
    """SHT-097: a piece with a product prop has a packshot among the last two shots of the
    master's main line, each version keeps one, and a packshot shows no character."""
    package = subject.package
    if not any(prop.product for prop in package.props):
        raise Unavailable("no prop is the product")
    places = {shot.id: place for place, shot in enumerate(package.shots)}
    main = [shot for shot in package.in_play_order() if not shot.is_insert]
    issues = list(_master(main))
    issues.extend(issue for cut in package.versions for issue in _version(package, cut))
    issues.extend(
        _crowded(places[shot.id], shot)
        for shot in package.shots
        if shot.packshot and shot.characters
    )
    LOG.debug("%d packshot faults over %d versions", len(issues), len(package.versions))
    return issues


def _master(main: list[Shot]) -> Iterator[Issue]:
    if any(shot.packshot for shot in main[-_CLOSING_SHOTS:]):
        return
    earlier = [shot.id for shot in main if shot.packshot]
    where = (
        f"its packshot {', '.join(shown(each) for each in earlier)} comes earlier"
        if earlier
        else "it has no packshot"
    )
    yield Issue(
        "shots",
        f"The ad sells a product, and {where}; the master closes on the product, alone and lit "
        "to sell it, before or under the end card.",
        f"no shot with packshot true is among the last {_CLOSING_SHOTS} main-line shots",
        FixKind.CREATIVE,
        "Make the last or second-to-last shot a packshot: the product alone, framed to sell it, "
        "with the product in its props.",
    )


def _version(package: Package, cut: VersionCut) -> Iterator[Issue]:
    kept = [package.shot(each.shot_id) for each in cut.shots]
    if any(shot is not None and shot.packshot for shot in kept):
        return
    yield Issue(
        f"versions[{package.versions.index(cut)}].shots",
        f"The version {shown(cut.id)} keeps no packshot, so it never shows the product alone.",
        f"no shot the version {cut.id} keeps has packshot true",
        FixKind.CREATIVE,
        "Keep the packshot in the version, cut shorter if the runtime asks.",
    )


def _crowded(place: int, shot: Shot) -> Issue:
    path = f"shots[{place}].characters"
    named = ", ".join(shown(each) for each in shot.characters)
    return Issue(
        path,
        f"The packshot {shown(shot.id)} shows {named}, and a packshot shows the product alone.",
        f"shots[{place}].packshot is true and {path} is not empty",
        FixKind.CREATIVE,
        "Take the characters out of the packshot, or make the shot a plain one and add a packshot.",
    )
