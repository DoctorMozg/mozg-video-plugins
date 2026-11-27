"""The plan of an audio track retype, read from the timeline. Resolve has no call that sets a
track's type (UI-ONLY), so the apply rebuilds tracks on a copy of the timeline, from the lowest
changed one up, and leaves the old ones for the user to remove; once they are gone the tracks
are numbered as before. Items are matched by track and start, never by id."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from dvrkit.audio_items import KEY_RANGES, Fades
from dvrkit.errors import ResolveError
from dvrkit.mix_sum import LAYOUTS, MONO_TRACK_SCALE, Layout, law_problem
from dvrkit.report import quoted
from dvrkit.track_items import clips_on, items_in_track, whole
from dvrkit.validate import is_number, require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

LOG = logging.getLogger(__name__)

MIX_AGAIN = "run dvr-mix plan again"
# The mix model's measured law: a mono track plays a clip this many dB under it on each side,
# where a stereo track plays a mono clip at its own level.
MONO_TRACK_DB = 20 * math.log10(MONO_TRACK_SCALE)
CARRIED_KEYS = ("AudioVolume", *KEY_RANGES)
NOT_CARRIED = (
    "volume keyframes, track faders, track pan, track FX and Fairlight item FX have no "
    "scripting call and are not carried; whether a keyframed volume reads back is UNTESTED",
)

# The channel count of the first sound of a file, None when it cannot be told.
ChannelsOf = Callable[[str], int | None]


@dataclass(frozen=True)
class ItemReading:
    """A clip on an audio track, in frames from the timeline start. Its source range counts
    timeline frames, as an audio-only append takes it (measured). `keys` are the item's volume,
    pan and pitch where they are not 0."""

    track: int
    start: int
    length: int
    source_start: int
    source_end: int
    name: str
    path: str | None
    channels: int | None
    enabled: bool
    fades: Fades
    keys: Mapping[str, float] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"A{self.track}@{self.start}"


@dataclass(frozen=True)
class TrackReading:
    """An audio track: its layout as Resolve reads it and the clips it holds, in time order."""

    index: int
    layout: str
    items: tuple[ItemReading, ...]


@dataclass(frozen=True)
class TrackMove:
    """An audio track and the one rebuilt in its place, `to` on the copy."""

    track: int
    to: int
    before: Layout
    after: Layout


@dataclass(frozen=True)
class MovedItem:
    """A clip and where it goes, with what the move does to how it plays."""

    item: ItemReading
    to: int
    level: str

    @property
    def to_label(self) -> str:
        return f"A{self.to}@{self.item.start}"


@dataclass(frozen=True)
class RetypePlan:
    """Tracks to rebuild and the clips they hold; nothing is applied while a refusal stands."""

    asked: Mapping[int, Layout]
    tracks: tuple[TrackMove, ...]
    items: tuple[MovedItem, ...]
    refusals: tuple[str, ...]
    notes: tuple[str, ...] = NOT_CARRIED

    @property
    def ready(self) -> bool:
        return not self.refusals

    @property
    def remove(self) -> tuple[int, ...]:
        """The old tracks the user removes by hand once the copy is checked."""
        return tuple(move.track for move in self.tracks)


def level_change(channels: int | None, before: Layout, after: Layout) -> str:
    """What moving a clip between tracks of two layouts does to how it plays, by the laws the
    mix model uses; the gains are left alone, so `dvr-mix plan` proposes them again."""
    if before == after:
        return "no level change"
    if channels is None:
        return f"the channel count of its file is unknown, and so is the change: {MIX_AGAIN}"
    problem = law_problem(channels, after) or law_problem(channels, before)
    if problem is not None:
        return f"{problem}: {MIX_AGAIN}"
    down = abs(MONO_TRACK_DB)
    if channels == 1:
        shift = down if after == "stereo" else -down
        return f"{shift:+.0f} dB a side, {MIX_AGAIN}"
    if after == "stereo":
        return f"plays both its channels where it played the first {down:.0f} dB down, {MIX_AGAIN}"
    return f"plays its first channel only, {down:.0f} dB down on each side, {MIX_AGAIN}"


def _layout(read: object) -> Layout | None:
    return next((each for each in LAYOUTS if each == read), None)


def _mapping(text: object) -> object:
    """A channel mapping as data, so two spellings of one mapping compare equal."""
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except ValueError:
        return text


class TrackReader:
    """Reads audio tracks for a retype; every way a clip cannot be moved is kept as a refusal."""

    def __init__(self, timeline: Timeline, channels_of: ChannelsOf) -> None:
        self._timeline = timeline
        self._channels_of = channels_of
        self._origin = self._whole(timeline.GetStartFrame(), "the start frame of the timeline")
        self.refusals: list[str] = []

    @staticmethod
    def _whole(value: object, what: str) -> int:
        reading = whole(value)
        if reading is None:
            raise ResolveError(f"Resolve reported {quoted(value)} for {what}")
        return reading

    def count(self) -> int:
        return self._whole(self._timeline.GetTrackCount("audio"), "the number of audio tracks")

    def track(self, index: int) -> TrackReading:
        timeline = self._timeline
        layout = timeline.GetTrackSubType("audio", index)
        clips = clips_on(timeline, "audio", index)
        others = len(items_in_track(timeline, "audio", index)) - len(clips)
        if others:
            self.refusals.append(
                f"A{index} holds {others} transition(s), which a rebuild of it would lose"
            )
        items = [found for clip in clips if (found := self.item(clip, index)) is not None]
        return TrackReading(index, str(layout), tuple(sorted(items, key=lambda i: i.start)))

    def item(self, clip: TimelineItem, track: int) -> ItemReading | None:
        """The clip as it plays now; None, with a refusal, when it cannot be moved."""
        start = self._whole(clip.GetStart(), f"the start of an item on A{track}") - self._origin
        label = f"A{track}@{start}"
        before = len(self.refusals)
        linked = clip.GetLinkedItems() or []
        if linked:
            self.refusals.append(
                f"{label} is linked to {len(linked)} other item(s); moving it apart from them "
                "is UNTESTED"
            )
        speed = (clip.GetSpeed() or {}).get("Percentage")
        if speed != 100:
            self.refusals.append(
                f"{label} plays at {quoted(speed)} percent speed, and a re-append plays at 100"
            )
        pool = clip.GetMediaPoolItem()
        if pool is None:
            self.refusals.append(f"{label} names no pool clip, so it cannot be appended again")
        elif _mapping(clip.GetSourceAudioChannelMapping()) != _mapping(pool.GetAudioMapping()):
            self.refusals.append(
                f"{label} has a channel mapping of its own, and a new item takes its pool "
                "clip's; set it on the pool clip first (audio-item-channel-mapping-needs-reload)"
            )
        fades = self._fades(clip, label)
        if len(self.refusals) > before or pool is None or fades is None:
            return None
        path = pool.GetClipProperty("File Path")
        shown = path if isinstance(path, str) and path else None
        return ItemReading(
            track=track,
            start=start,
            length=self._whole(clip.GetDuration(), f"the length of {label}"),
            source_start=self._whole(clip.GetSourceStartFrame(), f"the source start of {label}"),
            source_end=self._whole(clip.GetSourceEndFrame(), f"the source end of {label}"),
            name=str(clip.GetName()),
            path=shown,
            channels=None if shown is None else self._channels_of(shown),
            # Only False is off: a dropped handle answers None.
            enabled=clip.GetClipEnabled() is not False,
            fades=fades,
            keys=self._keys(clip),
        )

    def _fades(self, clip: TimelineItem, label: str) -> Fades | None:
        read = clip.GetFades() or {}
        lengths = [whole(read.get(end, 0)) for end in ("FadeIn", "FadeOut")]
        fade_in, fade_out = lengths
        if fade_in is None or fade_out is None or min(fade_in, fade_out) < 0:
            shown = f"{quoted(read.get('FadeIn'))} in and {quoted(read.get('FadeOut'))} out"
            self.refusals.append(
                f"{label} reads fades of {shown}, which cannot be written again in whole frames"
            )
            return None
        return Fades(fade_in, fade_out)

    @staticmethod
    def _keys(clip: TimelineItem) -> dict[str, float]:
        read: Mapping[str, object] = clip.GetProperties() or {}
        return {
            key: float(value)
            for key in CARRIED_KEYS
            if is_number(value := read.get(key)) and value != 0
        }


def plan_retype(
    timeline: Timeline, asked: Mapping[int, str], channels_of: ChannelsOf
) -> RetypePlan:
    """Every audio track from the lowest asked one up is rebuilt after the last, in order, each
    in the layout asked or its own; the plan names the level change of every clip it moves."""
    if not asked:
        raise ValueError("a retype needs at least one audio track and its layout")
    for track, layout in asked.items():
        require_whole(track, "an audio track number", least=1)
        if layout not in LAYOUTS:
            raise ValueError(f"A{track} can be made {' or '.join(LAYOUTS)}, not {layout!r}")
    reader = TrackReader(timeline, channels_of)
    count = reader.count()
    wanted = {track: cast("Layout", layout) for track, layout in asked.items()}
    beyond = sorted(track for track in wanted if track > count)
    if beyond:
        missing = ", ".join(f"A{track}" for track in beyond)
        return RetypePlan(wanted, (), (), (f"the timeline has {count} audio tracks, no {missing}",))
    tracks, items = [], []
    lowest = min(wanted)
    for track in range(lowest, count + 1):
        read = reader.track(track)
        before = _layout(read.layout)
        if before is None:
            reader.refusals.append(
                f"A{track} reads {quoted(read.layout)}; only mono and stereo tracks are rebuilt"
            )
            continue
        after = wanted.get(track, before)
        if track in wanted and after == before:
            reader.refusals.append(f"A{track} already reads {before}")
        move = TrackMove(track, count + track - lowest + 1, before, after)
        tracks.append(move)
        items += [
            MovedItem(item, move.to, level_change(item.channels, before, after))
            for item in read.items
        ]
    plan = RetypePlan(wanted, tuple(tracks), tuple(items), tuple(reader.refusals))
    LOG.info(
        "retype of %s: %d track(s) rebuilt, %d item(s) moved, %d refusal(s)",
        ", ".join(f"A{track}={layout}" for track, layout in sorted(wanted.items())),
        len(plan.tracks),
        len(plan.items),
        len(plan.refusals),
    )
    return plan
