"""Windows of a take that is made against a sound: each plays where that sound reaches it."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.package_takes import Take
from dramakit.tolerance import EPSILON


@dataclass(frozen=True)
class SyncedTo:
    """The words that name the sound a take is made against in a message."""

    # Follows "to keep", as in "the song".
    keeps: str
    # Follows "anchored at 8 s", as in "of the song".
    anchored: str


SONG = SyncedTo("the song", "of the song")
BASE = SyncedTo("the sound of its anchor", "on the timeline")


def windows_out_of_time(
    package: Package,
    take: Take,
    anchor: float,
    frame: float,
    places: dict[str, str],
    to: SyncedTo,
) -> list[Issue]:
    """The windows of a take that play off its anchor by more than one frame: a window shows the
    take from its `in_s`, so it keeps the take in time when it starts that long after the anchor.
    """
    return [
        _out_of_time(places, take, window, anchor, frame, to)
        for window in package.takes.windows_of(take.shot)
        if abs(window.aligned_s - anchor) > frame + EPSILON
    ]


def _out_of_time(
    places: dict[str, str], take: Take, window: Take, anchor: float, frame: float, to: SyncedTo
) -> Issue:
    path = f"{places[window.shot.id]}.in_s"
    due = anchor + window.in_s
    return Issue(
        path,
        f"Shot {window.shot.id} shows the take of {take.shot.id} from {seconds(window.in_s)}, so "
        f"it must play at {seconds(due)} to keep {to.keeps} in time, but it plays at "
        f"{seconds(window.start_s)}.",
        f"{path} is {num(window.in_s)} and the shot starts at {num(window.start_s)} s; the take "
        f"of {take.shot.id} is anchored at {num(anchor)} s {to.anchored}, and a window keeps the "
        f"anchor within one frame, {num(round(frame, 4))} s",
        FixKind.CREATIVE,
        f"Play the shot at {seconds(due)}, or start its window at "
        f"{seconds(window.start_s - anchor)} of the take.",
    )
