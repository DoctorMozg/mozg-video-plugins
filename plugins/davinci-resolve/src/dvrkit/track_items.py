"""Finding clips on a track: transitions share it and are never what a caller is looking for.
The plan's items are found by where it puts them, never by the ids Resolve gives them."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

from dvrkit.conform_sound import picture_sound
from dvrkit.errors import ResolveError
from dvrkit.validate import is_number, require_text, require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem, TrackType

    from dvrkit.conform_model import ConformPlan

LOG = logging.getLogger(__name__)

TRACK_TYPES = ("video", "audio", "subtitle")
ItemKind = Literal["video", "audio"]
ITEM_KINDS: tuple[ItemKind, ...] = get_args(ItemKind)
# A picture on V1, an insert above it, the sound of a picture or an insert on A1, a stem, and
# the sound an insert adds on a lane of its own.
ItemRole = Literal["picture", "insert", "sound", "stem", "lane"]
ITEM_ROLES: tuple[ItemRole, ...] = get_args(ItemRole)


def _require_track_type(kind: str) -> None:
    if kind not in TRACK_TYPES:
        raise ValueError(f"track type must be one of {', '.join(TRACK_TYPES)}, got {kind!r}")


def whole(value: object) -> int | None:
    """A frame or a count as Resolve reports it; None for a fraction, None or text."""
    if not is_number(value) or value != int(value):
        return None
    return int(value)


def items_in_track(timeline: Timeline, kind: TrackType, track: int) -> list[TimelineItem]:
    """Every item of a track, transitions included."""
    _require_track_type(kind)
    # A track that does not exist answers None in Resolve, though the stub promises a list.
    return timeline.GetItemListInTrack(kind, track) or []


def clips_on(timeline: Timeline, kind: TrackType, track: int) -> list[TimelineItem]:
    return [
        item
        for item in items_in_track(timeline, kind, track)
        if item.GetType().lower() != "transition"
    ]


def clip_at(timeline: Timeline, kind: TrackType, track: int, frame: int) -> TimelineItem:
    """The clip that starts at a frame counted from the start of the timeline."""
    start = timeline.GetStartFrame() + frame
    for item in clips_on(timeline, kind, track):
        if item.GetStart() == start:
            return item
    raise ResolveError(f"no {kind} item on track {track} at frame {frame}")


@dataclass(frozen=True, order=True)
class ItemKey:
    """Where the plan puts an item: its track, its first frame counted from the start of the
    timeline, and the shot or stem it is; a hand change of track type keeps this, not the id."""

    kind: ItemKind
    track: int
    start_frame: int
    owner: str

    def __post_init__(self) -> None:
        if self.kind not in ITEM_KINDS:
            raise ValueError(f"kind must be one of {', '.join(ITEM_KINDS)}, got {self.kind!r}")
        require_whole(self.track, "track", least=1)
        require_whole(self.start_frame, "start_frame")
        require_text(self.owner, "owner")

    @property
    def label(self) -> str:
        """The key as one word, `V2@24:i01`, which a report uses as a map key."""
        letter = "V" if self.kind == "video" else "A"
        return f"{letter}{self.track}@{self.start_frame}:{self.owner}"


@dataclass(frozen=True)
class PlannedItem:
    """One item the plan puts on the timeline and the frames of its file it plays."""

    key: ItemKey
    role: ItemRole
    media_key: str
    source_in: int
    frames: int
    muted: bool = False


def planned_items(plan: ConformPlan) -> tuple[PlannedItem, ...]:
    """Every item the plan places, by track and start; a gap places nothing."""
    sound = picture_sound(plan)
    has_sound = {item.key for item in plan.media if item.has_audio}
    found: list[PlannedItem] = []
    for segment in plan.segments:
        if segment.kind != "shot" or segment.media_key is None or segment.source_in is None:
            continue
        place = (segment.start_frame, segment.shot_id)
        shown = (segment.media_key, segment.source_in, segment.frames)
        found.append(PlannedItem(ItemKey("video", 1, *place), "picture", *shown))
        # A picture whose sound is cut or muted has it in pieces of its own, listed below.
        if segment.media_key in has_sound and segment.shot_id not in sound.split:
            found.append(PlannedItem(ItemKey("audio", 1, *place), "sound", *shown))
    for piece in sound.pieces:
        key = ItemKey("audio", 1, piece.start_frame, piece.owner)
        found.append(
            PlannedItem(key, "sound", piece.media_key, piece.source_in, piece.frames, piece.muted)
        )
    for insert in plan.inserts:
        shown = (insert.media_key, insert.source_in, insert.frames)
        key = ItemKey("video", insert.track, insert.start_frame, insert.shot_id)
        found.append(PlannedItem(key, "insert", *shown))
        if insert.on_lane and insert.sound_track is not None:
            lane = ItemKey("audio", insert.sound_track, insert.start_frame, insert.shot_id)
            found.append(PlannedItem(lane, "lane", *shown))
    for stem in plan.stems:
        key = ItemKey("audio", stem.track, stem.start_frame, stem.stem_id)
        found.append(PlannedItem(key, "stem", stem.media_key, stem.source_in, stem.frames))
    # The plan's own checks keep ids unique and lanes apart, so no two items share a key.
    return tuple(sorted(found, key=lambda item: item.key))


@dataclass(frozen=True)
class PlacedItem:
    """A planned item and the clip Resolve holds where the plan puts it."""

    planned: PlannedItem
    clip: TimelineItem


def placed_items(timeline: Timeline, plan: ConformPlan) -> tuple[PlacedItem, ...]:
    """The clip at each place the plan names, in key order; a place with no clip is left out."""
    origin = timeline.GetStartFrame()
    starts: dict[tuple[ItemKind, int], dict[int, TimelineItem]] = {}
    found: list[PlacedItem] = []
    wanted = planned_items(plan)
    for planned in wanted:
        key = planned.key
        track = (key.kind, key.track)
        if track not in starts:
            starts[track] = {
                start - origin: item
                for item in clips_on(timeline, key.kind, key.track)
                if (start := whole(item.GetStart())) is not None
            }
        clip = starts[track].get(key.start_frame)
        if clip is not None:
            found.append(PlacedItem(planned, clip))
    LOG.info("placed items: %d of %d planned found on the timeline", len(found), len(wanted))
    return tuple(found)
