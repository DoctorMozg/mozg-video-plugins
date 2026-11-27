"""PKG-023: every legal line of the brief is shown in the master and in every version, and a legal
super shows only a line of the brief."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay, Package, VersionCut
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_Super = tuple[int, Overlay]


def legal_source(subject: Subject) -> list[Issue]:
    """PKG-023: the words of a legal super are the user's, kept once in `brief.legal`; each line
    reaches the master and each version, by a super of the master over a kept shot or its own."""
    lines = [line.id for line in subject.brief.legal]
    package = subject.package
    supers = [
        (place, overlay)
        for place, overlay in enumerate(_overlays(package, bool(lines)))
        if overlay.kind is OverlayKind.LEGAL
    ]
    if not lines and not supers:
        raise Unavailable("the brief gives no legal line and no overlay is a legal super")
    issues = [_stray(place, each) for place, each in supers if each.legal_id not in lines]
    master = {each.legal_id for _, each in supers if each.version is None}
    issues.extend(_unshown(line, "the master", "overlays") for line in lines if line not in master)
    for index, cut in enumerate(package.versions):
        shown_in = _in_version(cut, supers)
        where = f"the version {shown(cut.id)}"
        path = f"versions[{index}]"
        issues.extend(_unshown(line, where, path) for line in lines if line not in shown_in)
    LOG.debug("%d legal lines, %d supers, %d faults", len(lines), len(supers), len(issues))
    return issues


def _overlays(package: Package, owed: bool) -> Sequence[Overlay]:
    """The overlays; before the audio stage writes them a brief with legal lines waits for them,
    and one without has nothing to wait for."""
    try:
        return package.overlays
    except Unavailable:
        if owed:
            raise
        return ()


def _in_version(cut: VersionCut, supers: list[_Super]) -> set[str | None]:
    kept = {each.shot_id for each in cut.shots}
    return {
        each.legal_id
        for _, each in supers
        if each.version == cut.id or (each.version is None and each.shot_id in kept)
    }


def _stray(place: int, overlay: Overlay) -> Issue:
    path = f"overlays[{place}].legal_id"
    return Issue(
        path,
        f"The legal super {shown(overlay.id)} names {shown(overlay.legal_id or '')}, which is no "
        "line of the brief, and a super shows only the user's own words.",
        f"{path} is {overlay.legal_id}; brief.legal has no line of that id",
        FixKind.CREATIVE,
        "Name a line of brief.legal, or ask the user for the line and add it to the brief.",
    )


def _unshown(line: str, where: str, path: str) -> Issue:
    return Issue(
        path,
        f"The legal line {shown(line)} of the brief is shown nowhere in {where}, and every legal "
        "line goes in every cut.",
        f"no overlay of kind legal with legal_id {line} reaches {where}",
        FixKind.CREATIVE,
        f"Add a legal super naming {shown(line)} over a shot that {where} keeps, or one of its "
        "own.",
    )
