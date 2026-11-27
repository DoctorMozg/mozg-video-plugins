"""The fill needs of the audio view: voice that runs past the picture planned under it, and what
the shots that fill after it already cover."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.audio_timing import Placed, Timeline
from dramakit.export_text import seconds_of
from dramakit.package import Package
from dramakit.speech_lines import VoicedLine, voiced_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import one_line
from dramakit.tolerance import EPSILON
from dramakit.view_markdown import Column, table
from dramakit.view_pace import Pace, pace_or_reason

_NOT_A_FILL = (
    "A fill is a generated shot after the shot it follows, written with `fills`. A hold, a "
    "slow-down or a push-in of the last frame is not a fill."
)


@dataclass(frozen=True)
class _Need:
    voiced: VoicedLine
    placed: Placed
    voice_s: float
    filled_s: float

    @property
    def missing_s(self) -> float:
        return self.voice_s - self.placed.shot.planned_s - self.filled_s


def fill_needs(subject: Subject, timeline: Timeline) -> list[str]:
    """The lines whose voice outlasts the picture under them, with the seconds still missing."""
    package = subject.package
    pace = pace_or_reason(subject)
    found = [_need(package, timeline, pace, each) for each in voiced_lines(package)]
    needs = [each for each in found if each is not None and each.missing_s > EPSILON]
    body = [*table(_COLUMNS, needs), "", f"- {_NOT_A_FILL}"] if needs else ["None."]
    return [*body, *_uncounted(pace, voiced_lines(package))]


def _need(
    package: Package, timeline: Timeline, pace: Pace | Unavailable, voiced: VoicedLine
) -> _Need | None:
    placed = timeline.place(voiced.line.shot_id, None)
    voice_s = voiced.line.spoken_s
    if voice_s is None and not isinstance(pace, Unavailable):
        voice_s = pace.seconds(voiced.words)
    if placed is None or voice_s is None:
        return None
    covered = sum(
        each.fills.seconds
        for each in package.shots
        if each.fills is not None and each.fills.after == placed.shot.id
    )
    return _Need(voiced, placed, voice_s, covered)


def _uncounted(pace: Pace | Unavailable, lines: Sequence[VoicedLine]) -> list[str]:
    """A line with no written duration is counted only at the pace of the brief."""
    if isinstance(pace, Unavailable) and any(each.line.spoken_s is None for each in lines):
        return ["", f"- A line with no written duration is not counted: {one_line(str(pace))}."]
    return []


_COLUMNS: tuple[Column[_Need], ...] = (
    Column("Line", lambda need: need.voiced.line.id),
    Column("Shot", lambda need: need.placed.shot.id),
    Column("Picture", lambda need: f"{seconds_of(need.placed.shot.planned_s)} s"),
    Column("Voice", lambda need: f"{seconds_of(round(need.voice_s, 2))} s"),
    Column(
        "Filled",
        lambda need: f"{seconds_of(need.filled_s)} s" if need.filled_s else "",
        optional=True,
    ),
    Column("Missing", lambda need: f"{seconds_of(round(need.missing_s, 2))} s"),
    Column("Voiced text", lambda need: need.voiced.text),
)
