"""The voiced lines of the audio view: each one against its shot, the script and the generator."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.audio_timing import Placed, Timeline
from dramakit.export_text import seconds_of
from dramakit.package import Package
from dramakit.speech_lines import VoicedLine, voiced_lines
from dramakit.speech_room import SpokenLine
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, one_line
from dramakit.view_markdown import Column, table
from dramakit.view_pace import LipSyncLimits, Pace, limits_or_reason, pace_or_reason

_NOT_IN_SCRIPT = "NOT IN SCRIPT"


@dataclass(frozen=True)
class _Row:
    voiced: VoicedLine
    placed: Placed | None
    in_script: bool

    @property
    def window(self) -> float | None:
        """The seconds of the shot the line sits on, when there are any to divide by."""
        if self.placed is None or self.placed.shot.planned_s <= 0:
            return None
        return self.placed.shot.planned_s


@dataclass(frozen=True)
class _Cells:
    """What each column shows of a row; a rate or limit the brief cannot name blanks its cells."""

    pace: Pace | Unavailable
    limits: LipSyncLimits | Unavailable

    def columns(self) -> tuple[Column[_Row], ...]:
        return (
            Column("Line", lambda row: row.voiced.line.id),
            Column("Shot", lambda row: row.voiced.line.shot_id),
            Column("Speaker", lambda row: row.voiced.line.speaker_ref, optional=True),
            Column("Mode", lambda row: row.voiced.line.delivery_mode.value),
            Column("Words", lambda row: row.voiced.words),
            Column("Seconds, pooled / slow end", self.seconds, optional=True),
            Column("Written", lambda row: row.voiced.line.est_duration_s, optional=True),
            Column("Window", self.window, optional=True),
            Column("Ratio, pooled / slow end", self.ratio, optional=True),
            Column("In script", lambda row: "yes" if row.in_script else _NOT_IN_SCRIPT),
            Column("Lip-sync room", self.room, optional=True),
            Column("Voiced text", lambda row: row.voiced.text),
        )

    def seconds(self, row: _Row) -> str:
        return (
            "" if isinstance(self.pace, Unavailable) else self.pace.seconds_cell(row.voiced.words)
        )

    @staticmethod
    def window(row: _Row) -> str:
        return "" if row.window is None else f"{row.window} s"

    def ratio(self, row: _Row) -> str:
        if isinstance(self.pace, Unavailable):
            return ""
        return self.pace.ratio_cell(row.voiced.words, row.window)

    def room(self, row: _Row) -> str:
        if not row.voiced.is_lip_sync or row.window is None:
            return ""
        if isinstance(self.pace, Unavailable) or isinstance(self.limits, Unavailable):
            return ""
        words = row.voiced.words
        return self.limits.room(words, self.pace.seconds(words), row.window)


def voiced_section(subject: Subject, timeline: Timeline, spoken: Sequence[SpokenLine]) -> list[str]:
    """The body of the voiced-lines section: the table, then what to read it with."""
    voiced = voiced_lines(subject.package)
    if not voiced:
        return ["None."]
    cells = _Cells(pace_or_reason(subject), limits_or_reason(subject))
    rows = [
        _Row(
            each,
            timeline.place(each.line.shot_id, None),
            any(line.says(each.line.text) for line in spoken),
        )
        for each in voiced
    ]
    notes = _notes(cells, rows, subject.package)
    return [*table(cells.columns(), rows), "", *(f"- {note}" for note in notes)]


def _notes(cells: _Cells, rows: Sequence[_Row], package: Package) -> list[str]:
    notes: list[str] = []
    if isinstance(cells.pace, Unavailable):
        notes.append(f"The seconds and ratios are not shown: {one_line(str(cells.pace))}.")
    else:
        notes.extend([_totals(cells.pace, rows, package), cells.pace.sentence()])
    if any(row.voiced.is_lip_sync for row in rows):
        if isinstance(cells.limits, Unavailable):
            notes.append(f"The lip-sync room is not shown: {one_line(str(cells.limits))}.")
        else:
            notes.append(cells.limits.sentence())
    return notes


def _totals(pace: Pace, rows: Sequence[_Row], package: Package) -> str:
    """The words and seconds of all the voice, and the line that fills its shot the most."""
    words = sum(row.voiced.words for row in rows)
    runtime = seconds_of(package.brief.runtime_s)
    totals = (
        f"{counted(words, 'spoken word')} = {pace.seconds(words):.1f} s of voice in {runtime} s"
    )
    ratios = [
        (pace.ratio(row.voiced.words, row.window), row.voiced.line.id)
        for row in rows
        if row.window is not None
    ]
    if not ratios:
        return f"{totals}."
    tightest, line_id = max(ratios)
    above = sum(1 for ratio, _ in ratios if ratio > 1)
    return (
        f"{totals}; tightest ratio {tightest:.2f} on {line_id}; {counted(above, 'line')} above 1."
    )
