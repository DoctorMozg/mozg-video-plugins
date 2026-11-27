"""CHR-020: every location has a spec, the sentence that every shot set in it repeats."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Location
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)


def location_specs(subject: Subject) -> list[Issue]:
    """CHR-020: a location with no spec leaves its plate and its shots with nothing to repeat."""
    locations = subject.package.locations
    if not locations:
        raise Unavailable("the package lists no location")
    issues = [
        _no_spec(place, location)
        for place, location in enumerate(locations)
        if is_blank(location.spec)
    ]
    LOG.debug("%d of %d locations have no spec", len(issues), len(locations))
    return issues


def _no_spec(place: int, location: Location) -> Issue:
    path = f"locations[{place}].spec"
    return Issue(
        path,
        f"The location {shown(location.id)} has no spec, so the prompt of each shot set there "
        "describes the place by its name alone.",
        f"{path} is not set; the plan writes the name, spec, time of day and lighting of a place "
        "into the prompt of every shot set in it",
        FixKind.CREATIVE,
        "Write the spec: what the place is made of and what never moves in it, in one sentence.",
    )
