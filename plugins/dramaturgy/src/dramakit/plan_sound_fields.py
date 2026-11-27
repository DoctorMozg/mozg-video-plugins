"""SND-015 and SND-016: an ambience bed names its place and its source, and the second of a sync
event lies on a shot written for sync sound, inside the part of the take that shot shows."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import AudioCue, Package
from dramakit.package_terms import AudioContent
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def beds_placed(subject: Subject) -> list[Issue]:
    """SND-015: a bed names a location the package declares, is the only bed of that location,
    and names the source that gives its file: generate, user or library.
    """
    package = subject.package
    beds = [(place, cue) for place, cue in enumerate(package.audio_cues) if cue.bed is not None]
    if not beds:
        raise Unavailable("the package has no ambience bed")
    issues: list[Issue] = []
    first: dict[str, int] = {}
    for place, cue in beds:
        location = str(cue.bed)
        if package.location(location) is None:
            issues.append(_undeclared(package, place, cue, location))
        elif location in first:
            issues.append(_second_bed(place, cue, location, first[location]))
        else:
            first[location] = place
        if cue.source is None:
            issues.append(_no_source(place, cue))
    LOG.debug("%s: %d issues over %d beds", package.package_id, len(issues), len(beds))
    return issues


def _undeclared(package: Package, place: int, cue: AudioCue, location: str) -> Issue:
    declared = ", ".join(each.id for each in package.locations) or "none"
    return Issue(
        f"audio_cues[{place}].bed",
        f"The bed {clipped(cue.id, SHOWN_LIMIT)} is the bed of {clipped(location, SHOWN_LIMIT)}, "
        "a location the package does not declare, so no scene plays it.",
        f"audio_cues[{place}].bed is {location}; the declared locations: {declared}",
        FixKind.CREATIVE,
        "Name a declared location in bed, or declare the location in locations.",
    )


def _second_bed(place: int, cue: AudioCue, location: str, earlier: int) -> Issue:
    return Issue(
        f"audio_cues[{place}].bed",
        f"The bed {clipped(cue.id, SHOWN_LIMIT)} is a second bed of "
        f"{clipped(location, SHOWN_LIMIT)}, so the two would play over each other under every "
        "scene there.",
        f"audio_cues[{place}].bed and audio_cues[{earlier}].bed are both {location}",
        FixKind.CREATIVE,
        "Keep one bed for each location: mix the two sounds into one file, or put the other on "
        "a shot as an ambience cue.",
    )


def _no_source(place: int, cue: AudioCue) -> Issue:
    return Issue(
        f"audio_cues[{place}].source",
        f"The bed {clipped(cue.id, SHOWN_LIMIT)} names no source, so nothing says whether its "
        "file is made from a paid sound request or supplied.",
        f"audio_cues[{place}].source is not set on a bed",
        FixKind.CREATIVE,
        "Set the source: generate to have the bed made from a sound request, user or library for "
        "a file that someone supplies (with its file).",
    )


def event_seconds(subject: Subject) -> list[Issue]:
    """SND-016: event_s sits only on a shot written sync_sfx, and inside the part of the take
    that the shot shows, since the cut leaves the rest of the take out.
    """
    package = subject.package
    timed = [
        (listed, at) for listed in listed_shots(package) if (at := listed.shot.event_s) is not None
    ]
    if not timed:
        raise Unavailable("no shot sets event_s")
    issues: list[Issue] = []
    for listed, at in timed:
        found = _event_issue(package, listed, at)
        if found is not None:
            issues.append(found)
    LOG.debug("%s: %d of %d event seconds misplaced", package.package_id, len(issues), len(timed))
    return issues


def _event_issue(package: Package, listed: ListedShot, at: float) -> Issue | None:
    shot = listed.shot
    path = f"{listed.path}.event_s"
    name = clipped(shot.id, SHOWN_LIMIT)
    if shot.audio_content is not AudioContent.SYNC_SFX:
        return Issue(
            path,
            f"Shot {name} sets event_s but is written {shot.audio_content.value}, so no sound of "
            "an event is asked for at that second.",
            f"{path} is {at:g} on a shot whose audio_content is {shot.audio_content.value}",
            FixKind.CREATIVE,
            "Write the shot sync_sfx if its own sound is an event on screen, or remove event_s.",
        )
    # A window that cannot be told is SHT-052's to name.
    if package.takes.fault_of(shot) is not None:
        return None
    window = package.takes.of(shot)
    if window.in_s - EPSILON <= at <= window.out_s + EPSILON:
        return None
    return Issue(
        path,
        f"Shot {name} sets its event at {at:g} s of the take, outside the {window.in_s:g} to "
        f"{window.out_s:g} s it shows, so the cut leaves the event out.",
        f"{path} is {at:g}; the shot shows {window.in_s:g} to {window.out_s:g} s of the take of "
        f"{window.owner.id}",
        FixKind.CREATIVE,
        "Set event_s to the second of the take where the event sounds, inside the part the shot "
        "shows.",
    )
