"""What A1 holds when inserts play their own sound or a take is muted: the sound of the pictures,
cut where it must and placed apart where it is switched off.

An insert that is `own` replaces the sound under it for its whole span. Build and audit both read
the pieces from here, so they cannot disagree about what the timeline should hold.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import InsertPlacement

LOG = logging.getLogger(__name__)

Span = tuple[int, int]


@dataclass(frozen=True)
class SoundPiece:
    """An audio-only item for A1, in plan frames: part of a picture's sound, or an insert's own.
    A muted piece is placed switched off, so that it can be turned up by hand."""

    owner: str
    media_key: str
    start_frame: int
    source_in: int
    source_out: int
    muted: bool = False

    @property
    def frames(self) -> int:
        return self.source_out - self.source_in

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True)
class PictureSound:
    """`split` are the shots whose picture goes on V1 alone, their sound being in `pieces`."""

    split: frozenset[str]
    pieces: tuple[SoundPiece, ...]


def _remaining(start: int, end: int, cuts: Sequence[Span]) -> list[Span]:
    """The stretches of [start, end) that no cut covers, in order."""
    kept: list[Span] = []
    cursor = start
    for cut_start, cut_end in sorted(cuts):
        if cut_end <= cursor or cut_start >= end:
            continue
        if cut_start > cursor:
            kept.append((cursor, cut_start))
        cursor = max(cursor, cut_end)
    if cursor < end:
        kept.append((cursor, end))
    return kept


def _span(insert: InsertPlacement) -> Span:
    return insert.start_frame, insert.end_frame


def picture_sound(plan: ConformPlan) -> PictureSound:
    """Where the sound of the pictures is cut or muted, and the audio-only pieces that leaves.

    A picture with no sound file is never split. Of two overlapping `own` inserts the one on the
    higher track wins the overlap, as its picture does. A muted picture is split even when whole:
    its sound has to be an item of its own to be switched off.
    """
    owning = [insert for insert in plan.inserts if insert.sound == "own"]
    has_sound = {item.key for item in plan.media if item.has_audio}
    cuts = [_span(insert) for insert in owning]
    split: set[str] = set()
    pieces: list[SoundPiece] = []
    for segment in plan.segments:
        first, last = segment.source_in, segment.source_out
        if segment.kind != "shot" or segment.media_key not in has_sound:
            continue
        if first is None or last is None or segment.media_key is None:
            continue
        kept = _remaining(segment.start_frame, segment.end_frame, cuts)
        if kept == [(segment.start_frame, segment.end_frame)] and not segment.muted:
            continue
        split.add(segment.shot_id)
        pieces += [
            SoundPiece(
                segment.shot_id,
                segment.media_key,
                begin,
                first + begin - segment.start_frame,
                first + finish - segment.start_frame,
                muted=segment.muted is True,
            )
            for begin, finish in kept
        ]
    for insert in plan.inserts:
        if insert.sound != "own" or insert.sound_track is None:
            continue
        above = [_span(other) for other in owning if other.track > insert.track]
        pieces += [
            SoundPiece(
                insert.shot_id,
                insert.media_key,
                begin,
                insert.source_in + begin - insert.start_frame,
                insert.source_in + finish - insert.start_frame,
            )
            for begin, finish in _remaining(insert.start_frame, insert.end_frame, above)
        ]
    muted = sum(piece.muted for piece in pieces)
    LOG.info(
        "a1 sound: %d picture(s) split, %d audio-only piece(s), %d of them muted",
        len(split),
        len(pieces),
        muted,
    )
    return PictureSound(
        frozenset(split), tuple(sorted(pieces, key=lambda piece: piece.start_frame))
    )
