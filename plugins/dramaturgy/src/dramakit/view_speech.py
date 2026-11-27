"""The speech room: each line the script speaks, the shot that carries it and the room it has."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.package import Shot
from dramakit.package_terms import AudioContent
from dramakit.speech_room import Carriage, SpokenLine
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, one_line
from dramakit.view_markdown import Column, table
from dramakit.view_pace import LipSyncLimits, Pace, limits_or_reason, pace_or_reason

# How much of a line one cell quotes; the rest is cut and ends in three dots.
QUOTED_CHARACTERS = 40
_NO_SHOT = "none yet"
_VOICE_OVER = "voice-over"


def quoted(line: SpokenLine) -> str:
    """The speaker and the first words of the line, which is how a reader finds it in the script."""
    return f'{line.cue} "{clipped(line.text, QUOTED_CHARACTERS)}"'


@dataclass(frozen=True)
class _Row:
    line: SpokenLine
    shot: Shot | None

    @property
    def is_lip_sync(self) -> bool:
        return self.shot is not None and self.shot.audio_content is AudioContent.SPEECH_LIPSYNC

    @property
    def is_over_picture(self) -> bool:
        """Voiced over the picture: the script says so, or the shot only carries ambience."""
        if self.line.is_voice_over:
            return True
        return self.shot is not None and self.shot.audio_content is AudioContent.AMBIENCE

    @property
    def window(self) -> float | None:
        """The seconds of the shot that carries the line, when there are any to divide by."""
        return None if self.shot is None or self.shot.planned_s <= 0 else self.shot.planned_s


@dataclass(frozen=True)
class _Cells:
    """What each column shows of a row, from the pace of the voice and the limits of the clip."""

    pace: Pace
    # Why the limits are unknown, when the brief names no generator that has them.
    limits: LipSyncLimits | Unavailable

    def columns(self) -> tuple[Column[_Row], ...]:
        return (
            Column("Ref", lambda row: row.line.ref),
            Column("Line", lambda row: quoted(row.line)),
            Column("Words", lambda row: row.line.words),
            Column("Seconds, pooled / slow end", self.seconds),
            Column("Shot, window", self.carrier),
            Column("Ratio, pooled / slow end", self.ratio),
            Column("Lip-sync room", self.room),
        )

    def seconds(self, row: _Row) -> str:
        return self.pace.seconds_cell(row.line.words)

    @staticmethod
    def carrier(row: _Row) -> str:
        return _NO_SHOT if row.shot is None else f"{row.shot.id}, {row.shot.planned_s} s"

    def ratio(self, row: _Row) -> str:
        return self.pace.ratio_cell(row.line.words, row.window)

    def room(self, row: _Row) -> str:
        if row.is_lip_sync:
            if isinstance(self.limits, Unavailable) or row.window is None:
                return ""
            words = row.line.words
            return self.limits.room(words, self.pace.seconds(words), row.window)
        return _VOICE_OVER if row.is_over_picture else ""


def speech_room(subject: Subject, lines: Sequence[SpokenLine], carried: Carriage) -> list[str]:
    """The body of the speech-room section; a rate the brief cannot name is said, not guessed."""
    if not lines:
        return ["No line is spoken in the script."]
    pace = pace_or_reason(subject)
    if isinstance(pace, Unavailable):
        return [f"The speech room is not shown: {one_line(str(pace))}."]
    cells = _Cells(pace, limits_or_reason(subject))
    rows = [_Row(line, carried.shot_of.get(line.ref)) for line in lines]
    return [*table(cells.columns(), rows), "", *(f"- {note}" for note in _notes(cells, rows))]


def _notes(cells: _Cells, rows: Sequence[_Row]) -> list[str]:
    notes = [cells.pace.sentence(), "The ratio is the seconds over the window; one or less fits."]
    if any(row.is_lip_sync for row in rows):
        if isinstance(cells.limits, Unavailable):
            notes.append(f"The lip-sync room is not shown: {one_line(str(cells.limits))}.")
        else:
            notes.append(cells.limits.sentence())
    if any(row.shot is None for row in rows):
        notes.append(
            f"No shot carries the lines marked `{_NO_SHOT}`: a lip-sync shot names its line in "
            "`speech_ref`, and a voice-over line is carried by the shot of the narration that "
            "holds its words."
        )
    return notes
