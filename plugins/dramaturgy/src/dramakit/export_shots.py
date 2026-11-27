"""The shots of a manifest: one entry for each shot of the package, in the order they play."""

from __future__ import annotations

import logging

from dramakit.errors import Unavailable
from dramakit.export_context import ExportContext
from dramakit.export_model import Entry, IdBook, JsonObject
from dramakit.export_text import seconds_of, text_or_none
from dramakit.footage_ranges import RANGE_SLACK_S
from dramakit.package import Shot
from dramakit.package_take_windows import window_faults
from dramakit.package_terms import Origin, Transition
from dramakit.shot_list import ListedShot, paths_by_id
from dramakit.subject import Subject
from dramakit.take_frames import frame_s
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def build_shots(ctx: ExportContext) -> tuple[Entry, ...]:
    """The shot entries in play order; a shot with a problem is left out and the problem told."""
    return _Shots(ctx).build()


class _Shots:
    def __init__(self, ctx: ExportContext) -> None:
        self._ctx = ctx
        self._ids = IdBook("shot", ctx.tally)
        self._places = {listed.shot.id: place for place, listed in enumerate(ctx.index.shots)}
        self._paths = paths_by_id(ctx.package)
        self._frame = frame_s(ctx.subject)
        self._order_owners: dict[int, str] = {}
        main_line = ctx.package.timeline.main_line
        # The first shot of the piece joins nothing, wherever the inserts over it are listed.
        self._opening = main_line[0].id if main_line else None
        self._inserts = {listed.shot.id for listed in ctx.index.shots if listed.shot.is_insert}
        self._takes_run_long = _takes_run_long(ctx.subject)
        # Only a piece reframed for other aspects needs to say what a crop keeps.
        self._reframed = bool(ctx.brief.aspects)
        self._products = frozenset(prop.id for prop in ctx.package.props if prop.product)

    def build(self) -> tuple[Entry, ...]:
        made = [self._entry(place, listed) for place, listed in enumerate(self._ctx.index.shots)]
        entries = tuple(entry for entry in made if entry is not None)
        LOG.info("%d of %d shots have a manifest entry", len(entries), len(made))
        return entries

    def _entry(self, place: int, listed: ListedShot) -> Entry | None:
        shot, tally = listed.shot, self._ctx.tally
        before = tally.problem_count
        self._ids.claim(shot.id, listed.path)
        self._claim_order(shot, listed.path)
        data: JsonObject = {
            "shot_id": shot.id,
            "scene_id": shot.scene_id,
            "order": shot.order,
            "origin": shot.origin.value,
            "status": "planned",
            "planned_s": shot.planned_s,
        }
        data.update(self._source(listed))
        data.update(self._placement(listed))
        if shot.fills is not None:
            data["fills"] = shot.fills.after
        data.update(self._joint(listed))
        data.update(self._continuity(place, listed))
        if shot.key is not None:
            data["key"] = shot.key.value
        # animkit renders silent takes, so a bind that expected their sound would refuse them.
        data["audio_content"] = shot.take_sound.value
        if self._made_against_the_song(shot):
            data["song_sync"] = True
        data["criticality"] = shot.criticality.value
        data["fallback"] = shot.fallback.value
        kept = self._kept_in_frame(shot)
        if kept:
            data["keep_in_frame"] = kept
        return None if tally.problem_count > before else Entry(listed.path, data)

    def _kept_in_frame(self, shot: Shot) -> list[str]:
        """What a crop for another aspect keeps: the faces of a shot with characters, and the
        product of a packshot or of a shot that lists it."""
        if not self._reframed:
            return []
        kept = ["faces"] if shot.characters else []
        if shot.packshot or self._products & set(shot.props):
            kept.append("product")
        return kept

    def _made_against_the_song(self, shot: Shot) -> bool:
        """Whether the take a shot shows is made against the song: its own, or the take of the shot
        it reuses, since every window of that take keeps the song's time.
        """
        if shot.origin is not Origin.GENERATED:
            return False
        return self._ctx.package.takes.owner_of(shot).song_sync

    def _claim_order(self, shot: Shot, path: str) -> None:
        owner = self._order_owners.setdefault(shot.order, path)
        if owner != path:
            self._ctx.tally.problem(
                f"{path}.order", f"order {shot.order} is also the order of {owner}"
            )

    def _placement(self, listed: ListedShot) -> JsonObject:
        """Where an insert plays: over its anchor, at_s after it starts, and what it does to the
        sound under it. The sound is always written, so a reader needs no default for it.
        """
        shot, tally = listed.shot, self._ctx.tally
        if not shot.is_insert:
            return {}
        timeline = self._ctx.package.timeline
        fault = timeline.placement_fault(shot)
        if fault is not None:
            tally.problem(f"{listed.path}.insert_over", f"shot {shot.id} {fault}")
            return {}
        overrun = timeline.overrun_s(shot)
        if overrun > self._frame + EPSILON:
            tally.problem(
                f"{listed.path}.at_s",
                f"the insert would end {overrun:g} s after the piece ends, and an insert adds no "
                "time",
            )
        return {
            "insert_over": shot.insert_over,
            "at_s": seconds_of(shot.at_s or 0.0),
            "insert_sound": shot.insert_sound.value,
        }

    def _joint(self, listed: ListedShot) -> JsonObject:
        """How a shot joins the one before it: an insert by a cut, and the first shot by nothing."""
        shot = listed.shot
        if shot.is_insert:
            if shot.transition is Transition.CONTINUOUS:
                self._ctx.tally.problem(
                    f"{listed.path}.transition", "an insert joins by a cut, not by a continuation"
                )
            return {"transition_in": Transition.CUT.value}
        if shot.id == self._opening:
            return {}
        return {"transition_in": (shot.transition or Transition.CUT).value}

    def _continuity(self, place: int, listed: ListedShot) -> JsonObject:
        name = listed.shot.continuity_from
        if name is None:
            return {}
        where = f"{listed.path}.continuity_from"
        if listed.shot.is_insert:
            self._ctx.tally.problem(where, "an insert continues from no shot")
        elif name == listed.shot.id:
            self._ctx.tally.problem(where, "a shot cannot continue from itself")
        elif name not in self._places:
            self._ctx.tally.problem(where, f"names {name}, which is no shot")
        elif name in self._inserts:
            self._ctx.tally.problem(where, f"continues from {name}, which is an insert")
        elif self._places[name] >= place:
            self._ctx.tally.problem(where, f"continues from {name}, which does not play before it")
        else:
            return {"continuity_from": name}
        return {}

    def _source(self, listed: ListedShot) -> JsonObject:
        """Where the picture of a shot comes from: a stretch of a clip, or a note for the editor."""
        shot = listed.shot
        if shot.origin is Origin.GENERATED:
            return self._take(listed)
        if shot.origin is Origin.FOOTAGE:
            return self._stretch(listed)
        if shot.origin in (Origin.STILL, Origin.TITLE):
            note = text_or_none(shot.action)
            if note is not None:
                return {"note": note}
        return {}

    def _take(self, listed: ListedShot) -> JsonObject:
        """The stretch of a take that a generated shot plays, and whose take it is when not its own.
        A take asked longer, or from a generator whose takes run long, states its window too.
        """
        shot, package, tally = listed.shot, self._ctx.package, self._ctx.tally
        fault = package.takes.fault_of(shot)
        if fault is not None:
            # An insert with no anchor is told at insert_over by `_placement`, not here.
            if package.timeline.placement_fault(shot) is None:
                tally.problem(f"{listed.path}.take_from", f"shot {shot.id} {fault}")
            return {}
        take = self._ctx.takes.of(shot)
        if not (
            shot.is_reuse
            or shot.take_s is not None
            or shot.in_s is not None
            or shot.out_s is not None
            or take.handles.total_s
            or self._takes_run_long
        ):
            return {}
        for fault_found in window_faults(listed, take, self._paths, self._frame):
            tally.problem(fault_found.path, fault_found.message)
        window: JsonObject = {"in_s": seconds_of(take.in_s), "out_s": seconds_of(take.out_s)}
        return {"take_from": shot.take_from, **window} if shot.is_reuse else window

    def _stretch(self, listed: ListedShot) -> JsonObject:
        shot, tally, path = listed.shot, self._ctx.tally, listed.path
        if shot.clip_id is None or shot.in_s is None or shot.out_s is None:
            tally.problem(path, "a footage shot names its clip_id, in_s and out_s")
            return {}
        clip = self._ctx.package.clip(shot.clip_id)
        first, last = shot.in_s, shot.out_s
        # SHT-023's slack, so a cut that check passes is not refused here: 8.2 - 3.2 is not 5.
        if clip is None:
            tally.problem(
                f"{path}.clip_id", f"names {shot.clip_id}, which is no clip of the footage"
            )
        elif last > clip.duration_s + RANGE_SLACK_S:
            tally.problem(
                f"{path}.out_s",
                f"out_s {last:g} is past the end of {clip.id}, which lasts {clip.duration_s:g} s",
            )
        if last <= first:
            tally.problem(f"{path}.out_s", f"out_s {last:g} is not after in_s {first:g}")
        elif last - first < shot.planned_s - RANGE_SLACK_S:
            tally.problem(
                f"{path}.out_s",
                f"the stretch {first:g} to {last:g} s lasts {last - first:g} s, "
                f"and the shot is planned for {shot.planned_s} s",
            )
        stretch: JsonObject = {
            "clip_id": shot.clip_id,
            "in_s": seconds_of(first),
            "out_s": seconds_of(last),
        }
        if clip is not None and clip.graded:
            stretch["graded"] = True
        return stretch


def _takes_run_long(subject: Subject) -> bool:
    """Whether the generator of the brief states measured output lengths: its takes come back
    longer than asked, so even a shot that plays all of its take is cut to its planned length.
    """
    try:
        lengths = subject.generator.output_lengths
    except Unavailable as unknown:
        LOG.debug("%s: no measured take lengths: %s", subject.package.package_id, unknown)
        return False
    return lengths is not None
