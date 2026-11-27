"""Splits one voice line in two at a word: the sound and the character timestamps of each part."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypedDict

from falkit.config import CUT_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_files import Slot, open_part, publish, require_stem, reserve
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import ProcessRunner
from falkit.media_cut import FFMPEG, FFMPEG_HEAD, PLAIN_FLAGS
from falkit.media_forms import seconds_text
from falkit.media_slice import SLICE_SLACK_SECONDS, slice_problem
from falkit.report_json import to_json
from falkit.text import clipped, quoted
from falkit.validate import is_number, require_non_negative, require_whole

LOG = logging.getLogger(__name__)

# Both parts fade 0.1 s at the cut (hand split of one 22.6 s line, one ad episode, 2026-11-20, n=1).
SPLIT_FADE_SECONDS: Final = 0.1
_CHARACTERS, _STARTS, _ENDS = (
    "characters",
    "character_start_times_seconds",
    "character_end_times_seconds",
)
_PRECISION = 4


class SplitError(FalError):
    """A line that cannot be split: its timestamps or its sound break a rule."""


class Chunk(TypedDict):
    characters: list[str]
    character_start_times_seconds: list[float]
    character_end_times_seconds: list[float]


@dataclass(frozen=True)
class Alignment:
    """The characters of a line with the second each one starts and ends at."""

    characters: tuple[str, ...]
    starts: tuple[float, ...]
    ends: tuple[float, ...]

    def document(self) -> list[Chunk]:
        """The single-chunk list shape that fal writes for a whole line."""
        return [
            {
                "characters": list(self.characters),
                "character_start_times_seconds": list(self.starts),
                "character_end_times_seconds": list(self.ends),
            }
        ]


@dataclass(frozen=True)
class Word:
    """A run of characters between spaces: where it sits in the alignment and when it is said."""

    text: str
    first: int
    last: int
    start: float
    end: float


@dataclass(frozen=True)
class SplitPlan:
    """Where a line is cut and what each part's timestamps are."""

    cut: float
    before: Word
    after: Word
    first: Alignment
    second: Alignment

    @property
    def gap(self) -> float:
        return round(self.after.start - self.before.end, _PRECISION)


def _list_field(chunk: Mapping[str, object], key: str, where: str) -> list[object]:
    value = chunk.get(key)
    if not isinstance(value, list):
        raise SplitError(f"{where} has no list named {key}, got {quoted(value)}")
    return value


def read_alignment(document: object) -> Alignment:
    """The chunks of a timestamps file as one alignment; an empty chunk is allowed."""
    chunks = [document] if isinstance(document, Mapping) else document
    if not isinstance(chunks, list) or not chunks:
        raise SplitError("the timestamps must be a chunk or a non-empty list of chunks")
    characters: list[str] = []
    starts: list[float] = []
    ends: list[float] = []
    for number, chunk in enumerate(chunks, 1):
        where = f"chunk {number} of the timestamps"
        if not isinstance(chunk, Mapping):
            raise SplitError(f"{where} must be an object, got {quoted(chunk)}")
        names = _list_field(chunk, _CHARACTERS, where)
        begins = _list_field(chunk, _STARTS, where)
        finishes = _list_field(chunk, _ENDS, where)
        if not len(names) == len(begins) == len(finishes):
            raise SplitError(
                f"{where} holds {len(names)} characters, {len(begins)} start times and "
                f"{len(finishes)} end times; the three must match"
            )
        for index, (name, begin, finish) in enumerate(zip(names, begins, finishes, strict=True)):
            if not isinstance(name, str):
                raise SplitError(f"{where}: character {index} must be text, got {quoted(name)}")
            if not (is_number(begin) and is_number(finish) and 0 <= begin <= finish):
                raise SplitError(
                    f"{where}: character {index} {quoted(name)} has times {quoted(begin)} to "
                    f"{quoted(finish)}; both must be numbers with 0 <= start <= end"
                )
            characters.append(name)
            starts.append(float(begin))
            ends.append(float(finish))
    return Alignment(tuple(characters), tuple(starts), tuple(ends))


def words_of(alignment: Alignment) -> list[Word]:
    """The words of the line, split at whitespace, with their positions and times."""
    words: list[Word] = []
    first: int | None = None
    # A closing space ends a last word that the text does not end with one.
    for index, character in enumerate([*alignment.characters, " "]):
        if character.isspace():
            if first is not None:
                last = index - 1
                text = "".join(alignment.characters[first : last + 1])
                words.append(Word(text, first, last, alignment.starts[first], alignment.ends[last]))
                first = None
        elif first is None:
            first = index
    return words


def _clipped_times(values: Sequence[float], high: float | None = None) -> tuple[float, ...]:
    top = float("inf") if high is None else high
    return tuple(round(min(max(value, 0.0), top), _PRECISION) for value in values)


def plan_split(alignment: Alignment, at_word: int) -> SplitPlan:
    """Cuts before the 1-based word `at_word`, in the middle of the pause that precedes it."""
    words = words_of(alignment)
    if len(words) < 2:
        raise SplitError(f"the line has {len(words)} word(s) and cannot be split")
    require_whole(at_word, "at_word", 2)
    if at_word > len(words):
        raise ValueError(f"at_word must be from 2 to {len(words)}, got {at_word}")
    before, after = words[at_word - 2], words[at_word - 1]
    cut = round((before.end + after.start) / 2, _PRECISION)
    end = before.last + 1
    first = Alignment(
        alignment.characters[:end],
        _clipped_times(alignment.starts[:end], cut),
        _clipped_times(alignment.ends[:end], cut),
    )
    rest = after.first
    second = Alignment(
        alignment.characters[rest:],
        _clipped_times([value - cut for value in alignment.starts[rest:]]),
        _clipped_times([value - cut for value in alignment.ends[rest:]]),
    )
    return SplitPlan(cut, before, after, first, second)


