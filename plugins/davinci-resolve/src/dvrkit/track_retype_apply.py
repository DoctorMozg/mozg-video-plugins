"""A track retype carried out on a copy of the timeline; the original is never changed. The copy
gets the rebuilt tracks, each clip appended again in timeline frames with its volume, pan, pitch
and fades read back, the old clips switched off, a save, the fades read again and an audit."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, cast

from dvrkit.audio_items import (
    ExpectedItem,
    ExpectedTrack,
    Fades,
    audio_problems,
    check_subtype,
    set_audio_key,
    set_fades,
    set_volume,
    switch_off,
)
from dvrkit.cli_io import json_text
from dvrkit.conform_build import AUDIO_ONLY
from dvrkit.errors import ResolveError, require
from dvrkit.report import quoted
from dvrkit.session import ResolveSession
from dvrkit.stamps import utc_stamp_at
from dvrkit.track_items import clips_on, whole
from dvrkit.track_retype import ChannelsOf, MovedItem, RetypePlan, TrackMove, plan_retype
from dvrkit.validate import require_text

if TYPE_CHECKING:
    from DaVinciResolveScript import AppendClipInfo, MediaPoolItem, Timeline, TimelineItem

LOG = logging.getLogger(__name__)

RECORD_VERSION = 1
RATE_TOLERANCE = 0.01
MAPPING_NOTE = (
    "an item without a channel mapping of its own was compared with its pool clip's; such items "
    "read their pool clip's mapping in one live run, UNTESTED beyond it"
)
UNEQUAL_FADES = (
    "SetFades with two different lengths, neither 0, on an audio item: they read back in one run "
    "(12 and 30 frames), but only fades with both ends alike or one end alone were rendered"
)


class _RateSetting(Protocol):
    """GetSetting works on a timeline in Resolve, but the stub lacks it."""

    def GetSetting(self, key: str) -> object: ...


class RetypeRefused(ResolveError):
    """The retype stopped before Resolve was changed."""


class RetypeFailed(ResolveError):
    """A step failed on the copy; the timeline it was made from is as it was."""


@dataclass(frozen=True)
class RetypeRequest:
    """The tracks to retype on one timeline, and the name of the copy that gets the change."""

    project: str
    timeline: str
    copy: str
    asked: Mapping[int, str]

    def __post_init__(self) -> None:
        for name in ("project", "timeline", "copy"):
            require_text(getattr(self, name), name)
        if self.copy == self.timeline:
            raise ValueError(f"the copy needs a name of its own, not {self.timeline!r}")


@dataclass(frozen=True)
class RetypeResult:
    """What the retype did on the copy, what it read back and what the user does next."""

    written_at: str
    request: RetypeRequest
    plan: RetypePlan
    fades_read: Mapping[str, Fades | None]
    problems: tuple[str, ...]
    untested: tuple[str, ...] = field(default=())

    @property
    def succeeded(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict[str, object]:
        request = self.request
        return {
            "version": RECORD_VERSION,
            "written_at": self.written_at,
            "project": request.project,
            "timeline": request.timeline,
            "copy": request.copy,
            "tracks": [
                {"track": move.track, "to": move.to, "before": move.before, "after": move.after}
                for move in self.plan.tracks
            ],
            "items": {moved.item.label: self._entry(moved) for moved in self.plan.items},
            "remove": [f"A{track}" for track in self.plan.remove],
            "problems": list(self.problems),
            "untested": list(self.untested),
        }

    def _entry(self, moved: MovedItem) -> dict[str, object]:
        read = self.fades_read.get(moved.item.label)
        return {
            "to": moved.to_label,
            "file": moved.item.path,
            "level": moved.level,
            "fades_read": None if read is None else {"in": read.fade_in, "out": read.fade_out},
        }

    def to_json(self) -> str:
        return json_text(self.as_dict())


def _fades_of(item: TimelineItem) -> Fades | None:
    read = item.GetFades() or {}
    fade_in, fade_out = whole(read.get("FadeIn")), whole(read.get("FadeOut"))
    if fade_in is None or fade_out is None or min(fade_in, fade_out) < 0:
        return None
    return Fades(fade_in, fade_out)


def _shown(fades: Fades | None) -> str:
    return "none readable" if fades is None else f"{fades.fade_in}/{fades.fade_out}"


def _uneven(fades: Fades) -> bool:
    return fades.fade_in > 0 and fades.fade_out > 0 and fades.fade_in != fades.fade_out


class RetypeApplier:
    """Plans a retype on a timeline and carries it out on a copy, through an open session."""

    def __init__(
        self, session: ResolveSession, channels_of: ChannelsOf, clock: Callable[[], float]
    ) -> None:
        self._session = session
        self._channels_of = channels_of
        self._clock = clock

    def plan(self, request: RetypeRequest) -> RetypePlan:
        """The plan, read from the timeline as it is; nothing is changed."""
        try:
            timeline = self._session.require_timeline(request.timeline)
            return plan_retype(timeline, request.asked, self._channels_of)
        except ResolveError as error:
            raise RetypeRefused(f"{error}; nothing was changed") from error

    def apply(self, request: RetypeRequest) -> RetypeResult:
        """RetypeRefused before Resolve is changed, RetypeFailed when a step on the copy fails."""
        plan = self.plan(request)
        if not plan.ready:
            raise RetypeRefused(f"{'; '.join(plan.refusals)}; nothing was changed")
        copy = self._duplicate(request)
        try:
            origin = self._whole(copy.GetStartFrame(), "the start frame of the copy")
            olds = self._match(copy, plan, origin)
            self._add_tracks(copy, plan.tracks)
            fresh = {
                moved.item.label: self._append(copy, moved, olds[moved.item.label], origin)
                for moved in plan.items
            }
            for moved in plan.items:
                self._carry(fresh[moved.item.label], moved)
            for label, old in olds.items():
                switch_off(old, f"{label} on the copy")
            self._session.save()
        except ResolveError as error:
            LOG.error("the retype stopped on the copy %r: %s", request.copy, error)
            raise RetypeFailed(
                f"{error}; the copy {request.copy!r} is part done and {request.timeline!r} is as "
                "it was: remove the copy by hand"
            ) from error
        return self._finish(copy, plan, request, fresh)

    @staticmethod
    def _whole(value: object, what: str) -> int:
        reading = whole(value)
        if reading is None:
            raise ResolveError(f"Resolve reported {quoted(value)} for {what}")
        return reading

    def _duplicate(self, request: RetypeRequest) -> Timeline:
        """A clashing name opens a blocking dialog (ledger timeline-duplicate-name-dialog)."""
        session = self._session
        try:
            session.assert_timelines_free([request.copy])
            timeline = session.require_timeline(request.timeline)
            copy = timeline.DuplicateTimeline(request.copy)
            if copy is None or copy.GetName() != request.copy:
                raise ResolveError(f"Resolve made no timeline {request.copy!r} from the duplicate")
            session.activate(copy)
        except ResolveError as error:
            raise RetypeRefused(f"{error}; {request.timeline!r} is as it was") from error
        LOG.info("duplicated %r as %r", request.timeline, request.copy)
        return copy

    def _match(self, copy: Timeline, plan: RetypePlan, origin: int) -> dict[str, TimelineItem]:
        """The copy's clip at each place the plan names: ids change in a duplicate, places not."""
        found: dict[str, TimelineItem] = {}
        for move in plan.tracks:
            read = copy.GetTrackSubType("audio", move.track)
            if str(read).lower() != move.before:
                raise ResolveError(
                    f"A{move.track} of the copy reads {quoted(read)}, not {move.before}"
                )
        for moved in plan.items:
            item = moved.item
            here = {
                self._whole(clip.GetStart(), f"a start on A{item.track}") - origin: clip
                for clip in clips_on(copy, "audio", item.track)
            }
            clip = here.get(item.start)
            if clip is None:
                raise ResolveError(f"the copy holds no clip at {item.label}")
            source = (whole(clip.GetSourceStartFrame()), whole(clip.GetSourceEndFrame()))
            if whole(clip.GetDuration()) != item.length or source != (
                item.source_start,
                item.source_end,
            ):
                raise ResolveError(f"the clip of the copy at {item.label} differs from the plan")
            found[item.label] = clip
        return found

    def _add_tracks(self, copy: Timeline, moves: tuple[TrackMove, ...]) -> None:
        """Always with the subtype, read back: a track added without one reads mono (measured)."""
        for move in moves:
            require(copy.AddTrack("audio", move.after), f"add A{move.to} as {move.after}")
            count = self._whole(copy.GetTrackCount("audio"), "the number of audio tracks")
            if count != move.to:
                raise ResolveError(f"adding A{move.to} took the audio track count to {count}")
            check_subtype(copy, move.to, move.after)
        LOG.info("added %d audio track(s) to the copy", len(moves))

    def _append(
        self, copy: Timeline, moved: MovedItem, old: TimelineItem, origin: int
    ) -> TimelineItem:
        """An audio-only append; its source range counts timeline frames, end exclusive."""
        item = moved.item
        pool_clip = old.GetMediaPoolItem()
        if pool_clip is None:
            raise ResolveError(f"the copy's clip at {item.label} names no pool clip")
        info: AppendClipInfo = {
            "mediaPoolItem": pool_clip,
            "startFrame": item.source_start,
            "endFrame": item.source_end,
            "mediaType": AUDIO_ONLY,
            "trackIndex": moved.to,
            "recordFrame": origin + item.start,
        }
        answer = self._session.pool.AppendToTimeline([info])
        if not isinstance(answer, list) or len(answer) != 1 or answer[0] is None:
            raise ResolveError(f"Resolve placed {len(answer or [])} item(s) for {item.label}")
        # Placement is read from the target track's list, the call measured to report it.
        for clip in clips_on(copy, "audio", moved.to):
            if whole(clip.GetStart()) == origin + item.start:
                if not self._length_fits(clip, pool_clip, item.length, copy):
                    raise ResolveError(
                        f"{moved.to_label} landed {quoted(clip.GetDuration())} frames long, "
                        f"the plan says {item.length}"
                    )
                return clip
        raise ResolveError(f"{item.label} did not land on A{moved.to} at frame {item.start}")

    @staticmethod
    def _length_fits(
        clip: TimelineItem, pool_clip: MediaPoolItem, planned: int, copy: Timeline
    ) -> bool:
        """Exact, except one frame short for a clip whose rate is not the timeline's: Resolve
        rounds the length of such a clip on a re-append (25 fps clip on 24: 46 planned, 45)."""
        landed = whole(clip.GetDuration())
        if landed == planned:
            return True
        try:
            clip_rate = float(str(pool_clip.GetClipProperty("FPS")))
            timeline_rate = float(str(cast(_RateSetting, copy).GetSetting("timelineFrameRate")))
        except ValueError:
            return False
        return landed == planned - 1 and abs(clip_rate - timeline_rate) > RATE_TOLERANCE

    @staticmethod
    def _carry(clip: TimelineItem, moved: MovedItem) -> None:
        item, label = moved.item, moved.to_label
        for key, value in item.keys.items():
            if key == "AudioVolume":
                set_volume(clip, value, label)
            else:
                set_audio_key(clip, key, value, label)
        if item.fades != Fades():
            set_fades(clip, item.fades, label)
        if not item.enabled:
            switch_off(clip, label)

    def _finish(
        self,
        copy: Timeline,
        plan: RetypePlan,
        request: RetypeRequest,
        fresh: Mapping[str, TimelineItem],
    ) -> RetypeResult:
        """Reads again after the save, which has lost fades before (ledger
        audio-fades-lost-after-later-edit), and audits every track the retype touched."""
        problems: list[str] = []
        fades = {label: _fades_of(clip) for label, clip in fresh.items()}
        for moved in plan.items:
            read = fades[moved.item.label]
            if read != moved.item.fades:
                problems.append(
                    f"{moved.to_label} reads fades {_shown(read)} after the save, the plan "
                    f"copies {_shown(moved.item.fades)}"
                )
        for move in plan.tracks:
            layout = copy.GetTrackSubType("audio", move.to)
            if str(layout).lower() != move.after:
                problems.append(
                    f"A{move.to} reads {quoted(layout)} after the save, not {move.after}"
                )
        origin = self._whole(copy.GetStartFrame(), "the start frame of the copy")
        problems += audio_problems(
            copy, origin, self._expected(plan, fresh), max_tracks=plan.tracks[-1].to
        )
        untested = [*plan.notes, MAPPING_NOTE]
        if any(_uneven(moved.item.fades) for moved in plan.items):
            untested.append(UNEQUAL_FADES)
        if problems:
            LOG.warning("the retype left %d problem(s) on %r", len(problems), request.copy)
        else:
            LOG.info("retyped %d track(s) on %r", len(plan.tracks), request.copy)
        return RetypeResult(
            utc_stamp_at(self._clock()), request, plan, fades, tuple(problems), tuple(untested)
        )

    @staticmethod
    def _expected(plan: RetypePlan, fresh: Mapping[str, TimelineItem]) -> list[ExpectedTrack]:
        """The old tracks switched off, and the new ones playing as the old ones did, each at the
        length it landed with, which _append has already held to the plan."""
        tracks = []
        for move in plan.tracks:
            items = [moved.item for moved in plan.items if moved.to == move.to]
            old = tuple(ExpectedItem(each.start, each.length, muted=True) for each in items)
            new = tuple(
                ExpectedItem(
                    each.start,
                    whole(fresh[each.label].GetDuration()),
                    gain_db=each.keys.get("AudioVolume", 0.0),
                    fades=each.fades,
                    muted=not each.enabled,
                )
                for each in items
            )
            tracks.append(ExpectedTrack(move.track, f"A{move.track}, the old track", old))
            tracks.append(ExpectedTrack(move.to, f"A{move.to}, rebuilt from A{move.track}", new))
        return tracks
