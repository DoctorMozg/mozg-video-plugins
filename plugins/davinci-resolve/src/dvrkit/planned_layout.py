"""Where the shots, inserts and stems of a manifest lie when every file plays as planned; prepare
bakes beds and cuts the reel from it, and the conform checks a baked bed against its own layout."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dvrkit.conform_manifest import ManifestView, Shot, Stem
from dvrkit.conform_values import TakeSound
from dvrkit.stem_span import Sounding, bed_pieces, scene_runs, sounding
from dvrkit.timecode import seconds_to_frames

LOG = logging.getLogger(__name__)

# A shot or stem in one of these statuses has a file that is there and hashed.
USABLE_STATUSES = ("ok", "stale")
# Inserts that lower the stems under them for their span (and the `duck` mode).
DUCKING_SOUNDS = ("own", "duck")


@dataclass(frozen=True)
class Span:
    """Frames from `start` up to, not including, `end`."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if not 0 <= self.start < self.end:
            raise ValueError(f"a span runs forward from frame 0, got {self.start} to {self.end}")

    def overlaps(self, other: Span) -> bool:
        return self.start < other.end and other.start < self.end


def frames_at(seconds: float, fps: int) -> int:
    """Whole frames for manifest seconds, as the conform counts them; a shot lasts one at least."""
    return max(1, seconds_to_frames(seconds, fps))


def stated_range(shot: Shot, fps: int) -> tuple[int, int] | None:
    """The frames of its file a shot names: a footage range, or the window of a generated take."""
    if shot.origin == "footage" and shot.source_frames is not None:
        return shot.source_frames
    seconds = shot.source_seconds if shot.origin == "footage" else shot.window
    if seconds is None:
        return None
    return seconds_to_frames(seconds[0], fps), seconds_to_frames(seconds[1], fps)


def planned_frames(shot: Shot, fps: int) -> int:
    """How long a shot plays: the range it names, else its planned length."""
    stated = stated_range(shot, fps)
    if stated is not None and stated[1] > stated[0]:
        return stated[1] - stated[0]
    return frames_at(shot.planned_s, fps)


@dataclass(frozen=True)
class OwnSound:
    """What a take's own sound does: `muted` when it is switched off, `unstated` when it plays
    only because its shot does not say what it carries."""

    muted: bool = False
    unstated: bool = False


def own_sound(shot: Shot, take_sound: TakeSound | None) -> OwnSound:
    """The take-sound rule the conform and the reel share; footage plays unless it says it carries
    no sound (audio_content none), a plan written before take_sound (None) mutes no generated
    take, and a file without sound is the caller's to skip."""
    if shot.origin == "footage":
        muted = shot.audio_stated and shot.audio_content == "none"
        if muted:
            LOG.debug("shot %s: footage sound muted (audio_content none)", shot.shot_id)
        return OwnSound(muted=muted)
    if shot.origin != "generated" or take_sound is None:
        return OwnSound()
    if take_sound == "by_content" and not shot.audio_stated:
        LOG.debug("shot %s: audio content not stated, own sound kept", shot.shot_id)
        return OwnSound(unstated=True)
    muted = shot.audio_content == "none" if take_sound == "by_content" else take_sound == "none"
    if muted:
        LOG.debug("shot %s: own sound muted (take_sound %s)", shot.shot_id, take_sound)
    return OwnSound(muted=muted)