@dataclass(frozen=True)
class SplitResult:
    """The four files made, and what the person should know about the cut."""

    plan: SplitPlan
    audio: tuple[Path, Path]
    timestamps: tuple[Path, Path]
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PartWindow:
    """Which part of the line to cut: its first second (None for the head) and its length."""

    start: float | None
    length: float


def _part_args(source: Path, part: Path, window: PartWindow, fade: float) -> list[str]:
    if window.start is None:
        cut = ("-i", str(source), "-t", seconds_text(window.length))
        shape = (
            f"afade=t=out:st={max(0.0, window.length - fade):.4f}:d={min(fade, window.length):.4f}"
        )
    else:
        cut = ("-ss", seconds_text(window.start), "-i", str(source))
        shape = f"afade=t=in:st=0:d={min(fade, window.length):.4f}"
    return [
        *FFMPEG_HEAD,
        *cut,
        *("-vn", "-map", "0:a:0", "-af", shape),
        *PLAIN_FLAGS,
        *("-c:a", "pcm_s16le", "-f", "wav", str(part)),
    ]


class LineSplitter:
    """Cuts a voice line in two with ffmpeg and writes the parts beside their timestamps."""

    def __init__(self, runner: ProcessRunner, fade: float = SPLIT_FADE_SECONDS) -> None:
        self._runner = runner
        self._fade = require_non_negative(fade, "fade")

    def split(
        self, audio: Path, alignment: Alignment, at_word: int, out: Path, names: tuple[str, str]
    ) -> SplitResult:
        if not isinstance(audio, Path) or not isinstance(out, Path):
            raise ValueError(f"audio and out must be Paths, got {quoted(audio)} and {quoted(out)}")
        for name in names:
            require_stem(name)
        if names[0] == names[1]:
            raise ValueError(f"the two names must differ, got {quoted(names[0])} twice")
        plan = plan_split(alignment, at_word)
        found = inspect_file(audio, self._runner)
        problem = slice_problem(quoted(audio.name), found, plan.cut, "cut")
        if problem is not None:
            raise SplitError(problem)
        total = found.probe.duration_s or 0.0
        # Every name is checked before the first byte is written, so a taken name leaves no half.
        wav_slots = [reserve(out, name, ".wav") for name in names]
        json_slots = [reserve(out, name, ".json") for name in names]
        windows = (PartWindow(None, plan.cut), PartWindow(plan.cut, total - plan.cut))
        wavs = [
            self._cut(audio, slot, window) for slot, window in zip(wav_slots, windows, strict=True)
        ]
        for slot, part in zip(json_slots, (plan.first, plan.second), strict=True):
            _write_json(slot, part)
        LOG.info("split %s at word %d (%.3f s) into %s", audio.name, at_word, plan.cut, names)
        return SplitResult(
            plan,
            (wavs[0], wavs[1]),
            (json_slots[0].final, json_slots[1].final),
            self._notes(plan),
        )

    def _cut(self, audio: Path, slot: Slot, window: PartWindow) -> Path:
        done = self._runner.run(
            [FFMPEG, *_part_args(audio, slot.part, window, self._fade)], CUT_TIMEOUT_SECONDS
        )
        try:
            if done.returncode != 0:
                reason = clipped(done.stderr) or f"exit status {done.returncode}"
                raise SplitError(f"{slot.final.name} cannot be made: ffmpeg failed: {reason}")
            measured = inspect_file(slot.part, self._runner).probe.duration_s or 0.0
            if abs(measured - window.length) > SLICE_SLACK_SECONDS:
                raise SplitError(
                    f"{slot.final.name} came out {measured:.3f} s long, more than "
                    f"{SLICE_SLACK_SECONDS:g} s from the {window.length:.3f} s asked for"
                )
        except SplitError:
            slot.part.unlink(missing_ok=True)
            raise
        return publish(slot)

    def _notes(self, plan: SplitPlan) -> tuple[str, ...]:
        if plan.gap < 2 * self._fade:
            return (
                f"the pause between the two words is {plan.gap:.3f} s, under twice the "
                f"{self._fade:g} s fade, so the fades may touch the words",
            )
        return ()


def _write_json(slot: Slot, part: Alignment) -> None:
    with open_part(slot) as handle:
        handle.write((json.dumps(part.document(), ensure_ascii=False) + "\n").encode("utf-8"))
    publish(slot)


def split_text(result: SplitResult) -> str:
    """The words around the cut, the four files and any note."""
    plan = result.plan
    lines = [
        f"cut at {plan.cut:g} s, between {quoted(plan.before.text)} and {quoted(plan.after.text)}"
        f" (a pause of {plan.gap:g} s)",
        *(f"audio       {path}" for path in result.audio),
        *(f"timestamps  {path}" for path in result.timestamps),
        *(f"note: {note}" for note in result.notes),
    ]
    return "\n".join(lines) + "\n"


def split_document(result: SplitResult) -> str:
    plan = result.plan
    document = {
        "cut_seconds": plan.cut,
        "before": plan.before.text,
        "after": plan.after.text,
        "gap_seconds": plan.gap,
        "audio": [str(path) for path in result.audio],
        "timestamps": [str(path) for path in result.timestamps],
        "notes": list(result.notes),
    }
    return to_json(document)
