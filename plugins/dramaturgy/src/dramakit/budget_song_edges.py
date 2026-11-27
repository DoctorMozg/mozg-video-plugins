"""TIM-017: the beats of a music video change on the start of each section of its song."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Beat, SongSection
from dramakit.package_song_fit import MUSIC_VIDEO, recorded_song
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.tolerance import EPSILON, same_second

LOG = logging.getLogger(__name__)


class Placed(NamedTuple):
    """A section of the song and its place in the list of sections."""

    place: int
    section: SongSection

    @property
    def path(self) -> str:
        return f"brief.song.sections[{self.place}].start_s"


class Crossing(NamedTuple):
    """The beat that runs across the start of a section, and its place in the script map."""

    position: int
    beat: Beat


def song_section_edges(subject: Subject) -> list[Issue]:
    """TIM-017: a section of the song that no beat edge lands on. The story of a music video is
    cut to the sections, so a section begins where one beat ends and the next one starts.
    """
    if subject.brief.family != MUSIC_VIDEO:
        raise Unavailable("the brief is not for a music video, so no beat is cut to song sections")
    song = recorded_song(subject)
    if not song.sections:
        raise Unavailable("the song records no sections, so no beat edge has a start to land on")
    beats = subject.package.script.beats
    if not beats:
        raise Unavailable("the script map lists no beat, so no edge can land on a section start")
    runtime = subject.brief.runtime_s
    inside = [
        Placed(place, each)
        for place, each in enumerate(song.sections)
        if _begins_inside(each, runtime)
    ]
    if not inside:
        raise Unavailable("no section of the song begins inside the piece after its first second")
    missed = [placed for placed in inside if not _on_an_edge(placed.section, beats)]
    if missed:
        LOG.info(
            "%s: %d of %d song sections begin off every beat edge",
            subject.package.package_id,
            len(missed),
            len(inside),
        )
    return [_issue(placed, _crossing(beats, placed.section)) for placed in missed]


def _begins_inside(section: SongSection, runtime: float) -> bool:
    """A section at second zero is the start of the piece, and one at the end plays no part."""
    return EPSILON < section.start_s < runtime - EPSILON


def _on_an_edge(section: SongSection, beats: Sequence[Beat]) -> bool:
    return any(
        same_second(section.start_s, edge) for beat in beats for edge in (beat.start_s, beat.end_s)
    )


def _crossing(beats: Sequence[Beat], section: SongSection) -> Crossing | None:
    """The first beat that runs across the start of the section; none over a gap in the beats."""
    return next(
        (
            Crossing(position, beat)
            for position, beat in enumerate(beats)
            if beat.start_s < section.start_s < beat.end_s
        ),
        None,
    )


def _issue(placed: Placed, crossing: Crossing | None) -> Issue:
    name, start = shown(placed.section.name), seconds(placed.section.start_s)
    return Issue(
        placed.path,
        f"The song section {name} starts at {start}, and no beat starts or ends there"
        f"{_inside(crossing)}.",
        f"{placed.path} is {num(placed.section.start_s)}; {_beats_read(crossing)}",
        FixKind.CREATIVE,
        f"End a beat at {start}, the start of the section {name}, and start the next one there: "
        "cut the beat that holds that second in two, or move its edge. If the cut is meant to "
        "fall off the start of the section, waive this with that reason.",
    )


def _inside(crossing: Crossing | None) -> str:
    if crossing is None:
        return ""
    beat = crossing.beat
    span = f"from {seconds(beat.start_s)} to {seconds(beat.end_s)}"
    return f"; it falls inside beat {shown(beat.id)}, {span}"


def _beats_read(crossing: Crossing | None) -> str:
    none_matches = "no script.beats[] start_s or end_s is the same second"
    if crossing is None:
        return none_matches
    beat = crossing.beat
    return (
        f"script.beats[{crossing.position}] runs from {num(beat.start_s)} to {num(beat.end_s)}, "
        f"and {none_matches}"
    )