@dataclass(frozen=True)
class PlannedLayout:
    """The main line in play order with the scene of each shot, the inserts over it and the
    shots left out, in timeline frames."""

    fps: int
    shots: Mapping[str, Span]
    inserts: Mapping[str, Span]
    skipped: frozenset[str]
    length: int
    scenes: Mapping[str, str]

    def stem_start(self, stem: Stem) -> int | None:
        """The first frame of a stem: its shot's start, or 0, and `offset_s` after it."""
        base = 0
        if stem.shot_id is not None:
            placed = self.shots.get(stem.shot_id) or self.inserts.get(stem.shot_id)
            if placed is None:
                return None
            base = placed.start
        return base + seconds_to_frames(stem.offset_s, self.fps)

    def stem_pieces(self, stem: Stem, file_frames: int | None) -> tuple[Sounding[int], ...]:
        """Where a stem sounds as the conform lays it: from `lead_s` before its place for
        `duration_s` or its file, a bed of scenes once for each run of them; none for a stem the
        conform leaves off the timeline."""
        if stem.lip_sync or stem.kind == "native" or stem.status not in USABLE_STATUSES:
            return ()
        asked = None if stem.duration_s is None else frames_at(stem.duration_s, self.fps)
        held = asked if file_frames is None else max(1, file_frames)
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


def _skips(shot: Shot, usable: Sequence[str]) -> bool:
    # A shot that must be in the film is never skipped: it stops the conform as a gap.
    return shot.fallback == "skip" and shot.criticality != "must" and shot.status not in usable


def planned_layout(
    view: ManifestView, fps: int, usable: Sequence[str] = USABLE_STATUSES
) -> PlannedLayout:
    """The layout of `view` at `fps`; `usable` are the statuses whose files play, which the
    conform narrows to ok alone unless stale files are used."""
    shots: dict[str, Span] = {}
    scenes: dict[str, str] = {}
    skipped: set[str] = set()
    cursor = 0
    for shot in view.main_line:
        if _skips(shot, usable):
            skipped.add(shot.shot_id)
            continue
        frames = planned_frames(shot, fps)
        shots[shot.shot_id] = Span(cursor, cursor + frames)
        scenes[shot.shot_id] = shot.scene_id
        cursor += frames
    inserts: dict[str, Span] = {}
    for insert in view.inserts:
        anchor = shots.get(str(insert.insert_over))
        if anchor is None or insert.status not in usable:
            continue
        start = anchor.start + seconds_to_frames(insert.at_s, fps)
        if start < cursor:
            inserts[insert.shot_id] = Span(start, min(start + planned_frames(insert, fps), cursor))
    LOG.info(
        "planned layout: %d shot(s), %d insert(s), %d skipped, %d frames",
        len(shots),
        len(inserts),
        len(skipped),
        cursor,
    )
    return PlannedLayout(fps, shots, inserts, frozenset(skipped), cursor, scenes)


def lowering_inserts(view: ManifestView, layout: PlannedLayout) -> tuple[Span, ...]:
    """The spans of the placed inserts that lower the stems under them."""
    return tuple(
        layout.inserts[shot.shot_id]
        for shot in view.inserts
        if shot.insert_sound in DUCKING_SOUNDS and shot.shot_id in layout.inserts
    )


def duck_windows(
    priorities: Mapping[str, int | None],
    spans: Mapping[str, Sequence[Span]],
    lowering: Sequence[Span],
) -> dict[str, tuple[Span, ...]]:
    """The windows each placed stem with a duck priority dips in: where a stem of a higher
    priority sounds, and where an insert of `lowering` lies over it; prepare and conform agree.
    `spans` holds the pieces each stem is laid in, one for a stem that is not a bed of scenes."""
    found: dict[str, tuple[Span, ...]] = {}
    for stem_id, laid in spans.items():
        priority = priorities.get(stem_id)
        if priority is None:
            continue
        # The contract's order: a higher number is on top. A1 is no stem: it never dips nor lowers.
        above = [
            piece
            for other_id, pieces in spans.items()
            if (rank := priorities.get(other_id)) is not None and rank > priority
            for piece in pieces
        ]
        windows = sorted(
            {
                window
                for window in (*above, *lowering)
                if any(window.overlaps(piece) for piece in laid)
            },
            key=lambda window: (window.start, window.end),
        )
        if windows:
            found[stem_id] = tuple(windows)
    LOG.info("ducking: %d stem(s) dip under others or under inserts", len(found))
    return found
