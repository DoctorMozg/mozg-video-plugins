"""SHT-094: a shot changes how a subject looks, and no state starts there."""

from __future__ import annotations

import logging
import re
from collections import Counter

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import states_started
from dramakit.list_words import and_list
from dramakit.package import Package, Shot
from dramakit.shot_list import ListedShot
from dramakit.shot_states import play_position
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The plugin's own short lists; a verb or a worn thing outside them is not read. UNTESTED against a
# corpus of packages. A verb counts only with a worn thing a few words after it, so `breaks into a
# grin` and `tears run down` stay quiet.
_VERBS = (
    "cuts?|cutting|slices?|slicing|slashes|removes?|removing|takes? off|taking off|puts? on|"
    "putting on|pulls? off|tears?|tearing|rips?|ripping|burns?|burning|singes?|soaks?|soaking|"
    "drenches|breaks?|breaking|snaps? off|shaves?|strips?|peels? off|shreds?"
)
_WORN = (
    "hat|bowler|cap|helmet|hood|crown|brim|coat|jacket|shirt|sleeves?|trousers|pants|shoes?|"
    "boots?|gloves?|tie|collar|scarf|mask|wig|hair|beard|moustache|glasses|visor|suit|dress|"
    "skirt|apron|uniform|armou?r|outfit|bandage|handkerchief|cloak|cape"
)
_CHANGE = re.compile(rf"\b(?P<verb>{_VERBS})\b(?:\W+\w+){{0,6}}?\W+(?:{_WORN})\b", re.IGNORECASE)


def look_change(subject: Subject) -> list[Issue]:
    """SHT-094: the action of a shot cuts, removes, puts on, tears, burns, soaks or breaks something
    worn, and later shots show a subject of it in the look they had before.
    """
    package = subject.package
    shots = [each for each in _shots(package) if each.shot.characters]
    shown_in = Counter(who for each in shots for who in each.shot.characters)
    if max(shown_in.values(), default=0) < 2:
        raise Unavailable("no character of the package is shown twice, so no look can be kept")
    issues = [issue for listed in shots if (issue := _issue(package, listed, shots)) is not None]
    LOG.debug("%d shots change a look that later shots keep", len(issues))
    return issues


def _shots(package: Package) -> list[ListedShot]:
    return [
        ListedShot(position, shot)
        for position, shot in sorted(
            enumerate(package.shots), key=lambda each: play_position(package, each[1])
        )
    ]


def _look_of(package: Package, shot: Shot, character_id: str) -> str | None:
    look = package.look_in(shot, character_id)
    return None if look is None else look.id


def _keepers(
    package: Package, listed: ListedShot, shots: list[ListedShot], among: set[str]
) -> list[str]:
    """The characters of `among` that a later shot shows in the look this shot has them in."""
    here = play_position(package, listed.shot)
    kept: dict[str, None] = {}
    for later in shots:
        if play_position(package, later.shot) <= here:
            continue
        for who in later.shot.characters:
            if who in among and _look_of(package, later.shot, who) == _look_of(
                package, listed.shot, who
            ):
                kept[who] = None
    return list(kept)


def _starts_here(package: Package, shot: Shot, who: str) -> bool:
    here = {shot.id, shot.scene_id}
    return any(each.subject == who and each.at in here for each in states_started(package))


def _issue(package: Package, listed: ListedShot, shots: list[ListedShot]) -> Issue | None:
    shot = listed.shot
    found = _CHANGE.search(shot.action or "")
    if found is None:
        return None
    keepers = [
        who
        for who in _keepers(package, listed, shots, set(shot.characters))
        if not _starts_here(package, shot, who)
    ]
    if not keepers:
        return None
    path = f"{listed.path}.action"
    names = and_list([shown(who) for who in keepers])
    return Issue(
        path,
        f"Shot {shown(shot.id)} changes how someone looks ({shown(found.group(0))}), and later "
        f"shots show {names} in the look they had before, with no state started here.",
        f"{path} holds {shown(found.group(0))}; later shots of {names} name the same look",
        FixKind.CREATIVE,
        _fix(package, shot),
    )


def _fix(package: Package, shot: Shot) -> str:
    if package.brief.series is not None:
        return (
            f"Start a state at {shot.id} in series_delta.states_started (subject, state, at, "
            "changes in words of what is there now) and plan its plate, so later shots of the "
            "subject, and the episodes after, show the change."
        )
    return (
        f"Give the subject a look that shows the change (characters[].looks) with a plate edited "
        f"from the old one, and name it in the looks of the shots after {shot.id}."
    )
