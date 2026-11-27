"""Where each subject is as a shot starts: the positions the earlier shots of its scene set."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from dramakit.package import Package, Shot


@dataclass(frozen=True)
class Held:
    """A subject kept in a position by the shot that set it, until a later shot changes it."""

    subject: str
    at: str
    by: str | None
    # The id of the shot that set the position.
    since: str


@dataclass(frozen=True)
class Walk:
    """The positions in force as each shot starts, by the place of the shot in the shot list, and
    the clears that find no position to clear, as (shot place, entry place).
    """

    on_arrival: Mapping[int, tuple[Held, ...]]
    unset_clears: tuple[tuple[int, int], ...]


def _apply(held: dict[str, Held], shot: Shot) -> list[int]:
    """Applies the positions of the shot to `held`; returns the entry places of clears that find
    nothing to clear.
    """
    unset: list[int] = []
    for entry_place, entry in enumerate(shot.positions):
        if entry.clears:
            if held.pop(entry.id, None) is None:
                unset.append(entry_place)
        else:
            held[entry.id] = Held(entry.id, entry.at, entry.by, shot.id)
    return unset


def walk_positions(package: Package) -> Walk:
    """A position holds for the later shots of its scene, in play order, until a shot sets another
    for the subject or clears it, and it does not cross into another scene. An insert is told the
    positions in force at the shot it lies over, after that shot's own, and sets none for the
    shots that follow it.
    """
    shots = package.shots
    by_scene: dict[str, list[int]] = {}
    for place, shot in sorted(enumerate(shots), key=lambda each: each[1].order):
        if shot.insert_over is None:
            by_scene.setdefault(shot.scene_id, []).append(place)
    arrival: dict[int, tuple[Held, ...]] = {}
    unset: list[tuple[int, int]] = []
    after: dict[str, dict[str, Held]] = {}
    for places in by_scene.values():
        held: dict[str, Held] = {}
        for place in places:
            arrival[place] = tuple(held.values())
            unset.extend((place, entry) for entry in _apply(held, shots[place]))
            after[shots[place].id] = dict(held)
    for place, shot in enumerate(shots):
        if shot.insert_over is None:
            continue
        held = dict(_after(package, shot, after))
        arrival[place] = tuple(held.values())
        unset.extend((place, entry) for entry in _apply(held, shot))
    return Walk(MappingProxyType(arrival), tuple(unset))


def _after(package: Package, insert: Shot, after: dict[str, dict[str, Held]]) -> Mapping[str, Held]:
    """The positions in force once the shot under the insert has played, found through any chain
    of inserts over inserts.
    """
    host = insert
    seen = {insert.id}
    while host.insert_over is not None and host.insert_over not in seen:
        seen.add(host.insert_over)
        found = package.shot(host.insert_over)
        if found is None:
            return {}
        host = found
        if host.id in after:
            break
    return after.get(host.id, {})
