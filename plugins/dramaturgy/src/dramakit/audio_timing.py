"""When things happen in a package: where each shot starts, and how long an overlay shows."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

from dramakit.export_text import seconds_of
from dramakit.package import NarrationLine, Overlay, Package, Shot, TimeRange
from dramakit.package_terms import OverlayKind
from dramakit.text import folded


class Placeable(Protocol):
    """What can sit on a shot: a cue or an overlay names the shot, or a range of the piece."""

    @property
    def shot_id(self) -> str | None: ...

    @property
    def range_s(self) -> TimeRange | None: ...


T = TypeVar("T", bound=Placeable)

# The slack the export gives a range at the edges of its shot; a range further out loses the shot.
PLACEMENT_TOLERANCE_S = 0.001


@dataclass(frozen=True)
class Placed:
    """A shot with the second it starts at, counted from the first shot of the piece."""

    shot: Shot
    start_s: float

    @property
    def end_s(self) -> float:
        return self.start_s + self.shot.planned_s

    def holds(self, span: TimeRange) -> bool:
        """Whether a range of the piece lies in the shot, give or take the slack of the export."""
        return (
            self.start_s - PLACEMENT_TOLERANCE_S <= span.start_s
            and span.end_s <= self.end_s + PLACEMENT_TOLERANCE_S
        )


class Timeline:
    """The shots of a package placed where they play: the main line one after another, each insert
    over its anchor. An insert with no anchor to sit over is left out; SHT-054 tells it.
    """

    def __init__(self, package: Package) -> None:
        timeline = package.timeline
        self.placed = tuple(
            Placed(shot, timeline.start_of(shot))
            for shot in package.in_play_order()
            if timeline.placement_fault(shot) is None
        )

    def place(self, shot_id: str | None, range_s: TimeRange | None) -> Placed | None:
        """Where a cue or an overlay sits: on the shot it names, else on the main-line shot that
        is playing when its range starts. A shot that does not exist is no place, and the range is
        not tried.
        """
        if shot_id is not None:
            return next((each for each in self.placed if each.shot.id == shot_id), None)
        if range_s is None:
            return None
        # The slack keeps a range that starts on a border of part seconds with the shot after it.
        return next(
            (
                each
                for each in self.placed
                if not each.shot.is_insert
                and each.start_s - PLACEMENT_TOLERANCE_S
                <= range_s.start_s
                < each.end_s - PLACEMENT_TOLERANCE_S
            ),
            None,
        )

    def on(self, placed: Placed, items: Iterable[T]) -> list[T]:
        """The items that sit on the shot, in the order they are given."""
        return [each for each in items if self.place(each.shot_id, each.range_s) == placed]


def line_starts(narration: Sequence[NarrationLine]) -> list[float | None]:
    """Seconds into its shot at which each narration line starts: a line that names `start_s` starts
    there, any other follows the line before it on its shot, and one after a line of unknown
    length has no known start (None).
    """
    cursor: dict[str, float | None] = {}
    starts: list[float | None] = []
    for line in narration:
        start = line.start_s if line.start_s is not None else cursor.get(line.shot_id, 0.0)
        starts.append(start)
        length = line.spoken_s
        cursor[line.shot_id] = None if start is None or length is None else start + length
    return starts


def shown_seconds(
    overlay: Overlay, placed: Placed | None, narration: Sequence[NarrationLine]
) -> float | None:
    """How long an overlay is on screen. A caption of a line on its shot shows as long as the
    voice, but not beyond the shot; any other overlay shows for its range, else for its shot.
    """
    if overlay.kind is OverlayKind.CAPTION and placed is not None:
        voice = _voice_of(overlay, narration)
        if voice is not None:
            return min(voice, placed.shot.planned_s)
    if overlay.range_s is not None:
        return seconds_of(overlay.range_s.end_s - overlay.range_s.start_s)
    return None if placed is None else placed.shot.planned_s


def _voice_of(overlay: Overlay, narration: Sequence[NarrationLine]) -> float | None:
    """The seconds of the voice for the line that the overlay writes out on the same shot."""
    for line in narration:
        if line.shot_id == overlay.shot_id and folded(line.text) == folded(overlay.text):
            return line.spoken_s
    return None
