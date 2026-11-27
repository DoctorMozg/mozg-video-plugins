"""Gives spans of the timeline the fewest lanes; a span that starts where another ends shares it."""

from __future__ import annotations

from collections.abc import Sequence


def first_fit_lanes(spans: Sequence[tuple[int, int]]) -> tuple[list[int], int]:
    """A lane for each (start, end) span, in the order of `spans`, and how many lanes there are.

    Spans are taken by start, a tie going to the one listed first, and each takes the lowest
    lane that is free by then.
    """
    ends: list[int] = []
    lanes = [0] * len(spans)
    for position in sorted(range(len(spans)), key=lambda number: (spans[number][0], number)):
        start, end = spans[position]
        lane = next((number for number, busy in enumerate(ends) if busy <= start), len(ends))
        if lane == len(ends):
            ends.append(end)
        else:
            ends[lane] = end
        lanes[position] = lane
    return lanes, len(ends)
