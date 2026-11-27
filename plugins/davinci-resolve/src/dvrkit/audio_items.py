"""Volume, fades, pan and pitch of audio items, the switch that mutes one and the layout of an
audio track, each written with a read-back; and an audit of audio tracks."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from operator import itemgetter
from typing import TYPE_CHECKING, Final, cast

from dvrkit.errors import ResolveError, require
from dvrkit.report import quoted
from dvrkit.track_items import clips_on
from dvrkit.validate import is_number, require_text, require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import FadeInfo, Timeline, TimelineItem, TimelineItemProperties

logger = logging.getLogger("dvrkit.audio_items")

# Gains are floats, so "the same gain" means within this many dB.
VOLUME_TOLERANCE_DB = 0.01
# The channels each layout holds, as GetTrackSubType names it. A clip with more plays folded; a
# mono clip on a stereo track plays on both sides (trap audio-multichannel-default-is-channel-1).
LAYOUT_CHANNELS = {"mono": 1, "stereo": 2}
# The keys that were measured, with the ranges of the vendor stub; a value outside a range is
# refused here, since Resolve is documented to clip it without saying so.
KEY_RANGES: Final[Mapping[str, tuple[float, float]]] = {
    "AudioPan": (-100.0, 100.0),
    "AudioPitchSemiTones": (-24.0, 24.0),
    "AudioPitchCents": (-100.0, 100.0),
}
KEY_TOLERANCE = 1e-6


def _require_gain(value: object, name: str) -> None:
    if not is_number(value):
        raise ValueError(f"{name} must be a finite number of dB, got {value!r}")


def _require_label(what: object) -> None:
    if not isinstance(what, str) or not what.strip():
        raise ValueError(f"what must name the item being set, got {what!r}")


def _first_repeat(values: Sequence[int]) -> int | None:
    seen: set[int] = set()
    for value in values:
        if value in seen:
            return value
        seen.add(value)
    return None


@dataclass(frozen=True)
class Fades:
    """The fade at each end of an item, in whole frames; 0 is no fade. A fade on one end only was
    measured on a video item and on an audio item (ledger audio-fades-lost-after-later-edit)."""

    fade_in: int = 0
    fade_out: int = 0

    def __post_init__(self) -> None:
        require_whole(self.fade_in, "fade_in")
        require_whole(self.fade_out, "fade_out")

    @classmethod
    def both(cls, frames: int) -> Fades:
        """The same fade at both ends."""
        return cls(frames, frames)


@dataclass(frozen=True)
class ExpectedItem:
    """An item a track should hold, in frames from the timeline start; None skips that check.
    A `muted` item must read switched off, and any other must not."""

    start: int
    length: int | None = None
    gain_db: float | None = None
    fades: Fades | None = None
    muted: bool = False

    def __post_init__(self) -> None:
        require_whole(self.start, "ExpectedItem.start")
        if self.length is not None:
            require_whole(self.length, "ExpectedItem.length", least=1)
        if self.gain_db is not None:
            _require_gain(self.gain_db, "ExpectedItem.gain_db")
        if self.fades is not None and not isinstance(self.fades, Fades):
            raise ValueError(f"ExpectedItem.fades must be Fades, got {self.fades!r}")
        if not isinstance(self.muted, bool):
            raise ValueError(f"ExpectedItem.muted must be true or false, got {self.muted!r}")


@dataclass(frozen=True)
class ExpectedTrack:
    """The items an audio track should hold; `name` is how the audit messages call the track.
    `channels` is the channel count of their sound, which the layout must hold; None skips that."""

    index: int
    name: str
    items: tuple[ExpectedItem, ...]
    channels: int | None = None

    def __post_init__(self) -> None:
        require_whole(self.index, "ExpectedTrack.index", least=1)
        if self.channels is not None:
            require_whole(self.channels, "ExpectedTrack.channels", least=1)
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(f"track {self.index} needs a name for the messages, got {self.name!r}")
        if not all(isinstance(item, ExpectedItem) for item in self.items):
            raise ValueError(f"track {self.name!r} must list ExpectedItem objects: {self.items!r}")
        repeated = _first_repeat([item.start for item in self.items])
        if repeated is not None:
            raise ValueError(f"track {self.name!r} lists two items starting at frame {repeated}")


def volume_of(item: TimelineItem) -> float | None:
    """The gain in dB as Resolve reports it now; None when that is no number."""
    properties = item.GetProperties()
    stored = properties.get("AudioVolume") if properties else None
    return float(stored) if is_number(stored) else None


def _same_gain(stored: float | None, wanted: float) -> bool:
    return stored is not None and abs(stored - wanted) <= VOLUME_TOLERANCE_DB


def has_volume(item: TimelineItem, gain_db: float) -> bool:
    _require_gain(gain_db, "gain_db")
    return _same_gain(volume_of(item), gain_db)


def _fades_of(item: TimelineItem) -> Mapping[str, object]:
    return item.GetFades() or {}


def _require_fades(fades: object) -> None:
    if not isinstance(fades, Fades):
        raise ValueError(f"fades must be Fades, got {fades!r}")


def _same_fades(read: Mapping[str, object], fades: Fades) -> bool:
    return read.get("FadeIn") == fades.fade_in and read.get("FadeOut") == fades.fade_out


def has_fades(item: TimelineItem, fades: Fades) -> bool:
    """Each end must fade by its own length; a missing reading matches no length."""
    _require_fades(fades)
    return _same_fades(_fades_of(item), fades)


def _write(call: Callable[[], object], action: str) -> None:
    try:
        answered = call()
    except Exception as error:
        logger.error("Resolve raised while trying to %s: %s", action, error)
        raise ResolveError(f"Resolve failed to {action}: {error}") from error
    require(answered, action)


def set_volume(item: TimelineItem, gain_db: float, what: str) -> None:
    """A write that answered True can still leave the old value, so the item is asked again."""
    _require_gain(gain_db, "gain_db")
    _require_label(what)
    _write(lambda: item.SetProperties({"AudioVolume": gain_db}), f"set the volume of {what}")
    stored = volume_of(item)
    if not _same_gain(stored, gain_db):
        raise ResolveError(f"{what}: volume {gain_db} dB was not taken, the item reads {stored}")


def set_fades(item: TimelineItem, fades: Fades, what: str) -> None:
    """Fades set earlier have gone missing once, so they are read back like a volume."""
    _require_fades(fades)
    _require_label(what)
    asked: FadeInfo = {"FadeIn": fades.fade_in, "FadeOut": fades.fade_out}
    _write(lambda: item.SetFades(asked), f"set the fades of {what}")
    read = _fades_of(item)
    if not _same_fades(read, fades):
        raise ResolveError(
            f"{what}: fades of {fades.fade_in} frames in and {fades.fade_out} out were not taken, "
            f"the item reads {dict(read)}"
        )


def set_audio_key(item: TimelineItem, key: str, value: float, what: str) -> None:
    """One key per call, so a refusal names its key; a True answer is not proof of a change."""
    if key not in KEY_RANGES:
        raise ValueError(
            f"set_audio_key sets only {sorted(KEY_RANGES)}, not {key!r}; AudioVolume goes "
            "through set_volume"
        )
    low, high = KEY_RANGES[key]
    if not is_number(value) or not low <= value <= high:
        raise ValueError(f"{key} must be a number from {low:g} to {high:g}, got {value!r}")
    label = require_text(what, "what")
    properties = cast("TimelineItemProperties", {key: float(value)})
    _write(lambda: item.SetProperties(properties), f"set {key} of {label}")
    readings: Mapping[str, object] = item.GetProperties() or {}
    stored = readings.get(key)
    if not is_number(stored) or abs(stored - value) > KEY_TOLERANCE:
        raise ResolveError(f"{label}: {key} {value} was not taken, the item reads {stored!r}")


def switch_off(item: TimelineItem, what: str) -> None:
    """Muted, not dropped, so it can be turned up by hand. A track switch did not reach the render
    (ledger audio-track-enable-ignored-by-render); an item switched off read back and was silent."""
    _require_label(what)
    answer = item.SetClipEnabled(False)
    read = item.GetClipEnabled()
    if answer is not True or read is not False:
        raise ResolveError(
            f"{what} was to be muted: Resolve answered {quoted(answer)} to switching it off and "
            f"reads it as enabled {quoted(read)}"
        )
    logger.debug("%s switched off", what)


def check_subtype(timeline: Timeline, index: int, subtype: str) -> None:
    """A track that reads another layout plays its clips in that one: stereo on mono folds."""
    require_whole(index, "the audio track number", least=1)
    if subtype not in LAYOUT_CHANNELS:
        raise ValueError(f"subtype must be one of {sorted(LAYOUT_CHANNELS)}, got {subtype!r}")
    read = timeline.GetTrackSubType("audio", index)
    if str(read).lower() != subtype:
        raise ResolveError(
            f"A{index} was added as {subtype}, but Resolve reads it as {quoted(read)}, so its "
            "clips would not play in their own channel layout"
        )


def voice_items(timeline: Timeline, tracks: Sequence[int]) -> list[TimelineItem]:
    """The clips of the given audio tracks in track order, which share one normaliser gain."""
    if not tracks:
        raise ValueError("voice_items needs at least one audio track number")
    for track in tracks:
        require_whole(track, "an audio track number", least=1)
    repeated = _first_repeat(tracks)
    if repeated is not None:
        raise ValueError(f"audio track number {repeated} is listed twice: {list(tracks)}")
    return [item for track in tracks for item in clips_on(timeline, "audio", track)]


def shared_gain(items: Sequence[TimelineItem]) -> float:
    """The one gain the normaliser left on the items; 0 dB means it did nothing."""
    if not items:
        raise ResolveError("there are no items to read a gain from")
    gains = [volume_of(item) for item in items]
    numbers = [gain for gain in gains if gain is not None]
    if len(numbers) != len(gains):
        raise ResolveError("the normaliser left an item without a readable gain")
    if max(numbers) - min(numbers) > VOLUME_TOLERANCE_DB:
        raise ResolveError(
            f"the normaliser gave the items different gains, {min(numbers):+.2f} "
            f"to {max(numbers):+.2f} dB"
        )
    first = numbers[0]
    # Measured: the normaliser answers True and changes nothing on a timeline that is not open.
    if abs(first) <= VOLUME_TOLERANCE_DB:
        raise ResolveError(
            "the normaliser changed nothing: the items still read 0 dB "
            "(it does that on a timeline that is not open)"
        )
    logger.info("%d items share %+.2f dB", len(numbers), first)
    return first


def _whole_reading(reading: object, what: str) -> int:
    # A dropped handle answers None and subframe precision gives fractions: neither is a count.
    if not is_number(reading) or reading != int(reading):
        raise ResolveError(f"Resolve reported {reading!r} for {what}")
    return int(reading)


def _placed(
    timeline: Timeline, origin: int, track: ExpectedTrack
) -> list[tuple[int, TimelineItem]]:
    """The track's clips with their start counted from the origin, in the order they start."""
    what = f"the start of an item on audio track {track.index} ({track.name})"
    found = [
        (_whole_reading(item.GetStart(), what) - origin, item)
        for item in clips_on(timeline, "audio", track.index)
    ]
    return sorted(found, key=itemgetter(0))


