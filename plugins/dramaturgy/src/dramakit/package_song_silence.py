"""SHT-057: a take made against the song follows a stretch of it that reaches past its silent
sections.
"""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Song
from dramakit.package_terms import Origin
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def song_silence(subject: Subject) -> list[Issue]:
    """SHT-057: the stretch of the song a take is generated against is not silent sections alone."""
    song = subject.brief.song
    if song is None:
        raise Unavailable("the brief records no song")
    if not any(each.silent for each in song.sections):
        raise Unavailable("no section of the song is silent")
    package = subject.package
    synced = [
        each
        for each in listed_shots(package, Origin.GENERATED)
        if each.shot.song_sync and not each.shot.is_reuse
    ]
    if not synced:
        raise Unavailable("no shot of the package is made against the song")
    issues = [issue for listed in synced if (issue := _on_silence(subject, listed, song))]
    LOG.debug(
        "%s: %d of %d song-synced takes follow silence",
        package.package_id,
        len(issues),
        len(synced),
    )
    return issues


def _on_silence(subject: Subject, listed: ListedShot, song: Song) -> Issue | None:
    take = subject.package.takes.of(listed.shot)
    start = take.anchor_s
    if start is None:
        raise ValueError(
            f"shot {listed.shot.id} is made against the song but its take has no anchor"
        )
    end = start + take.length_s
    # A take that runs outside the song is SHT-053's to report.
    under = _sections_under(song, start, end)
    if not under or not all(song.sections[place].silent for place in under):
        return None
    path = f"{listed.path}.song_sync"
    names = [shown(song.sections[place].name) for place in under]
    word = "section" if len(under) == 1 else "sections"
    silent = and_list([f"brief.song.sections[{place}]" for place in under])
    return Issue(
        path,
        f"The take of shot {listed.shot.id} is made against {seconds(start)} to {seconds(end)} "
        f"of the song, which lies in the silent {word} {and_list(names)}, so the generator has "
        "no song to follow.",
        f"{path} is true; the take runs from {num(start)} s to {num(end)} s of the song, and "
        f"{silent} {'is' if len(under) == 1 else 'are'} silent",
        FixKind.CREATIVE,
        "Play the shot where the song sounds, or take song_sync out of the shot.",
    )


def _sections_under(song: Song, start: float, end: float) -> list[int]:
    """The places of the sections that the song from `start` to `end` reaches into."""
    ends = [each.start_s for each in song.sections[1:]] + [song.length_s]
    return [
        place
        for place, (section, until) in enumerate(zip(song.sections, ends, strict=True))
        if section.start_s < end - EPSILON and until > start + EPSILON
    ]
