"""CHR-011: every place that a beat is set in is a location the bible declares."""

from __future__ import annotations

from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown


def locations_exist(subject: Subject) -> list[Issue]:
    """The beats name a place before the bible exists, so the check waits for the locations."""
    declared = {location.id for location in subject.package.locations}
    placed = [
        (position, beat, place)
        for position, beat in enumerate(subject.package.script.beats)
        if (place := beat.location_id) is not None
    ]
    if not placed:
        raise Unavailable("no beat of the script map names a location")
    issues: list[Issue] = []
    for position, beat, place in placed:
        if place in declared:
            continue
        path = f"script.beats[{position}].location_id"
        issues.append(
            Issue(
                path,
                f"Beat {shown(beat.id)} is set in {shown(place)}, "
                "which is not in the location list.",
                f"{path} is {shown(place)}, and no entry of locations[] has that id",
                FixKind.CREATIVE,
                "Declare the location in locations[], or set the beat in one that is declared.",
            )
        )
    return issues
