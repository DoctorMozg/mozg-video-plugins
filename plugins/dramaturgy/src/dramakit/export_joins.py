"""The joints of the takes of a package: each cut within a scene, each continuous joint and the cut
into and out of each insert, with the window of each side placed inside its take.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise

from dramakit.export_anchors import outfit_worn
from dramakit.export_model import JsonObject
from dramakit.export_shows import light_entries, lights_seen
from dramakit.export_text import seconds_of, text_or_none
from dramakit.ledger_joins import continuous_joins
from dramakit.package import Location, Package, Shot
from dramakit.package_takes import Take, Takes
from dramakit.package_terms import StateScope, Transition
from dramakit.shot_list import main_line
from dramakit.shot_picture import PictureKind, picture_of
from dramakit.shot_subjects import subjects_of
from dramakit.state_scope import scope_of

LOG = logging.getLogger(__name__)


class Side(StrEnum):
    """Where the shot of one side of a joint stands: it ends there, or it starts there."""

    BEFORE = "before"
    AFTER = "after"


@dataclass(frozen=True, kw_only=True)
class JoinSide:
    """One side of a joint: the request whose take it is, the shot, and the point in that take."""

    request: str
    shot: Shot
    side: Side
    at_s: float
    place: Location | None

    def as_dict(self, joint: Joint, other: JoinSide) -> JsonObject:
        """The entry of this side as the generation-plan contract states it."""
        entry: JsonObject = {
            "id": joint.id,
            "with": other.request,
            "shot": self.shot.id,
            "with_shot": other.shot.id,
            "side": self.side.value,
            "kind": joint.kind.value,
            "at_s": seconds_of(self.at_s),
            "scene": self.shot.scene_id,
        }
        if joint.carried:
            entry["carried"] = list(joint.carried)
        staging = self.shot.staging
        side = None if staging is None else staging.camera_side
        if side is not None:
            entry["axis"] = side.value
        if lights := lights_seen(self.place, side):
            entry["light"] = light_entries(lights)
        return entry


@dataclass(frozen=True, kw_only=True)
class Joint:
    """Two takes that meet on screen, and what must carry across from the earlier to the later."""

    id: str
    kind: Transition
    before: JoinSide
    after: JoinSide
    carried: tuple[str, ...]

    def entries(self) -> tuple[tuple[str, JsonObject], tuple[str, JsonObject]]:
        """Each side's entry with the request that carries it, the earlier side first."""
        return (
            (self.before.request, self.before.as_dict(self, self.after)),
            (self.after.request, self.after.as_dict(self, self.before)),
        )


def joints_of(package: Package, requests: Mapping[str, str], takes: Takes) -> tuple[Joint, ...]:
    """The joints between the takes of two requests, in play order, at the seconds of `takes`.
    `requests` maps the id of the shot that makes a take to the id of its request; a shot with no
    take or no request has none.
    """
    builder = _Builder(package, requests, takes)
    found = tuple(builder.joints())
    LOG.debug("%s: %d joints between takes", package.package_id, len(found))
    return found


def joins_by_request(joints: Sequence[Joint]) -> dict[str, list[JsonObject]]:
    """The join entries each request carries, in the order of the joints."""
    found: dict[str, list[JsonObject]] = {}
    for joint in joints:
        for request, entry in joint.entries():
            found.setdefault(request, []).append(entry)
    return found


