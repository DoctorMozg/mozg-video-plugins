"""SHT-082: a shot that shows what holds a subject places the subject too."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping

from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_ids import Reference, dangling
from dramakit.place_setting import plates_of_place, setting_of
from dramakit.shot_positions import Held, walk_positions
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def positions(subject: Subject) -> list[Issue]:
    """SHT-082: a position names real subjects and a real holder, a clear undoes a position that
    was set, and a shot that shows a holder shows the subjects it holds.
    """
    package = subject.package
    if not any(shot.positions for shot in package.shots):
        raise Unavailable("no shot of the package records a position")
    walk = walk_positions(package)
    issues = [
        *dangling(_references(package)),
        *_unset(package, walk.unset_clears),
        *_held_but_not_placed(subject, walk.on_arrival),
    ]
    LOG.debug("%s: %d faults of positions", package.package_id, len(issues))
    return issues


def _references(package: Package) -> Iterator[Reference]:
    subjects = (*(each.id for each in package.characters), *(each.id for each in package.props))
    holders = (
        *(each.id for each in package.characters),
        *(each.id for each in package.props),
        *(each.id for each in package.assets if each.place_view is not None),
    )
    for index, shot in enumerate(package.shots):
        for place, entry in enumerate(shot.positions):
            where = f"shots[{index}].positions[{place}]"
            yield Reference(
                f"{where}.id",
                f"Shot {shown(shot.id)} places the subject",
                entry.id,
                subjects,
                "characters[].id and props[].id",
                "is no character and no prop of the package",
            )
            if entry.by is not None:
                yield Reference(
                    f"{where}.by",
                    f"Shot {shown(shot.id)} holds the subject in",
                    entry.by,
                    holders,
                    "characters[].id, props[].id and assets[].id with a place_view",
                    "is no character, no prop and no place view of the package",
                )


def _unset(package: Package, unset: tuple[tuple[int, int], ...]) -> Iterator[Issue]:
    for index, place in unset:
        shot = package.shots[index]
        entry = shot.positions[place]
        path = f"shots[{index}].positions[{place}].clears"
        yield Issue(
            path,
            f"Shot {shown(shot.id)} clears the position of {shown(entry.id)}, which no earlier "
            "shot of the scene set.",
            f"{path} is true, and no shot before shots[{index}] in scene {shown(shot.scene_id)} "
            f"has a positions entry for {shown(entry.id)}",
            FixKind.CREATIVE,
            f"Set the position of {shown(entry.id)} in the shot where the subject gets there, or "
            "take the clear out.",
        )


def _held_but_not_placed(
    subject: Subject, on_arrival: Mapping[int, tuple[Held, ...]]
) -> Iterator[Issue]:
    package = subject.package
    scenes = {scene.id: scene.location_id for scene in package.scenes}
    for index, shot in enumerate(package.shots):
        held = on_arrival.get(index, ())
        if not held:
            continue
        shown_holders = _holders_in(subject, shot, scenes.get(shot.scene_id))
        entering = {entry.id for entry in shot.positions}
        listed = {*shot.characters, *shot.props}
        for each in held:
            if each.by in shown_holders and each.subject not in listed | entering:
                yield _issue(package, index, shot, each)


def _holders_in(subject: Subject, shot: Shot, place: str | None) -> set[str]:
    """The characters and props the shot lists and the place view it is staged from."""
    found = {*shot.characters, *shot.props}
    if place is not None:
        plates = plates_of_place(subject.package, place)
        if plates:
            sent = setting_of(plates, shot, subject.catalog.families)
            found |= {each.id for each in sent.plates if each.place_view is not None}
    return found


def _issue(package: Package, index: int, shot: Shot, held: Held) -> Issue:
    is_prop = held.subject in {each.id for each in package.props}
    path = f"shots[{index}].{'props' if is_prop else 'characters'}"
    holder = "who" if held.by in {each.id for each in package.characters} else "which"
    return Issue(
        path,
        f"Shot {shown(shot.id)} shows {shown(held.by or '')}, {holder} holds {shown(held.subject)} "
        f"since shot {shown(held.since)} ({held.at}), and does not place {shown(held.subject)}.",
        f"{path} does not list {shown(held.subject)}, and shot {shown(held.since)} sets the "
        f"position of {shown(held.subject)} by {shown(held.by or '')} in scene "
        f"{shown(shot.scene_id)} without a later shot that changes or clears it",
        FixKind.CREATIVE,
        f"List {shown(held.subject)} in the shot, as the picture shows it {held.at}, or move or "
        "clear it in an earlier shot, or show the holder in a shot that is not in its scene.",
    )
