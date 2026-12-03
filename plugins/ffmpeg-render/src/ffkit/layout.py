"""Where the shots, inserts and stems of a manifest lie when every file plays as planned, counted
in frames of the manifest's whole rate. Ported from dvrkit's planned layout and stem rules, which
the Resolve route uses; the rules are the contract's, so the two routes place the same sound."""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from ffkit.manifest import USABLE_STATUSES, Manifest, Shot, Stem, TakeSound
from ffkit.timecode import exact_rate, frames_at, seconds_to_frames

LOG = logging.getLogger(__name__)

# Inserts that lower the stems under them for their span.
DUCKING_SOUNDS = ("own", "duck")


@dataclass(frozen=True)
class Span:
    """Frames from `start` up to, not including, `end`."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if not 0 <= self.start < self.end:
            raise ValueError(f"a span runs forward from frame 0, got {self.start} to {self.end}")

    @property
    def frames(self) -> int:
        return self.end - self.start

    def overlaps(self, other: Span) -> bool:
        return self.start < other.end and other.start < self.end


def stated_range(shot: Shot, fps: int) -> tuple[int, int] | None:
    """The frames of its file a shot names: a footage range, or the window of a take."""
    if shot.origin == "footage" and shot.source_frames is not None:
        return shot.source_frames
    seconds = shot.source_seconds if shot.origin in ("footage", "generated") else None
    if seconds is None:
        return None
    return seconds_to_frames(seconds[0], fps), seconds_to_frames(seconds[1], fps)


def planned_frames(shot: Shot, fps: int, rate: Fraction) -> int:
    """How long a shot plays: the range it names, else its planned length."""
    stated = stated_range(shot, fps)
    if stated is not None and stated[1] > stated[0]:
        return stated[1] - stated[0]
    if shot.origin == "generated" and shot.generation_provider == "animation" and stated is None:
        # Animkit writes the encoded duration of a whole take at the project's exact rate.
        return frames_at(shot.planned_s, rate)
    return frames_at(shot.planned_s, fps)


def own_sound_muted(shot: Shot, take_sound: TakeSound) -> bool:
    """Whether the take-sound rule switches the own sound of a main-line shot off."""
    if shot.origin == "footage":
        return shot.audio_stated and shot.audio_content == "none"
    if shot.origin != "generated":
        return False
    if take_sound == "by_content":
        return shot.audio_stated and shot.audio_content == "none"
    return take_sound == "none"


@dataclass(frozen=True)
class Layout:
    """The main line in play order with the scene of each shot, the inserts over it and the shots
    left out, in timeline frames."""

    fps: int
    shots: Mapping[str, Span]
    inserts: Mapping[str, Span]
    skipped: frozenset[str]
    length: int
    scenes: Mapping[str, str]

    def stem_start(self, stem: Stem) -> int | None:
        base = 0
        if stem.shot_id is not None:
            placed = self.shots.get(stem.shot_id) or self.inserts.get(stem.shot_id)
            if placed is None:
                return None
            base = placed.start
        return base + seconds_to_frames(stem.offset_s, self.fps)

    def stem_pieces(self, stem: Stem, file_frames: int | None) -> tuple[Sounding, ...]:
        """Where a stem sounds: from `lead_s` before its place for `duration_s` or its file, a bed
        of scenes once for each run of them; none for a stem that is no part of the mix."""
        if stem.lip_sync or stem.kind == "native" or stem.status not in USABLE_STATUSES:
            return ()
        asked = None if stem.duration_s is None else frames_at(stem.duration_s, self.fps)
        held = asked if file_frames is None else max(1, file_frames)
        if stem.loop:
            # A looped file never runs out: only duration_s and the end of the film end it.
            held = self.length
        if held is None:
            return ()
        lead = seconds_to_frames(stem.lead_s, self.fps)
        if stem.is_bed:
            main_line = ((self.scenes[key], s.start, s.end) for key, s in self.shots.items())
            runs = scene_runs(main_line, stem.bed_for)
            tail = seconds_to_frames(stem.tail_s, self.fps)
            found = bed_pieces(runs, asked, held, self.length, lead=lead, tail=tail)
            return tuple(piece for piece in found if piece.length)
        start = self.stem_start(stem)
        if start is None:
            return ()
        one = sounding(start, asked, held, self.length, lead=lead)
        return (one,) if one.length else ()


def plan_layout(manifest: Manifest, fps: int) -> Layout:
    """The layout of `manifest` at `fps`; a shot that has no usable file and a skip fallback is
    left out, so the shots after it move up."""
    shots: dict[str, Span] = {}
    scenes: dict[str, str] = {}
    skipped: set[str] = set()
    rate = exact_rate(manifest.project.fps)
    cursor = 0
    for shot in manifest.main_line:
        if shot.fallback == "skip" and shot.criticality != "must" and not shot.usable:
            skipped.add(shot.shot_id)
            continue
        frames = planned_frames(shot, fps, rate)
        shots[shot.shot_id] = Span(cursor, cursor + frames)
        scenes[shot.shot_id] = shot.scene_id
        cursor += frames
    inserts: dict[str, Span] = {}
    for insert in manifest.inserts:
        anchor = shots.get(str(insert.insert_over))
        if anchor is None or not insert.usable:
            LOG.info("insert %s has no anchor in the film or no file: left out", insert.shot_id)
            continue
        start = anchor.start + seconds_to_frames(insert.at_s, fps)
        if start < cursor:
            inserts[insert.shot_id] = Span(
                start, min(start + planned_frames(insert, fps, rate), cursor)
            )
    LOG.info(
        "layout: %d shot(s), %d insert(s), %d skipped, %d frames",
        len(shots),
        len(inserts),
        len(skipped),
        cursor,
    )
    return Layout(fps, shots, inserts, frozenset(skipped), cursor, scenes)


@dataclass(frozen=True)
class Sounding:
    """A stem's sound on the timeline, `length` frames from `start`, its file read from
    `source_in`; a length of 0 is a stem that starts at or past the end it is cut at, and
    `cut` counts the frames of it that the end took off."""

    start: int
    length: int
    source_in: int
    cut: int = 0

    @property
    def end(self) -> int:
        return self.start + self.length


def sounding(
    place: int, asked: int | None, held: int, end: int | None, *, lead: int = 0
) -> Sounding:
    """From `lead` before `place`, the `asked` length (duration_s) or all its file holds
    (`held`), never past the file, and cut at `end` (the end of the pictures). A start before
    frame 0 is cut there, and the file plays from that much later (a J cut)."""
    if held < 0 or lead < 0 or (asked is not None and asked < 0):
        raise ValueError(f"a stem's lengths and lead cannot be negative: {asked}, {held}, {lead}")
    early = place - lead
    skipped = min(lead, -early) if early < 0 else 0
    start = early + skipped
    wanted = held if asked is None else min(asked, held)
    length = max(wanted - skipped, 0)
    if end is None or start + length <= end:
        return Sounding(start, length, skipped)
    if start >= end:
        return Sounding(start, 0, skipped, length)
    return Sounding(start, end - start, skipped, start + length - end)


def scene_runs(
    main_line: Iterable[tuple[str, int, int]], scenes: Collection[str]
) -> list[tuple[int, int]]:
    """Where the main line, (scene, start, end) in play order, plays `scenes`: one (start, end)
    for each run of shots in a row from them."""
    runs: list[tuple[int, int]] = []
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
    runs: Sequence[tuple[int, int]],
    asked: int | None,
    held: int,
    end: int | None,
    *,
    lead: int,
    tail: int,
) -> list[Sounding]:
    """A bed laid once for each run of its scenes, from `lead` before it to `tail` after it, each
    piece reading on in the file where the one before stopped; runs whose lead and tail meet are
    one piece."""
    joined: list[tuple[int, int]] = []
    for first, last in runs:
        if joined and first - lead <= joined[-1][1] + tail:
            joined[-1] = (joined[-1][0], last)
        else:
            joined.append((first, last))
    budget = held if asked is None else min(asked, held)
    pieces: list[Sounding] = []
    for first, last in joined:
        read = pieces[-1].source_in + pieces[-1].length if pieces else None
        left = budget if read is None else max(budget - read, 0)
        found = sounding(first, last - first + lead + tail, left, end, lead=lead)
        offset = found.source_in if read is None else read + found.source_in
        pieces.append(Sounding(found.start, found.length, offset))
    return pieces


def lowering_inserts(manifest: Manifest, layout: Layout) -> tuple[Span, ...]:
    """The spans of the placed inserts that lower the stems under them."""
    return tuple(
        layout.inserts[shot.shot_id]
        for shot in manifest.inserts
        if shot.insert_sound in DUCKING_SOUNDS and shot.shot_id in layout.inserts
    )


def duck_windows(
    priorities: Mapping[str, int | None],
    spans: Mapping[str, Sequence[Span]],
    lowering: Sequence[Span],
) -> dict[str, tuple[Span, ...]]:
    """The windows each placed stem with a duck priority dips in: where a stem of a higher
    priority sounds, and where an insert of `lowering` lies over it. A higher number is on top."""
    found: dict[str, tuple[Span, ...]] = {}
    for stem_id, laid in spans.items():
        priority = priorities.get(stem_id)
        if priority is None:
            continue
        above = [
            piece
            for other_id, pieces in spans.items()
            if (rank := priorities.get(other_id)) is not None and rank > priority
            for piece in pieces
        ]
        windows = sorted(
            {w for w in (*above, *lowering) if any(w.overlaps(piece) for piece in laid)},
            key=lambda window: (window.start, window.end),
        )
        if windows:
            found[stem_id] = tuple(windows)
    LOG.info("ducking: %d stem(s) dip under others or under inserts", len(found))
    return found
