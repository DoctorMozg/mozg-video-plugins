"""SHT-071: a shot whose face sings or lip-syncs over a song plays inside one stretch of the song
where the voice sings, so the lips never move over a pause in the vocal."""

from __future__ import annotations

import logging
from typing import Final

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package, VocalSpan
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# How far a window may reach past a sung stretch, for a breath before the first word or a
# held last note that the measure cut short. UNTESTED against a viewer.
OVERHANG_S: Final = 0.25


def vocal_windows(subject: Subject) -> list[Issue]:
    """SHT-071: the stretch of the song a performing shot plays over lies inside one measured
    stretch of the voice, give or take OVERHANG_S at either end.
    """
    song = subject.brief.song
    if song is None:
        raise Unavailable("the brief records no song")
    if song.vocal_activity is None:
        raise Unavailable("nobody measured where the voice of the song sings")
    package = subject.package
    performing = [
        listed
        for listed in listed_shots(package)
        if listed.shot.is_performance and package.takes.fault_of(listed.shot) is None
    ]
    if not performing:
        raise Unavailable("no shot sings with the song or lip-syncs a line")
    sung = song.vocal_activity
    issues = [issue for listed in performing if (issue := _outside(package, listed, sung))]
    LOG.debug(
        "%s: %d of %d performing shots leave the voice",
        package.package_id,
        len(issues),
        len(performing),
    )
    return issues


def _outside(package: Package, listed: ListedShot, sung: tuple[VocalSpan, ...]) -> Issue | None:
    shot = listed.shot
    take = package.takes.of(shot)
    # A take made against the song mouths the slice from its anchor; any other plays on the cut.
    start = take.start_s if take.anchor_s is None else take.anchor_s + take.in_s
    end = start + (take.out_s - take.in_s)
    slack = OVERHANG_S + EPSILON
    if any(each.from_s - slack <= start and end <= each.to_s + slack for each in sung):
        return None
    field = "song_sync" if shot.song_sync else "audio_content"
    path = f"{listed.path}.{field}"
    kind = "sings with the song" if shot.song_sync else "lip-syncs a line"
    met = [each for each in sung if each.from_s < end and each.to_s > start]
    heard = (
        and_list([f"{num(each.from_s)} to {num(each.to_s)} s" for each in met])
        if met
        else "nowhere"
    )
    return Issue(
        path,
        f"Shot {shot.id} {kind} over {seconds(start)} to {seconds(end)} of the song, which no "
        "one stretch of the voice holds, so the lips move where the song has no voice.",
        f"{path} makes the face perform from {num(start)} s to {num(end)} s of the song; the voice "
        f"sings there {heard} (brief.song.vocal_activity), and a window may reach "
        f"{num(OVERHANG_S)} s past a sung stretch",
        FixKind.CREATIVE,
        "Move the shot onto one stretch where the voice sings, split it at the pause, or let it "
        "show no face that performs.",
    )
