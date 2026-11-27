"""Where a stem sounds: the one rule the conform, prepare's planned layout and the render's sound
windows share, counted in frames by the first two and in seconds by the render."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

N = TypeVar("N", int, float)


@dataclass(frozen=True)
class Sounding(Generic[N]):
    """A stem's sound on the timeline, `length` from `start`, its file read from `source_in`; a
    length of 0 is a stem that starts at or past the end it is cut at. The flags say what cut it."""

    start: N
    length: N
    source_in: N
    cut_to_file: bool = False
    cut_at_end: bool = False

    @property
    def end(self) -> N:
        return self.start + self.length


def sounding(place: N, asked: N | None, held: N, end: N | None, *, lead: N = 0) -> Sounding[N]:
    """From `lead` before `place`, the `asked` length (duration_s) or all its file holds
    (`held`), never past the file, and cut at `end` (the end of the pictures; None cuts nowhere).
    A start before frame 0 is cut there, and the file plays from that much later (a J cut)."""
    if held < 0 or lead < 0 or (asked is not None and asked < 0):
        raise ValueError(f"a stem's lengths and lead cannot be negative: {asked}, {held}, {lead}")
    early = place - lead
    # Only the lead is cut at frame 0; a place before it is the caller's to refuse.
    skipped = min(lead, -early) if early < 0 else 0
    start = early + skipped
    wanted = held if asked is None else min(asked, held)
    cut_to_file = asked is not None and asked > held
    length = max(wanted - skipped, 0)
    if end is None or start + length <= end:
        return Sounding(start, length, skipped, cut_to_file)
    if start >= end:
        return Sounding(start, 0, skipped, cut_to_file)
    return Sounding(start, end - start, skipped, cut_to_file, cut_at_end=True)


def scene_runs(main_line: Iterable[tuple[str, N, N]], scenes: Collection[str]) -> list[tuple[N, N]]:
    """Where the main line, (scene, start, end) in play order, plays `scenes`: one (start, end)
    for each run of shots in a row from them."""
    runs: list[tuple[N, N]] = []
    inside = False
    for scene, start, end in main_line:
        if scene not in scenes:
            inside = False
        elif inside:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))
            inside = True
    return runs


def bed_pieces(
    runs: Sequence[tuple[N, N]], asked: N | None, held: N, end: N | None, *, lead: N, tail: N
) -> list[Sounding[N]]:
    """A bed laid once for each run of its scenes, from `lead` before it to `tail` after it, each
    piece reading on in the file where the one before stopped; runs whose lead and tail meet are
    one piece. A piece the file no longer reaches has a length of 0."""
    if tail < 0:
        raise ValueError(f"a stem's tail cannot be negative: {tail}")
    joined: list[tuple[N, N]] = []
    for first, last in runs:
        if joined and first - lead <= joined[-1][1] + tail:
            joined[-1] = (joined[-1][0], last)
        else:
            joined.append((first, last))
    budget = held if asked is None else min(asked, held)
    pieces: list[Sounding[N]] = []
    for first, last in joined:
        read = pieces[-1].source_in + pieces[-1].length if pieces else None
        left = budget if read is None else max(budget - read, 0)
        found = sounding(first, last - first + lead + tail, left, end, lead=lead)
        offset = found.source_in if read is None else read + found.source_in
        pieces.append(
            Sounding(found.start, found.length, offset, found.cut_to_file, found.cut_at_end)
        )
    return pieces


def through_file(
    pieces: Sequence[Sounding[N]], windows: Iterable[tuple[N, N]]
) -> tuple[tuple[N, N], ...]:
    """Timeline windows as frames of the file a stem plays in `pieces`, counted from where its
    first piece starts, so a stem laid in one piece keeps them as they are; a window between
    pieces plays no part of the file."""
    if not pieces:
        return ()
    base = pieces[0].start - pieces[0].source_in
    first_piece, last_piece = pieces[0], pieces[-1]
    found: set[tuple[N, N]] = set()
    for start, stop in windows:
        under = [piece for piece in pieces if start < piece.end and piece.start < stop]
        if not under:
            continue
        head, foot = under[0], under[-1]
        # The file runs on past the outer ends of the stem, so a window there is kept whole.
        begin = start if head is first_piece else max(start, head.start)
        finish = stop if foot is last_piece else min(stop, foot.end)
        found.add(
            (
                base + head.source_in + begin - head.start,
                base + foot.source_in + finish - foot.start,
            )
        )
    return tuple(sorted(found))