def _item_problems(item: TimelineItem, what: str, expected: ExpectedItem) -> list[str]:
    problems: list[str] = []
    if expected.length is not None:
        length = _whole_reading(item.GetDuration(), f"the length of {what}")
        if length != expected.length:
            problems.append(f"{what} length")
    if expected.gain_db is not None and not has_volume(item, expected.gain_db):
        problems.append(f"{what} volume")
    if expected.fades is not None and not has_fades(item, expected.fades):
        problems.append(f"{what} fades")
    # Only False is off: a dropped handle answers None, which proves nothing either way.
    enabled = item.GetClipEnabled()
    if expected.muted and enabled is not False:
        problems.append(f"{what} plays, the plan mutes it")
    if not expected.muted and enabled is False:
        problems.append(f"{what} is switched off, the plan plays it")
    return problems


def _layout_problems(timeline: Timeline, track: ExpectedTrack) -> list[str]:
    if track.channels is None:
        return []
    read = timeline.GetTrackSubType("audio", track.index)
    held = LAYOUT_CHANNELS.get(str(read).lower())
    if held is None:
        return [f"{track.name} reads {read!r} as its layout, where mono or stereo was expected"]
    if held < track.channels:
        return [f"{track.name} is {read}, so its sound of {track.channels} channels plays folded"]
    return []


