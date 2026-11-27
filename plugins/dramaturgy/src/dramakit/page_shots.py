"""The shot cards of the review page: where each shot plays, what it shows and what it is made
from, with the newest sketch of it and the findings that stand on it."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dramakit.export_text import seconds_of
from dramakit.package import NarrationLine, Package, Shot
from dramakit.review_page_io import ReviewFolder
from dramakit.shot_states import is_replaced, plate_ids, states_of
from dramakit.shot_subjects import subjects_of
from dramakit.text import one_line

LOG = logging.getLogger(__name__)

SKETCHES = "sketches"
_SKETCH = re.compile(r"(?P<shot>.+)-t(?P<n>[1-9][0-9]*)\.(?:png|jpe?g|webp)", re.IGNORECASE)
_NO_ACTION = "No action is written for this shot."

Card = dict[str, object]


def refs_of(package: Package, shot: Shot) -> tuple[str, ...]:
    """The assets a shot is made from: the plates of the subjects it shows, worn looks included,
    and the pictures it opens and closes on. A state plate stands in for the old plates of its
    character from the shot after the state starts, and is no plate of anyone before that.
    """
    subjects = subjects_of(package, shot)
    wanted = {*subjects.ids, *(look.id for look in subjects.looks.values())}
    sending = tuple(each for each in states_of(package, shot) if each.sends_plate)
    state_plates = plate_ids(package)
    found = [
        asset.id
        for asset in package.assets
        if asset.subject_id in wanted
        and asset.id not in state_plates
        and not is_replaced(package, asset, sending)
    ]
    found.extend(each.plate for each in sending)
    for frame in (shot.first_frame, shot.last_frame):
        if frame is not None and frame not in found:
            found.append(frame)
    return tuple(found)


def newest_sketches(folder: ReviewFolder) -> dict[str, Path]:
    """The sketch with the highest attempt number of each shot, as `<shot>-tN` names them."""
    newest: dict[str, tuple[int, Path]] = {}
    where = folder.root / SKETCHES
    for file in sorted(where.iterdir()) if where.is_dir() else ():
        match = _SKETCH.fullmatch(file.name)
        if match is None or not file.is_file():
            continue
        shot, attempt = match.group("shot"), int(match.group("n"))
        if shot not in newest or attempt > newest[shot][0]:
            newest[shot] = (attempt, file)
    return {shot: file for shot, (_, file) in newest.items()}


@dataclass(frozen=True)
class ShotCards:
    """The cards of a package's shots in play order, and the shots that have no place to show."""

    cards: list[Card]
    # Needs of the page: an insert with no anchor to hang on cannot be drawn anywhere.
    unplaced: list[dict[str, object]]


def shot_cards(
    package: Package, folder: ReviewFolder, badges: Mapping[str, Sequence[Card]]
) -> ShotCards:
    sketches = newest_sketches(folder)
    lines: dict[str, list[NarrationLine]] = {}
    for line in package.narration:
        lines.setdefault(line.shot_id, []).append(line)
    cards: list[Card] = []
    unplaced: list[dict[str, object]] = []
    for shot in package.in_play_order():
        fault = package.timeline.placement_fault(shot)
        if fault is not None:
            text = f"Shot {shot.id} is left off the page: it {fault}."
            unplaced.append({"level": "warning", "text": text})
            continue
        card = _card(package, shot, lines.get(shot.id, []))
        if shot.id in sketches:
            card["sketch"] = folder.link(sketches[shot.id])
        card["findings"] = list(badges.get(shot.id, ()))
        cards.append(card)
    LOG.debug("%s: %d shot cards, %d unplaced", package.package_id, len(cards), len(unplaced))
    return ShotCards(cards, unplaced)


def _card(package: Package, shot: Shot, lines: Sequence[NarrationLine]) -> Card:
    start = package.timeline.start_of(shot)
    card: Card = {
        "id": shot.id,
        "scene_id": shot.scene_id,
        "order": shot.order,
        "track": "V2" if shot.is_insert else "V1",
        "start_s": seconds_of(start),
        "end_s": seconds_of(start + shot.planned_s),
        "origin": shot.origin.value,
        "text": one_line(shot.action) if shot.action and shot.action.strip() else _NO_ACTION,
    }
    beat = None if shot.beat_id is None else package.beat(shot.beat_id)
    optional: dict[str, object | None] = {
        "beat_id": shot.beat_id,
        "act": None if beat is None else beat.act,
        "insert_over": shot.insert_over,
        "camera": _camera(shot),
        "line": _line(lines),
        "window": _window(package, shot),
    }
    card.update({name: value for name, value in optional.items() if value is not None})
    subjects = subjects_of(package, shot)
    card["characters"] = [character.id for character in subjects.characters]
    card["props"] = [prop.id for prop in subjects.props]
    if subjects.location is not None:
        card["location"] = subjects.location.id
    card["refs"] = list(refs_of(package, shot))
    if states := _states(package, shot):
        card["states"] = states
    return card


def _states(package: Package, shot: Shot) -> list[dict[str, str]]:
    """The states with a plate that the characters of the shot are in, and whether it starts one."""
    cards = []
    for each in states_of(package, shot):
        card = {"subject": each.started.subject, "state": each.started.state}
        card.update(role="starts") if each.starts else card.update(role="holds", plate=each.plate)
        cards.append(card)
    return cards


def _camera(shot: Shot) -> dict[str, str] | None:
    camera = shot.camera
    if camera is None:
        return None
    named = {"size": camera.size, "angle": camera.angle, "movement": camera.movement}
    kept = {name: one_line(value) for name, value in named.items() if value and value.strip()}
    return kept or None


def _line(lines: Sequence[NarrationLine]) -> dict[str, str] | None:
    """The words of a shot as one line; a speaker is named only when one speaks them all."""
    if not lines:
        return None
    line = {"text": one_line(" ".join(each.text for each in lines))}
    speakers = {each.speaker_ref for each in lines}
    speaker = speakers.pop() if len(speakers) == 1 else None
    if speaker is not None:
        line["speaker"] = speaker
    return line


def _window(package: Package, shot: Shot) -> dict[str, object] | None:
    """The stretch of a take a shot shows, when it shows a part of one or another shot's take."""
    takes = package.takes
    if takes.fault_of(shot) is not None:
        return None
    take = takes.of(shot)
    if not take.is_reuse and shot.in_s is None and shot.out_s is None:
        return None
    return {"from": take.owner.id, "in_s": seconds_of(take.in_s), "out_s": seconds_of(take.out_s)}
