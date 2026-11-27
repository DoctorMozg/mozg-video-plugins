"""Takes and windows: whose clip a shot shows, how long that clip is, which stretch of it plays
and where a clip made against the song sits in the song."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from dramakit.package_terms import Origin

if TYPE_CHECKING:
    from dramakit.package import Package, Shot

LOG = logging.getLogger(__name__)


class UnresolvedTake(ValueError):
    """A shot whose take cannot be told, with the reason worded to follow the shot's id."""


@dataclass(frozen=True)
class Handles:
    """Whole seconds asked before and after the stretch a shot plans to use, for a trim to choose
    from."""

    head_s: int = 0
    tail_s: int = 0

    @property
    def total_s(self) -> int:
        return self.head_s + self.tail_s


NO_HANDLES = Handles()
# What the handles of a shot are, told by the one who asks for the take; planned windows have none.
Layout = Callable[["Shot"], Handles]


@dataclass(frozen=True)
class Take:
    """The clip a shot shows and the stretch of it that plays. `owner` is the shot whose request
    makes the clip: the shot itself, unless it names another in `take_from`.
    """

    shot: Shot
    owner: Shot
    # What the generator is asked for: the owner's take_s, else its planned_s.
    length_s: float
    in_s: float
    out_s: float
    # Where `shot` starts on the timeline: after the main line before it, or over its anchor.
    start_s: float
    # The song second where the clip starts, for a clip made against the song; else None.
    anchor_s: float | None
    # The handles of the clip; in_s, out_s and length_s already count them.
    handles: Handles = NO_HANDLES

    @property
    def is_reuse(self) -> bool:
        return self.shot.take_from is not None

    @property
    def aligned_s(self) -> float:
        """The song second the clip would start at if this window kept the song in time."""
        return self.start_s - self.in_s


class Takes:
    """The takes of one package, told from its shots in the order they play."""

    def __init__(self, package: Package, layout: Layout | None = None) -> None:
        self._package = package
        self._layout = layout

    def start_of(self, shot: Shot) -> float:
        """Where a shot begins on the timeline; a shot the package lacks is refused."""
        return self._package.timeline.start_of(shot)

    def owner_of(self, shot: Shot) -> Shot:
        """The shot whose request makes the take `shot` shows: itself unless it names another in
        `take_from`. A name that is no shot leaves the shot as it is, since SHT-052 tells that.
        """
        if shot.take_from is None:
            return shot
        return self._package.shot(shot.take_from) or shot

    def fault_of(self, shot: Shot) -> str | None:
        """Why the shot has no take to show, worded to follow the id of the shot, or None. An
        insert that has no place on the timeline has none either.
        """
        return self._take_fault(shot) or self._package.timeline.placement_fault(shot)

    def _take_fault(self, shot: Shot) -> str | None:
        if shot.origin is not Origin.GENERATED:
            return f"is a {shot.origin.value} shot, which shows no generated take"
        name = shot.take_from
        if name is None:
            return None
        if name == shot.id:
            return "names itself in take_from"
        target = self._package.shot(name)
        if target is None:
            return f"names {name} in take_from, which is no shot of the package"
        if target.origin is not Origin.GENERATED:
            return (
                f"takes its take from {name}, a {target.origin.value} shot, which makes no request"
            )
        if target.take_from is not None:
            return (
                f"takes its take from {name}, which itself takes its take from "
                f"{target.take_from}; name {target.take_from} instead"
            )
        unplaced = self._package.timeline.placement_fault(target)
        return None if unplaced is None else f"takes its take from {name}, which {unplaced}"

    def of(self, shot: Shot) -> Take:
        """The take a shot shows; a shot that shows none raises UnresolvedTake."""
        fault = self.fault_of(shot)
        if fault is not None:
            raise UnresolvedTake(f"shot {shot.id} {fault}")
        owner = self.owner_of(shot)
        # A shot that takes its take from another has the owner's handles, which are none while
        # the owner has windows; see the layout.
        handles = NO_HANDLES if self._layout is None else self._layout(owner)
        inside, outside = _window_of(shot)
        anchor = None
        if owner.song_sync:
            anchor = self.start_of(owner) - _window_of(owner)[0] - handles.head_s
        return Take(
            shot=shot,
            owner=owner,
            length_s=owner.asked_s + handles.total_s,
            in_s=inside + handles.head_s,
            out_s=outside + handles.head_s,
            start_s=self.start_of(shot),
            anchor_s=anchor,
            handles=handles,
        )

    def windows_of(self, owner: Shot) -> tuple[Take, ...]:
        """Every window of the owner's take, in the order they play: the owner's own, then each
        shot that takes its take from it.
        """
        found = tuple(
            self.of(shot)
            for shot in self._package.in_play_order()
            if self.fault_of(shot) is None and self.owner_of(shot).id == owner.id
        )
        LOG.debug(
            "%s: %d windows of the take of %s", self._package.package_id, len(found), owner.id
        )
        return found


def _window_of(shot: Shot) -> tuple[float, float]:
    """The stretch of its take a shot shows: its in and out points, else the take from the start."""
    inside = 0.0 if shot.in_s is None else shot.in_s
    outside = inside + shot.planned_s if shot.out_s is None else shot.out_s
    return inside, outside