def _track_problems(timeline: Timeline, origin: int, track: ExpectedTrack) -> list[str]:
    problems = _layout_problems(timeline, track)
    placed = _placed(timeline, origin, track)
    planned = {expected.start: expected for expected in track.items}
    if [start for start, _ in placed] != sorted(planned):
        return [*problems, f"{track.name} items differ from the plan"]
    for start, item in placed:
        problems += _item_problems(item, f"{track.name} item at {start}", planned[start])
    return problems


def _require_audit(origin: int, expected: Sequence[ExpectedTrack], max_tracks: int | None) -> None:
    require_whole(origin, "origin")
    if max_tracks is not None:
        require_whole(max_tracks, "max_tracks")
    elif not expected:
        raise ValueError("an audit needs an expected track or max_tracks, or it checks nothing")
    repeated = _first_repeat([track.index for track in expected])
    if repeated is not None:
        raise ValueError(f"audio track {repeated} is listed twice in the expected tracks")
    for track in expected:
        if max_tracks is not None and track.index > max_tracks:
            raise ValueError(
                f"track {track.name!r} is audio track {track.index}, above max_tracks {max_tracks}"
            )


def audio_problems(
    timeline: Timeline,
    origin: int,
    expected: Sequence[ExpectedTrack],
    max_tracks: int | None = None,
) -> list[str]:
    """One message for each way the audio tracks differ from the plan; origin is the start frame."""
    _require_audit(origin, expected, max_tracks)
    problems = [
        problem for track in expected for problem in _track_problems(timeline, origin, track)
    ]
    # A track the plan does not have is never read, so a clip could hide on it.
    if max_tracks is not None:
        count = _whole_reading(timeline.GetTrackCount("audio"), "the number of audio tracks")
        if count > max_tracks:
            problems.append(f"audio tracks above {max_tracks} exist, the timeline has {count}")
    if problems:
        logger.warning("audio audit found %d problem(s): %s", len(problems), "; ".join(problems))
    else:
        logger.info("audio audit of %d expected track(s) found no problems", len(expected))
    return problems
