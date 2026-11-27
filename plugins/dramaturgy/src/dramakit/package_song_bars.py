"""PKG-019: with a tempo or measured downbeats given, every section of the song that is not
silent starts on a bar line.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from itertools import pairwise

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Song
from dramakit.package_song_fit import recorded_song
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# A user types the section starts by ear, so a start within this share of a bar is on the line.
BAR_SLACK = 1 / 8


@dataclass(frozen=True)
class _Line:
    """The bar line nearest a section start: its bar, counted from 1, and the slack around it."""

    bar: int
    at_s: float
    slack_s: float


class _TempoGrid:
    """Bar lines a bar of the tempo apart, from the start of the first section that plays."""

    def __init__(self, song: Song) -> None:
        if song.bpm is None:
            raise Unavailable("the brief gives no tempo and no downbeats for the song")
        bar = song.bar_s
        if bar is None:
            raise Unavailable(f"brief.song.bpm is {num(song.bpm)}, and bars need a tempo above 0")
        self._song = song
        self._bpm = song.bpm
        self._bar_s = bar
        played = [each.start_s for each in song.sections if not each.silent]
        self._origin_s = played[0] if played else 0.0

    def nearest(self, start_s: float) -> _Line | None:
        bars = (start_s - self._origin_s) / self._bar_s
        nearest = round(bars)
        # A section before the first is the order check's to tell, and has no bar to name.
        if nearest < 0:
            return None
        return _Line(nearest + 1, self._origin_s + nearest * self._bar_s, self._bar_s * BAR_SLACK)

    def basis(self, line: _Line) -> str:
        song = self._song
        return (
            f"a bar lasts {num(self._bar_s)} s at {num(self._bpm)} bpm with "
            f"{song.beats_per_bar} beats a bar, counted from {num(self._origin_s)} s"
            f"{_skipped(song)}, and a section starts within an eighth of a bar, "
            f"{num(line.slack_s)} s, of a bar line"
        )

    def fix(self, line: _Line) -> str:
        return (
            f"Start the section at {seconds(line.at_s)}, or correct brief.song.bpm and "
            "brief.song.beats_per_bar if the song has another tempo or bar."
        )


class _DownbeatGrid:
    """Bar lines on the measured downbeats, which follow a tempo that drifts."""

    def __init__(self, downbeats: tuple[float, ...], bar_s: float | None) -> None:
        gaps = [later - earlier for earlier, later in pairwise(downbeats)]
        # The bar each downbeat opens; the last closes one, and a lone one takes the tempo's.
        if gaps:
            self._bars = [*gaps, gaps[-1]]
        elif bar_s is not None:
            self._bars = [bar_s]
        else:
            raise Unavailable(
                "brief.song.downbeats_s holds one downbeat and brief.song.bpm gives no tempo, so "
                "no bar has a length"
            )
        self._downbeats = downbeats

    def nearest(self, start_s: float) -> _Line:
        beats = self._downbeats
        index = min(range(len(beats)), key=lambda at: abs(beats[at] - start_s))
        return _Line(index + 1, beats[index], self._bars[index] * BAR_SLACK)

    def basis(self, line: _Line) -> str:
        return (
            "the bar lines are the downbeats measured in brief.song.downbeats_s, and a section "
            f"starts within an eighth of its bar, {num(line.slack_s)} s, of a bar line"
        )

    def fix(self, line: _Line) -> str:
        return (
            f"Start the section at {seconds(line.at_s)}, or measure the downbeats again if they "
            "miss the bars of the song."
        )


_Grid = _TempoGrid | _DownbeatGrid


def song_bars(subject: Subject) -> list[Issue]:
    """PKG-019: each section that is not silent starts on a bar line, to within an eighth of a
    bar: a measured downbeat when the brief gives them, else a bar of the tempo counted from the
    start of the first played section. A song with neither has no bars to count.
    """
    song = recorded_song(subject)
    grid: _Grid = (
        _DownbeatGrid(song.downbeats_s, song.bar_s) if song.downbeats_s else _TempoGrid(song)
    )
    if not song.sections:
        return []
    # Padding, a pickup or the ring-out of a song file has no bar line to sit on.
    played = [(place, each) for place, each in enumerate(song.sections) if not each.silent]
    if not played:
        raise Unavailable("every section of the song is silent, so no bar is counted")
    issues: list[Issue] = []
    for position, section in played:
        line = grid.nearest(section.start_s)
        if line is None or abs(section.start_s - line.at_s) <= line.slack_s + EPSILON:
            continue
        path = f"brief.song.sections[{position}].start_s"
        issues.append(
            Issue(
                path,
                f"Section {shown(section.name)} starts at {seconds(section.start_s)}, "
                f"{seconds(abs(section.start_s - line.at_s))} from the start of bar {line.bar} "
                f"at {seconds(line.at_s)}.",
                f"{path} is {num(section.start_s)}; {grid.basis(line)}",
                FixKind.CREATIVE,
                grid.fix(line),
            )
        )
    LOG.debug("%s: %d sections off the bar lines", subject.package.package_id, len(issues))
    return issues


def _skipped(song: Song) -> str:
    """Says that silent sections are left out, when the song has any."""
    silent = sum(1 for each in song.sections if each.silent)
    return "" if silent == 0 else f" with {counted(silent, 'silent section')} left out"
