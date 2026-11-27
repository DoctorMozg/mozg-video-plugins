"""CHR-029: a door, a window or a stair of a place spec is set in a named wall."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Location
from dramakit.place_walls import fixed_elements
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def fixed_in_a_wall(subject: Subject) -> list[Issue]:
    """CHR-029: a spec that says `a tall double door` and no wall lets a plate stand it free in
    the room, and every take drawn from that plate keeps it there.
    """
    locations = subject.package.locations
    read = [
        (place, location, fixed_elements(location.spec or ""))
        for place, location in enumerate(locations)
    ]
    if not any(elements for _, _, elements in read):
        raise Unavailable("no place spec names a door, a window or a stair")
    issues = [
        _issue(place, location, [each.word for each in elements if each.wall is None])
        for place, location, elements in read
        if any(each.wall is None for each in elements)
    ]
    LOG.debug("%d of %d places set an element in no named wall", len(issues), len(locations))
    return issues


def _issue(place: int, location: Location, loose: list[str]) -> Issue:
    path = f"locations[{place}].spec"
    words = and_list([shown(word) for word in loose])
    return Issue(
        path,
        f"The spec of the place {shown(location.id)} sets {words} in no named wall, so a plate "
        "may stand it free in the room.",
        f"{path} names {words} and no wall for it",
        FixKind.CREATIVE,
        "Name the wall that holds each, such as 'in the left wall' or 'in the wall behind the "
        "bed'.",
    )
