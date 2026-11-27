"""What the judges of the shots read: each shot in play order, where it plays, its act, its beat
and its take, then every field of the shot as a path below the shot and the text it holds there.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from dramakit.errors import DramaError
from dramakit.export_text import seconds_of
from dramakit.package import Package, Shot
from dramakit.package_loader import read_package
from dramakit.review_text import field_text, leaf_lines, objects_of
from dramakit.shot_list import ListedShot, in_play_order
from dramakit.stages import require_parts

LOG = logging.getLogger(__name__)

# A timeline needs the beats, the scenes and the shots; later parts are read when they are there.
_NEEDS = require_parts("brief", "script.beats", "scenes", "shots")
BEAT_KEYS = ("function", "carried_by", "state_change")
_INDENT = "  "


def raw_shots(view: Mapping[str, object]) -> list[object]:
    """The shots as the package writes them, or an empty list before the shots are written."""
    shots = view.get("shots")
    return shots if isinstance(shots, list) else []


def raw_beats(view: Mapping[str, object]) -> dict[object, Mapping[str, object]]:
    """The beats as the package writes them, by id."""
    script = view.get("script")
    beats = script.get("beats") if isinstance(script, Mapping) else None
    return {beat.get("id"): beat for beat in objects_of(beats)}


def judged_package(view: Mapping[str, object]) -> Package | None:
    """The package read for its timeline, or None while it has no shot to place."""
    if not raw_shots(view):
        return None
    return read_package(view, "the package under review", needs=_NEEDS)


def act_of(package: Package, shot: Shot) -> int | None:
    beat = None if shot.beat_id is None else package.beat(shot.beat_id)
    return None if beat is None else beat.act


def shots_text(view: Mapping[str, object], package: Package | None, act: int | None = None) -> str:
    """One record per shot in play order, a blank line between; with `act`, the shots of that
    act and the one on either side of them. A package with no shot yet gives no text.
    """
    if package is None:
        if act is not None:
            raise DramaError(f"the package has no shot yet, so act {act} has none to show")
        return ""
    ordered = in_play_order(package)
    chosen = [(each, False) for each in ordered] if act is None else _of_act(package, ordered, act)
    shots, beats = raw_shots(view), raw_beats(view)
    records = [
        _record(package, each, shots[each.position], beats, context) for each, context in chosen
    ]
    LOG.info("wrote %d shot records%s", len(records), "" if act is None else f" for act {act}")
    return "\n".join(records)


def _of_act(
    package: Package, ordered: Sequence[ListedShot], act: int
) -> list[tuple[ListedShot, bool]]:
    """The shots of the act, each marked False, with the shot before the first and the one after
    the last marked True: the judge sees what the act cuts from and to.
    """
    acts = sorted({beat.act for beat in package.script.beats if beat.act is not None})
    if act not in acts:
        named = f"the acts are {acts}" if acts else "no beat names an act"
        raise DramaError(f"no beat of the package is in act {act}; {named}")
    inside = [place for place, listed in enumerate(ordered) if act_of(package, listed.shot) == act]
    if not inside:
        raise DramaError(f"no shot of the package plays a beat of act {act} yet")
    edges = {inside[0] - 1, inside[-1] + 1} - set(inside)
    kept = sorted(set(inside) | {place for place in edges if 0 <= place < len(ordered)})
    return [(ordered[place], place not in inside) for place in kept]


def _record(
    package: Package,
    listed: ListedShot,
    raw: object,
    beats: Mapping[object, Mapping[str, object]],
    context: bool,
) -> str:
    shot = listed.shot
    lines = [_headline(package, shot, context)]
    beat = beats.get(shot.beat_id)
    if beat is not None:
        told = "; ".join(f"{key} {field_text(beat[key])}" for key in BEAT_KEYS if key in beat)
        lines.append(f"  beat {shot.beat_id}: {told}" if told else f"  beat {shot.beat_id}")
    lines.extend(f"{_INDENT}{line}" for line in _take_lines(package, shot))
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            if key != "id":
                lines.extend(leaf_lines(key, value, _INDENT))
    return "\n".join(lines) + "\n"


def _headline(package: Package, shot: Shot, context: bool) -> str:
    timeline = package.timeline
    fault = timeline.placement_fault(shot)
    if fault is None:
        start, end = seconds_of(timeline.start_of(shot)), seconds_of(timeline.end_of(shot))
        where = f"plays {start} s to {end} s"
    else:
        where = f"has no place on the timeline: it {fault}"
    act = act_of(package, shot)
    beside = ", beside the act asked for" if context else ""
    return f"shot {shot.id}: act {'-' if act is None else act}, {where}{beside}"


def _take_lines(package: Package, shot: Shot) -> list[str]:
    """The window of a take a shot shows and the stretch of song a synced take follows, which
    no field of the shot holds whole.
    """
    takes = package.takes
    if takes.fault_of(shot) is not None:
        return []
    take = takes.of(shot)
    lines = []
    length, inside = seconds_of(take.length_s), seconds_of(take.in_s)
    outside = seconds_of(take.out_s)
    if take.is_reuse:
        owner = take.owner.id
        lines.append(
            f"take: {inside} s to {outside} s of the {length} s take of {owner}; its picture "
            f"and its causal beats are those of {owner}"
        )
    elif inside != 0 or outside != length:
        lines.append(f"take: {inside} s to {outside} s of its own {length} s take")
    if take.anchor_s is not None:
        start, end = seconds_of(take.anchor_s), seconds_of(take.anchor_s + take.length_s)
        lines.append(f"song: the take follows {start} s to {end} s of the song")
    return lines
