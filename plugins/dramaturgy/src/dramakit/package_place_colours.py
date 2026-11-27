"""SHT-090: the colour a shot gives a surface of its place is the colour the place gives it."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.package import Location, Shot
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The plugin's own short lists; a colour or a surface outside them is not read, so the rule
# misses rather than invents. UNTESTED against a corpus of scripts.
_COLOURS = frozenset(
    {
        "red",
        "orange",
        "yellow",
        "green",
        "blue",
        "purple",
        "pink",
        "white",
        "black",
        "grey",
        "gray",
        "brown",
        "gold",
        "golden",
        "silver",
        "cream",
        "beige",
        "teal",
        "crimson",
        "scarlet",
        "amber",
        "ivory",
        "turquoise",
        "violet",
    }
)
_SURFACES = frozenset(
    {
        "wall",
        "walls",
        "door",
        "doors",
        "floor",
        "ceiling",
        "box",
        "seat",
        "chair",
        "table",
        "sofa",
        "roof",
        "carpet",
        "curtains",
        "lining",
        "hull",
        "sky",
        "sail",
        "ribbon",
        "tag",
        "lamp",
        "desk",
        "counter",
        "bench",
    }
)
# Words past which a colour belongs to another thing.
_PREPOSITIONS = frozenset(
    {
        "on",
        "with",
        "under",
        "beside",
        "near",
        "at",
        "by",
        "over",
        "behind",
        "against",
    }
)
_WORD = re.compile(r"[a-z]+|[,.;:!?]")
_REACH = 3

Colours = dict[str, set[str]]


def surface_colours(text: str) -> Colours:
    """The colours each surface of a text is given: a colour just before the surface, in the same
    clause, or just after it past words such as `lined in`.
    """
    words = _WORD.findall(text.lower().replace("-", " "))
    found: Colours = {}
    for at, word in enumerate(words):
        if word not in _SURFACES:
            continue
        before = [each for each in _before(words, at) if each in _COLOURS]
        colours = set(before or _after(words, at))
        if colours:
            found.setdefault(_singular(word), set()).update(_normal(each) for each in colours)
    return found


def lining_colours(text: str) -> Colours:
    """The colours a text gives the lining of a thing: those just before `lined`, so that
    `an orange-lined gift box` and `red satin-lined walls` both give a lining. `lined in` and
    `lined up` name no lining colour that is read.
    """
    words = _WORD.findall(text.lower().replace("-", " "))
    found: set[str] = set()
    for at, word in enumerate(words):
        if word == "lined":
            found.update(_normal(each) for each in _before(words, at) if each in _COLOURS)
    return {"lining": found} if found else {}


def _colours_of(text: str) -> Colours:
    """The colours of the surfaces of a text and of the lining of the things in it."""
    found = surface_colours(text)
    for surface, colours in lining_colours(text).items():
        found.setdefault(surface, set()).update(colours)
    return found


def _before(words: list[str], at: int) -> list[str]:
    window = []
    for word in reversed(words[max(0, at - _REACH) : at]):
        if word in ",.;:!?":
            break
        window.append(word)
    return window


def _after(words: list[str], at: int) -> list[str]:
    """The first colour just after the surface, in the same clause and before any other thing."""
    for word in words[at + 1 : at + 1 + _REACH + 1]:
        if word in _COLOURS:
            return [word]
        if word in _SURFACES or word in _PREPOSITIONS or word in ",.;:!?":
            break
    return []


def _singular(noun: str) -> str:
    return noun[:-1] if noun.endswith("s") and noun != "lining" else noun


def _normal(colour: str) -> str:
    return {"golden": "gold", "gray": "grey"}.get(colour, colour)


def place_colours(subject: Subject) -> list[Issue]:
    """SHT-090: a surface the shot and its place both give a colour has the same colour in both."""
    package = subject.package
    places = {scene.id: package.location(scene.location_id or "") for scene in package.scenes}
    held = {
        place.id: _colours_of(f"{place.spec}. {place.close_spec or ''}")
        for place in places.values()
        if place is not None
    }
    if not any(held.values()):
        raise Unavailable("no place gives a colour to a wall, a door or another surface")
    issues: list[Issue] = []
    for position, shot in enumerate(package.shots):
        place = places.get(shot.scene_id)
        if place is not None:
            issues.extend(_conflicts(position, shot, place, held[place.id]))
    LOG.debug("%d shots give a surface another colour than their place", len(issues))
    return issues


def _conflicts(position: int, shot: Shot, place: Location, said: Colours) -> list[Issue]:
    note = None if shot.camera is None else shot.camera.note
    texts = (
        ("action", shot.action),
        ("start_state", shot.start_state),
        ("end_state", shot.end_state),
        ("camera.note", note),
    )
    issues = []
    for field, text in texts:
        if not text:
            continue
        for surface, colours in _colours_of(text).items():
            theirs = said.get(surface)
            if theirs and colours.isdisjoint(theirs):
                issues.append(_issue(position, shot, place, field, surface, theirs, colours))
    return issues


def _issue(
    position: int,
    shot: Shot,
    place: Location,
    field: str,
    surface: str,
    theirs: set[str],
    ours: set[str],
) -> Issue:
    place_says, shot_says = " and ".join(sorted(theirs)), " and ".join(sorted(ours))
    return Issue(
        path=f"shots[{position}].{field}",
        message=f"The place {shown(place.name)} gives the {surface} {place_says}, and the shot "
        f"{shown(shot.id)} gives it {shot_says}; a take told both draws one of them.",
        quote=f"place: {place_says} {surface}; shot: {shot_says} {surface}",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give the {surface} one colour in the place and in the shot.",
    )
