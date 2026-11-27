"""PKG-013, PKG-015 and PKG-016: the song of the brief fits the piece, its family and its story."""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Song
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

MUSIC_VIDEO = "music-video"

# A length is typed in whole seconds, so a song a second off the runtime or the file is the same.
SONG_SLACK_S = 1.0


def recorded_song(subject: Subject) -> Song:
    """The song of the brief; a check of the song is skipped for a brief that records none."""
    song = subject.brief.song
    if song is None:
        raise Unavailable("the brief records no song")
    return song


def song_runtime(subject: Subject) -> list[Issue]:
    """PKG-013: a runtime that is more than a second off the length of the song, since the song
    plays whole from the start of the piece: a longer piece outlasts it, a shorter one cuts it.
    """
    song = recorded_song(subject)
    runtime = subject.brief.runtime_s
    gap = runtime - song.length_s
    if abs(gap) <= SONG_SLACK_S + EPSILON:
        return []
    if gap > 0:
        compared, outcome = "longer", f"so the last {seconds(gap)} of the piece have no song"
    else:
        compared, outcome = "shorter", f"so the song is cut off {seconds(-gap)} before its end"
    LOG.info("%s: the runtime is %s than the song", subject.package.package_id, compared)
    return [
        Issue(
            "brief.runtime_s",
            f"The runtime of {seconds(runtime)} is {compared} than the {seconds(song.length_s)} "
            f"of the song, {outcome}.",
            f"brief.runtime_s is {num(runtime)}; brief.song.length_s is {num(song.length_s)}",
            FixKind.CREATIVE,
            f"Set the runtime to {seconds(song.length_s)}, the length of the song, or supply a "
            "song file cut to the length of the piece and record its length.",
        )
    ]


def song_family(subject: Subject) -> list[Issue]:
    """PKG-015: a song in the brief of a family that does not follow one, since only the music
    video maps its story to the sections of a song.
    """
    recorded_song(subject)
    family = subject.brief.family
    if family == MUSIC_VIDEO:
        return []
    LOG.info("%s: a song in a %s piece", subject.package.package_id, family)
    return [
        Issue(
            "brief.song",
            f"The brief records a song, but its family is {shown(family)}, and only a music "
            "video follows a song.",
            f"brief.song is set while brief.family is {shown(family)}",
            FixKind.CREATIVE,
            f"Set the family to {MUSIC_VIDEO}, or take the song out of brief.song and place the "
            "track in a music cue of the user with its file.",
        )
    ]


def song_sections_asked(subject: Subject) -> list[Issue]:
    """PKG-016: a music video that reaches its story with a song whose sections the user has not
    given, since the beats of the story are mapped to the sections.
    """
    if subject.brief.family != MUSIC_VIDEO:
        raise Unavailable("the brief is not for a music video, so no song sections are asked for")
    song = recorded_song(subject)
    if song.sections:
        return []
    LOG.info("%s: the story waits for the sections of the song", subject.package.package_id)
    return [
        Issue(
            "brief.song.sections",
            "The story of a music video is mapped to the sections of its song, and the brief "
            "records none.",
            "brief.song.sections is not set, and a music video follows the sections of its song",
            FixKind.CREATIVE,
            "Ask the user for the sections of the song, each a name and a start second, and "
            "record them in brief.song.sections.",
        )
    ]
