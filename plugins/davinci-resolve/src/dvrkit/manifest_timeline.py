"""Where the shots of a manifest lie on the timeline, in seconds: the main line and its inserts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ShotTiming:
    """What placing a shot reads from the manifest; `at_s` counts only for an insert."""

    shot_id: str
    order: float
    planned_s: float
    insert_over: str | None = None
    at_s: float = 0.0


@dataclass(frozen=True)
class Span:
    start_s: float
    end_s: float


@dataclass(frozen=True)
class Placement:
    """`spans` follow the list of timings; an insert with no usable anchor has None."""

    spans: tuple[Span | None, ...]
    length_s: float


def place(timings: Sequence[ShotTiming]) -> Placement:
    """The shots that are not inserts follow each other by order; an insert starts `at_s` after
    its anchor and adds no time. The length is that of the main line alone."""
    first: dict[str, int] = {}
    for index, timing in enumerate(timings):
        first.setdefault(timing.shot_id, index)
    spans: list[Span | None] = [None] * len(timings)
    clock = 0.0
    main = [index for index, timing in enumerate(timings) if timing.insert_over is None]
    for index in sorted(main, key=lambda index: (timings[index].order, index)):
        end = clock + timings[index].planned_s
        spans[index] = Span(clock, end)
        clock = end
    for index, timing in enumerate(timings):
        if timing.insert_over is None:
            continue
        anchor = first.get(timing.insert_over)
        # A missing anchor and an anchor that is an insert are findings of their own.
        if anchor is None or timings[anchor].insert_over is not None:
            continue
        start = spans[anchor]
        if start is not None:
            begin = start.start_s + timing.at_s
            spans[index] = Span(begin, begin + timing.planned_s)
    return Placement(tuple(spans), clock)
