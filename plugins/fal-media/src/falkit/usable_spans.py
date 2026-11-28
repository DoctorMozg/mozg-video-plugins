"""The stretches of a take that may be cut into the film: by the scan, the judge, or the user."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal, TypeGuard, get_args

from falkit.journal_rows import Row
from falkit.judge_scan import EventKind
from falkit.judge_take_scan import TakeScan
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

UsableSource = Literal["scan", "judge", "measure", "kept", "agent", "user"]
USABLE_SOURCES: tuple[str, ...] = get_args(UsableSource)
# The field of a verdict row that holds the stretches the user chose.
USABLE_FIELD = "usable"
# Where the stretches of a verdict came from; a row without it holds the user's own stretch.
USABLE_SOURCE_FIELD = "usable_source"
# The events that spoil the frames they cover; an impact onset is a moment of the action.
SPOILING: tuple[EventKind, ...] = ("cut", "flash", "black", "freeze", "bad_start")
_DIGITS = 3


@dataclass(frozen=True)
class UsableSpan:
    """From `from_s` to `to_s`, in seconds from the first frame of the file."""

    from_s: float
    to_s: float
    source: UsableSource

    def __post_init__(self) -> None:
        check_span(self.from_s, self.to_s)
        if self.source not in USABLE_SOURCES:
            raise ValueError(
                f"source must be one of {', '.join(USABLE_SOURCES)}, got {quoted(self.source)}"
            )

    def as_document(self) -> dict[str, object]:
        return {
            "from_s": round(self.from_s, _DIGITS),
            "to_s": round(self.to_s, _DIGITS),
            "source": self.source,
        }


def check_span(from_s: object, to_s: object) -> tuple[float, float]:
    """Seconds 0 or more, the end after the start; refused with both values named otherwise."""
    if not (is_number(from_s) and is_number(to_s)):
        raise ValueError(
            f"a span is two numbers of seconds, got {quoted(from_s)} to {quoted(to_s)}"
        )
    if from_s < 0 or to_s <= from_s:
        raise ValueError(
            f"a span starts at 0 s or later and ends after it starts, "
            f"got {from_s:g} s to {to_s:g} s"
        )
    return float(from_s), float(to_s)


@dataclass(frozen=True)
class PlacedFault:
    """A fault the judge placed in the take, from the first cell it shows in to the last.

    `from_s` None is a fault the judge could not place, so it may lie anywhere in the take.
    """

    from_s: float | None
    to_s: float | None = None


def _clear(
    length: float, spoiled: Sequence[tuple[float, float]], source: UsableSource
) -> tuple[UsableSpan, ...]:
    """What is left of the take between the spoiled stretches; a stretch of no length splits it."""
    found: list[UsableSpan] = []
    start = 0.0
    for begin, end in sorted(spoiled):
        if min(begin, length) > start:
            found.append(UsableSpan(start, min(begin, length), source))
        start = max(start, end)
    if length > start:
        found.append(UsableSpan(start, length, source))
    return tuple(found)


def _frame_end(scan: TakeScan, frame: int) -> float:
    """Where the frame counted from 1 stops showing: the next frame, or the end of the take."""
    return scan.times[frame] if frame < len(scan.times) else scan.duration_s


def scan_spans(scan: TakeScan, voice_pinned: bool = False) -> tuple[UsableSpan, ...]:
    """The stretches between the events the scan found; a cut splits the take where it falls.

    A take pinned to a voice speaks from 0 s, so its settling first frames are kept: cutting them
    would cut the first word.
    """
    spoiled: list[tuple[float, float]] = []
    spoiling = tuple(kind for kind in SPOILING if not (voice_pinned and kind == "bad_start"))
    for event in scan.events_of(*spoiling):
        if event.kind == "cut":
            # The cut lies between its two frames, so the shot after it starts with the second.
            spoiled.append((event.to_s, event.to_s))
        else:
            spoiled.append((event.from_s, _frame_end(scan, event.to_frame)))
    found = _clear(scan.duration_s, spoiled, "scan")
    LOG.debug("%d usable stretch(es) between %d scan event(s)", len(found), len(spoiled))
    return found


def judge_spans(
    scan: TakeScan, faults: Sequence[PlacedFault], margin_s: float
) -> tuple[UsableSpan, ...]:
    """The stretches clear of every fault the judge placed, widened by `margin_s` on each side.

    The margin is the step between the cells: the fault was not seen in the cells either side,
    and the frames between them were not looked at. A fault with no place leaves nothing usable.
    """
    if not is_number(margin_s) or margin_s < 0:
        raise ValueError(f"margin_s must be seconds, 0 or more, got {quoted(margin_s)}")
    placed = [(fault.from_s, fault.to_s) for fault in faults if fault.from_s is not None]
    if len(placed) < len(faults):
        return ()
    spoiled = [
        (max(0.0, first - margin_s), (first if last is None else last) + margin_s)
        for first, last in placed
    ]
    return _clear(scan.duration_s, spoiled, "judge")


def parse_span(text: str) -> tuple[float, float]:
    """`FROM-TO` in seconds, such as `2.5-4`, as `falkit review --use` takes it."""
    start, _, end = text.strip().partition("-")
    try:
        bounds = (float(start), float(end))
    except ValueError as error:
        raise ValueError(
            f"a usable stretch is FROM-TO in seconds of the file, such as 2.5-4, got {quoted(text)}"
        ) from error
    return check_span(*bounds)


def check_chosen(spans: Sequence[tuple[float, float]], length_s: float | None, name: str) -> None:
    """Refuses stretches of a file with no length, past its end, or overlapping each other."""
    if length_s is None:
        raise ValueError(
            f"the ledger holds no length for {name}, so a stretch of it cannot be kept: "
            "--use is for a fetched take"
        )
    ordered = sorted(spans)
    past = [f"{start:g}-{end:g}" for start, end in ordered if end > length_s]
    if past:
        raise ValueError(f"{', '.join(past)} runs past the end of {name}, at {length_s:g} s")
    for (first, end), (start, last) in pairwise(ordered):
        if start < end:
            raise ValueError(
                f"the stretches {first:g}-{end:g} and {start:g}-{last:g} overlap: give them as one"
            )


def _is_source(value: object) -> TypeGuard[UsableSource]:
    return value in USABLE_SOURCES


def user_spans(rows: Sequence[Row], sha256: str) -> tuple[UsableSpan, ...] | None:
    """The stretches the user's latest verdict on these bytes chose; None where it chose none."""
    return _spans_by(rows, sha256, "user")


def chosen_spans(rows: Sequence[Row], sha256: str) -> tuple[UsableSpan, ...] | None:
    """The user's stretches; where the user chose none, those of the agent's latest pass."""
    found = user_spans(rows, sha256)
    return found if found is not None else _spans_by(rows, sha256, "agent")


def _spans_by(rows: Sequence[Row], sha256: str, by: str) -> tuple[UsableSpan, ...] | None:
    verdicts = [
        row
        for row in rows
        if row.kind == "verdict"
        and row.fields.get("file_sha256") == sha256
        and row.text("by") == by
    ]
    if not verdicts:
        return None
    latest = max(verdicts, key=lambda row: row.t).fields
    chosen = latest.get(USABLE_FIELD)
    if not isinstance(chosen, list):
        return None
    source = latest.get(USABLE_SOURCE_FIELD, "user")
    if not _is_source(source):
        raise ValueError(f"{USABLE_SOURCE_FIELD} must be one of {USABLE_SOURCES}, got {source!r}")
    spans = [each for each in chosen if isinstance(each, Mapping)]
    return tuple(
        UsableSpan(*check_span(each.get("from_s"), each.get("to_s")), source) for each in spans
    )