class _Builder:
    def __init__(self, package: Package, requests: Mapping[str, str], takes: Takes) -> None:
        self._package = package
        self._requests = requests
        self._takes = takes

    def joints(self) -> Iterator[Joint]:
        played = main_line(self._package)
        continued = {join.later.position: join.earlier for join in continuous_joins(played)}
        for earlier, later in pairwise(played):
            source = continued.get(later.position)
            if source is not None:
                yield from self._joint(source.shot, later.shot, Transition.CONTINUOUS)
            elif (
                later.shot.transition is not Transition.CONTINUOUS
                and earlier.shot.scene_id == later.shot.scene_id
            ):
                yield from self._joint(earlier.shot, later.shot, Transition.CUT)
        for shot in self._package.in_play_order():
            if shot.is_insert:
                yield from self._insert(shot)

    def _joint(self, earlier: Shot, later: Shot, kind: Transition) -> Iterator[Joint]:
        before, after = self._take(earlier), self._take(later)
        if before is None or after is None:
            return
        yield self._made(
            f"{earlier.id}-to-{later.id}",
            kind,
            self._side(before, Side.BEFORE, before.out_s),
            self._side(after, Side.AFTER, after.in_s),
            ended=True,
        )

    def _insert(self, insert: Shot) -> Iterator[Joint]:
        """The cut into an insert and the cut back to its anchor, each where the anchor is on
        screen: an insert at the start of its anchor has no cut in, one that runs to its end no
        cut back.
        """
        anchor = self._package.shot(insert.insert_over or "")
        if anchor is None:
            return
        shown, base = self._take(insert), self._take(anchor)
        if shown is None or base is None:
            return
        cut_in = base.in_s + (insert.at_s or 0.0)
        cut_out = cut_in + insert.planned_s
        if cut_in > base.in_s:
            yield self._made(
                f"{anchor.id}-to-{insert.id}",
                Transition.CUT,
                self._side(base, Side.BEFORE, cut_in),
                self._side(shown, Side.AFTER, shown.in_s),
                ended=False,
            )
        if cut_out < base.out_s:
            yield self._made(
                f"{insert.id}-to-{anchor.id}",
                Transition.CUT,
                self._side(shown, Side.BEFORE, shown.out_s),
                self._side(base, Side.AFTER, cut_out),
                ended=True,
            )

    def _take(self, shot: Shot) -> Take | None:
        """The take a shot shows, if a request makes it; footage, stills and titles have none."""
        if self._takes.fault_of(shot) is not None:
            return None
        take = self._takes.of(shot)
        if take.owner.id not in self._requests:
            LOG.debug("shot %s has no request for its take, so it joins nothing", shot.id)
            return None
        return take

    def _side(self, take: Take, side: Side, at_s: float) -> JoinSide:
        return JoinSide(
            request=self._requests[take.owner.id],
            shot=take.shot,
            side=side,
            at_s=at_s,
            place=subjects_of(self._package, take.shot).location,
        )

    def _made(
        self, name: str, kind: Transition, before: JoinSide, after: JoinSide, *, ended: bool
    ) -> Joint:
        """`ended` says the earlier shot reaches its out point, so its end state is on screen."""
        return Joint(
            id=name,
            kind=kind,
            before=before,
            after=after,
            carried=_carried(self._package, before.shot, after.shot, ended=ended),
        )


def _carried(package: Package, earlier: Shot, later: Shot, *, ended: bool) -> tuple[str, ...]:
    """The tracked states in scope, the clothes of each person and the props both shots show, and
    the end state of the earlier shot when it is on screen, in the words of the package.
    """
    one_scene = earlier.scene_id == later.scene_id
    states = [
        f"the {each.state} of {each.id} at level {each.level}"
        for each in earlier.tracked
        if one_scene or scope_of(each) is StateScope.FILM
    ]
    then = picture_of(package, earlier, PictureKind.TAKE)
    now = picture_of(package, later, PictureKind.TAKE)
    staying = {each.character.id for each in now.people}
    clothes = [
        f"{each.character.name} wears {wears}"
        for each in then.people
        if each.character.id in staying
        and (wears := outfit_worn(each.character, each.look)) is not None
    ]
    kept = {each.id for each in now.props}
    props = [each.name for each in then.props if each.id in kept]
    end = text_or_none(earlier.end_state) if ended else None
    return tuple(dict.fromkeys([*states, *clothes, *props, *([] if end is None else [end])]))
