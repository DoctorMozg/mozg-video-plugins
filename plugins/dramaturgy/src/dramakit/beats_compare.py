"""The beats of two packages set against each other, matched by id."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dramakit.errors import PackageError
from dramakit.export_text import seconds_of
from dramakit.package import Beat, Package
from dramakit.text import counted, one_line, shown
from dramakit.view import INDENT

TIMING_FIELDS = frozenset({"id", "start_s", "end_s"})
# The other fields of a beat come from the model, so a field the contract adds is compared too.
OTHER_FIELDS = tuple(
    field.name for field in dataclasses.fields(Beat) if field.name not in TIMING_FIELDS
)

# A phrase of a text field is cut to this many characters in the lines of text; JSON has it all.
_PHRASE = 60


@dataclass(frozen=True)
class Shift:
    """A number of seconds before and after."""

    before: float
    after: float

    @property
    def delta(self) -> float:
        return seconds_of(self.after - self.before)

    def as_dict(self) -> dict[str, object]:
        return {
            "before": seconds_of(self.before),
            "after": seconds_of(self.after),
            "delta": self.delta,
        }


@dataclass(frozen=True)
class BeatChange:
    """One beat id that both packages hold, with what differs between its two beats."""

    id: str
    start: Shift
    end: Shift
    # The other fields that differ, as the old value and the new one.
    fields: Mapping[str, tuple[object, object]]

    @property
    def length(self) -> Shift:
        return Shift(self.end.before - self.start.before, self.end.after - self.start.after)

    @property
    def moved(self) -> bool:
        return self.start.delta != 0 or self.end.delta != 0

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "start_s": self.start.as_dict(),
            "end_s": self.end.as_dict(),
            "length_s": self.length.as_dict(),
            "fields": {
                name: {"before": _plain(before), "after": _plain(after)}
                for name, (before, after) in self.fields.items()
            },
        }


@dataclass(frozen=True)
class Side:
    """What is said of one of the two packages."""

    file: str
    package_id: str
    runtime_s: float
    beats: int

    def as_dict(self) -> dict[str, object]:
        return {
            "file": self.file,
            "package_id": self.package_id,
            "runtime_s": seconds_of(self.runtime_s),
            "beats": self.beats,
        }


@dataclass(frozen=True)
class BeatsDiff:
    old: Side
    new: Side
    added: tuple[Beat, ...]
    removed: tuple[Beat, ...]
    changed: tuple[BeatChange, ...]
    unchanged: int

    @property
    def identical(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def text(self) -> str:
        lines = [self._heading(), self._tally()]
        lines += [f"added {_described(beat)}" for beat in self.added]
        lines += [f"removed {_described(beat)}" for beat in self.removed]
        for change in self.changed:
            lines += _change_lines(change)
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        return {
            "old": self.old.as_dict(),
            "new": self.new.as_dict(),
            "identical": self.identical,
            "added": [_beat_dict(beat) for beat in self.added],
            "removed": [_beat_dict(beat) for beat in self.removed],
            "changed": [change.as_dict() for change in self.changed],
            "unchanged": self.unchanged,
        }

    def _heading(self) -> str:
        old, new = self.old, self.new
        runtime = f"{seconds_of(old.runtime_s)} s"
        if old.runtime_s != new.runtime_s:
            runtime += f" -> {seconds_of(new.runtime_s)} s"
        return (
            f"{counted(old.beats, 'beat')} in {one_line(old.package_id)}, "
            f"{counted(new.beats, 'beat')} in {one_line(new.package_id)}; runtime {runtime}"
        )

    def _tally(self) -> str:
        if self.identical:
            return f"no difference: all {self.unchanged} beats match field by field"
        return (
            f"{len(self.added)} added, {len(self.removed)} removed, "
            f"{len(self.changed)} changed, {self.unchanged} unchanged"
        )


def compare_packages(old: Package, new: Package, files: tuple[str, str]) -> BeatsDiff:
    """The beats of `new` against those of `old`; `files` name the two for the refusals."""
    old_beats = _by_id(old.script.beats, files[0])
    new_beats = _by_id(new.script.beats, files[1])
    changed = tuple(
        change
        for beat_id, beat in new_beats.items()
        if beat_id in old_beats and (change := _changed(old_beats[beat_id], beat)) is not None
    )
    return BeatsDiff(
        old=_side(old, files[0]),
        new=_side(new, files[1]),
        added=tuple(beat for beat_id, beat in new_beats.items() if beat_id not in old_beats),
        removed=tuple(beat for beat_id, beat in old_beats.items() if beat_id not in new_beats),
        changed=changed,
        unchanged=len(new_beats.keys() & old_beats.keys()) - len(changed),
    )


def _side(package: Package, file: str) -> Side:
    return Side(file, package.package_id, package.brief.runtime_s, len(package.script.beats))


def _by_id(beats: Sequence[Beat], file: str) -> dict[str, Beat]:
    found: dict[str, Beat] = {}
    for beat in beats:
        if beat.id in found:
            raise PackageError(
                f"{file}: the beat id {shown(beat.id)} is on two beats, "
                "and the beats of two packages are matched by id"
            )
        found[beat.id] = beat
    return found


def _changed(before: Beat, after: Beat) -> BeatChange | None:
    start = Shift(before.start_s, after.start_s)
    end = Shift(before.end_s, after.end_s)
    fields = {
        name: (getattr(before, name), getattr(after, name))
        for name in OTHER_FIELDS
        if getattr(before, name) != getattr(after, name)
    }
    change = BeatChange(before.id, start, end, fields)
    return change if change.moved or fields else None


def _described(beat: Beat) -> str:
    length = seconds_of(beat.end_s - beat.start_s)
    line = f"{one_line(beat.id)}: {_span(beat)} ({length} s)"
    return f"{line}, function {one_line(beat.function)}" if beat.function else line


def _span(beat: Beat) -> str:
    return f"{seconds_of(beat.start_s)}-{seconds_of(beat.end_s)} s"


def _change_lines(change: BeatChange) -> list[str]:
    if change.moved:
        start, end, length = change.start, change.end, change.length
        head = (
            f"changed {one_line(change.id)}: {_edges(start.before, end.before)} -> "
            f"{_edges(start.after, end.after)} (start {_signed(start.delta)}, "
            f"end {_signed(end.delta)}, length {_signed(length.delta)})"
        )
    else:
        edges = _edges(change.start.before, change.end.before)
        head = f"changed {one_line(change.id)}: {edges}, same times"
    return [
        head,
        *(
            f"{INDENT}{name}: {_phrase(before)} -> {_phrase(after)}"
            for name, (before, after) in change.fields.items()
        ),
    ]


def _edges(start_s: float, end_s: float) -> str:
    return f"{seconds_of(start_s)}-{seconds_of(end_s)} s"


def _signed(delta: float) -> str:
    return "0 s" if delta == 0 else f"{delta:+g} s"


def _phrase(value: object) -> str:
    if value is None or value == ():
        return "none"
    if isinstance(value, tuple):
        return ", ".join(one_line(str(each)) for each in value)
    return shown(value, _PHRASE) if isinstance(value, str) else str(value)


def _plain(value: object) -> object:
    return list(value) if isinstance(value, tuple) else value


def _beat_dict(beat: Beat) -> dict[str, object]:
    held = {
        field.name: _plain(getattr(beat, field.name))
        for field in dataclasses.fields(Beat)
        if getattr(beat, field.name) not in (None, ())
    }
    held["start_s"] = seconds_of(beat.start_s)
    held["end_s"] = seconds_of(beat.end_s)
    held["length_s"] = seconds_of(beat.end_s - beat.start_s)
    return held
