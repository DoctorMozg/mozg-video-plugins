"""PKG-014: the song file is there and lasts as long as the brief records."""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.footage_files import SongUnmeasured, SongUnusable
from dramakit.package import Song
from dramakit.package_song_fit import SONG_SLACK_S, recorded_song
from dramakit.subject import Subject, Unavailable
from dramakit.text import MAX_MESSAGE, shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def song_file(subject: Subject) -> list[Issue]:
    """PKG-014: once the files are looked at, a song file that cannot be used, or whose length
    ffprobe measures a second or more off the length the brief records.
    """
    song = recorded_song(subject)
    facts = None if subject.files is None else subject.files.song
    if facts is None:
        raise Unavailable("the song file on disk was not looked at in this run")
    if isinstance(facts, SongUnusable):
        return [_unusable(song, facts.problem)]
    if isinstance(facts, SongUnmeasured):
        raise Unavailable(f"the length of the song file was not measured: {facts.reason}")
    measured = facts.length_s
    LOG.debug(
        "%s: recorded %s s, measured %s s", subject.package.package_id, song.length_s, measured
    )
    if abs(measured - song.length_s) <= SONG_SLACK_S + EPSILON:
        return []
    return [_off(song, measured)]


def _unusable(song: Song, problem: str) -> Issue:
    file = shown(song.file, MAX_MESSAGE)
    return Issue(
        "brief.song.file",
        f"The song file {file} {problem}.",
        f"brief.song.file is {file}; the song a music video follows must exist as a file",
        FixKind.CREATIVE,
        "Point the brief at the song, put the file back, or ask the user for the song again.",
    )


def _off(song: Song, measured: float) -> Issue:
    file = shown(song.file, MAX_MESSAGE)
    return Issue(
        "brief.song.length_s",
        f"ffprobe measures {seconds(measured)} for the song file {file}, but the brief records "
        f"{seconds(song.length_s)}.",
        f"brief.song.length_s is {num(song.length_s)}; ffprobe measures {num(measured)} for {file}",
        FixKind.CREATIVE,
        "Check that the runtime and the sections still fit the song as it is now, then record "
        f"{num(measured)} as its length.",
    )
