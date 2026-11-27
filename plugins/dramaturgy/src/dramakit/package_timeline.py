"""The timeline of a package: the shots that are not inserts play one after another and make
the runtime, and each insert sits over its anchor and adds no time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from dramakit.tolerance import EPSILON

if TYPE_CHECKING:
    from dramakit.package import Package, Shot


class UnplacedInsert(ValueError):
    """An insert with no place on the timeline, with the reason worded to follow the shot's id."""


class Timeline:
    """Where each shot of one package plays. Every start, every end and every sum of seconds is
    told here, so that a check never adds up the planned lengths of inserts by mistake.
    """

    def __init__(self, package: Package) -> None:
        self._package = package
        ordered = package.in_play_order()
        self._main_line = tuple(shot for shot in ordered if not shot.is_insert)
        self._starts: dict[str, float] = {}
        clock: float = 0
        for shot in self._main_line:
            self._starts.setdefault(shot.id, clock)
            clock += shot.planned_s
        self._runtime_s = clock
        for shot in ordered:
            if shot.insert_over is not None and self.placement_fault(shot) is None:
                # Only a main-line shot is an anchor, and `placement_fault` found this one.
                anchor_start = self._starts[shot.insert_over]
                self._starts.setdefault(shot.id, anchor_start + (shot.at_s or 0.0))

    @property
    def main_line(self) -> tuple[Shot, ...]:
        """The shots that are not inserts, in the order they play."""
        return self._main_line

    @property
    def runtime_s(self) -> float:
        """The seconds the main line plays, which is the length of the piece."""
        return self._runtime_s

    def main_line_of(self, scene_id: str) -> tuple[Shot, ...]:
        """The shots of a scene that are on the main line, in the order they play."""
        return tuple(shot for shot in self._main_line if shot.scene_id == scene_id)

    def placement_fault(self, shot: Shot) -> str | None:
        """Why an insert has no place on the timeline, worded to follow the id of the shot, or
        None for an insert with an anchor and for every shot that is not an insert.
        """
        name = shot.insert_over
        if name is None:
            return None
        if name == shot.id:
            return "is anchored to itself"
        anchor = self._package.shot(name)
        if anchor is None:
            return f"is anchored to {name}, which is no shot of the package"
        if anchor.is_insert:
            return f"is anchored to {name}, which is itself an insert"
        return None

    def start_of(self, shot: Shot) -> float:
        """Where a shot begins on the timeline: after the shots before it on the main line, or
        `at_s` after the start of its anchor for an insert.
        """
        fault = self.placement_fault(shot)
        if fault is not None:
            raise UnplacedInsert(f"shot {shot.id} {fault}")
        start = self._starts.get(shot.id)
        if start is None:
            raise ValueError(
                f"shot {shot.id!r} is not a shot of the package {self._package.package_id}"
            )
        return start

    def end_of(self, shot: Shot) -> float:
        """Where a shot ends on the timeline."""
        return self.start_of(shot) + shot.planned_s

    def overrun_s(self, shot: Shot) -> float:
        """Seconds a shot plays past the end of the piece, 0 for one that ends inside it."""
        return max(self.end_of(shot) - self._runtime_s, 0.0)

    def under(self, start_s: float, end_s: float) -> tuple[Shot, ...]:
        """The main-line shots that play at some moment of the span, in the order they play; a
        shot that only touches the span at its edge is not under it.
        """
        return tuple(
            shot
            for shot in self._main_line
            if self.start_of(shot) < end_s - EPSILON and self.end_of(shot) > start_s + EPSILON
        )

    def under_insert(self, shot: Shot) -> tuple[Shot, ...]:
        """The main-line shots an insert covers, in the order they play."""
        return self.under(self.start_of(shot), self.end_of(shot))
