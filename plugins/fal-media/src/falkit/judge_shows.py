"""The questions that follow from what a request says its picture shows: people, place, light,
medium and sizes."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from falkit.judge_look import MediumSignals, shipped_medium_signals
from falkit.judge_questions import Severity
from falkit.judge_scale import CRITICAL_OFF, MAJOR_OFF, PairList, PairScope, ScalePair, pairs_of
from falkit.plan_shows import (
    RequestShows,
    ShownLight,
    ShownMedium,
    ShownPerson,
    ShownPlace,
    ShownProp,
)

LOG = logging.getLogger(__name__)

_EXTENT = {"height": "tall", "length": "long", "width": "wide"}
# A plate or first frame is judged when it is drawn, so a take is not failed for what it inherits.
_INHERITED = (
    " A feature that a reference picture of the place, or the first frame the take starts from, "
    'already shows is not a fault of this picture: pass it and write "as in R<n>" in the '
    "evidence, with the number of that picture."
)
_FROM = {
    "left": "from the left",
    "right": "from the right",
    "front": "from the front",
    "back": "from behind",
    "above": "from above",
}


@dataclass(frozen=True)
class Asked:
    """A question as the shows give it, before the sheet numbers it; no severity: a size pair."""

    key: str
    severity: Severity | None
    tag: str
    ask: str
    look_for: str
    scale: ScalePair | None = None
    # True when even a pass has to say what was seen.
    evidence_required: bool = False
    # The R numbers of the pictures the question compares with, so a lost one can be flagged.
    labels: tuple[str, ...] = ()
    # A question about movement: a fail of it names the cells of the take's sheet.
    timed: bool = False


@dataclass(frozen=True)
class ShowsQuestions:
    """The questions of one `shows`, and the remarks about what could not be asked."""

    asked: tuple[Asked, ...]
    notes: tuple[str, ...] = ()


def _joined(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _names(people: Sequence[ShownPerson]) -> str:
    return _joined([person.name for person in people])


def _extra_person(people: tuple[ShownPerson, ...]) -> Asked:
    if people:
        ask = (
            f"Is {people[0].name} the only person in the picture?"
            if len(people) == 1
            else f"Are {_names(people)} the only people in the picture?"
        )
        look = (
            "Count the people, whole or partly in view, those in a mirror or glass included. "
            # One clause only: a longer allowance (2026-11-14 round) made judges pass other faults.
            "Fail on a person who is not on the list and whom the prompt does not ask for. "
            "A figure in a mirror, glass or water that copies someone in view is that person's "
            "reflection, not another person; a figure there that copies nobody in view is a "
            "person. A crowd that the prompt itself asks for is allowed. Statues, posters, "
            "photographs and mannequins are not people."
        )
    else:
        ask = "Is the picture free of people?"
        look = (
            "Nobody is to be shown. Fail on any person, whole or partly in view, even a small "
            "one far in the background, whom the prompt does not ask for. "
            "Statues, posters, photographs and mannequins are not people."
        )
    return Asked("extra_person", "critical", "extra_person", ask, look)


_COMPARE = (
    "face shape, eyes, nose, mouth, hairline, hair colour and age. Fail when they read as a "
    "different person. Pass when it is the same person at another angle, in other light or with "
    "another expression. Answer unverified when the face is too small, turned away or covered "
    "to compare, or when no picture to compare with can be opened."
)


def _master(person: ShownPerson, label: str) -> Asked:
    name = person.name
    ask = f"Is the face of {name} the same person as the identity master {label}?"
    look = (
        f"Open {label} (the identity master of {name}, listed under references; a line marked "
        f"NOT FOUND there cannot be opened) and compare the face of {name} with it, and with "
        f"nothing else: {_COMPARE}"
    )
    return Asked(f"face_unlike:{name}", "critical", "face_unlike", ask, look, labels=(label,))


def _face(person: ShownPerson, labels: tuple[str, ...]) -> Asked:
    if person.identity is not None and len(labels) == 1:
        return _master(person, labels[0])
    name = person.name
    shown = _joined(labels)
    noun = "picture" if len(labels) == 1 else "pictures"
    ask = f"Does the face of {name} look like the same person as in reference {noun} {shown}?"
    look = (
        f"Open {shown} (listed under references; a line marked NOT FOUND there cannot be "
        f"opened) and compare the face of {name} with "
        f"{'it' if len(labels) == 1 else 'each of them'}: {_COMPARE}"
    )
    return Asked(f"face_unlike:{name}", "critical", "face_unlike", ask, look, labels=labels)


def _face_kept(person: ShownPerson) -> Asked:
    """A face the shot keeps from view: a generator fills an insert of hands with invented faces."""
    name = person.name
    return Asked(
        f"face_shown:{name}",
        "critical",
        "extra_person",
        f"Does the face of {name} stay out of the frame throughout, as the shot frames it?",
        f"The shot shows {name} without the face: only a hand, an arm, a shoulder or the back of "
        "the head. Look at every part of the picture, the edges and any mirror or glass "
        f"included. Fail on a face that leans or turns into view and could be {name}'s, even "
        "when it does not look like them; the face of another person the prompt shows in view is "
        "theirs. A hand, an arm or the back of the head is no face.",
        evidence_required=True,
    )


def _wardrobe(person: ShownPerson) -> Asked:
    return Asked(
        f"wardrobe:{person.name}",
        "critical",
        "wardrobe",
        f"Is {person.name} dressed as described: {person.wears}?",
        "Compare each garment, colour and accessory that the description names. Fail when a "
        "named item is missing, replaced by another or of another colour; items the description "
        "does not mention are not a fault. Answer unverified when the part of the body that "
        "wears the item is out of the frame.",
    )


def _build(person: ShownPerson) -> Asked:
    return Asked(
        f"build:{person.name}",
        "major",
        "other",
        f'Does the body of {person.name} match the build the package gives, "{person.build}"?',
        "Judge the frame and bulk of the body against the words, shoulders, chest, waist, limbs "
        "and weight as the clothes and pose let them show, not the face. Fail when the body is "
        "plainly slimmer, heavier, shorter or taller than the words say, as a slim figure for a "
        "heavy build. Answer unverified when too little of the body is in the frame to tell.",
    )


def _placement(subject: ShownPerson | ShownProp) -> Asked:
    where = subject.placed
    return Asked(
        f"placement:{subject.name}",
        "major",
        "other",
        f"Is {subject.name} {where}?",
        f"Find {subject.name} and what the position is counted from, and see whether they are "
        f"{where}, not near it or somewhere else in the place. Fail when they stand, sit or lie "
        "elsewhere. Answer unverified when the subject, or what holds them, is out of the frame.",
    )


def _place(place: ShownPlace) -> list[Asked]:
    found = [_location(place), _openings()]
    if place.lighting is not None:
        found.append(_lighting(place.lighting))
    if place.time_of_day is not None:
        found.append(_hour(place.time_of_day))
    return found


def _location(place: ShownPlace) -> Asked:
    described = place.name if place.spec is None else f"{place.name} ({place.spec})"
    return Asked(
        "location",
        "major",
        "location",
        f"Does the picture fit the place, {described}, with nothing that contradicts it? "
        "Name in the evidence each landmark or distinctive building in view and the city it "
        "belongs to, whatever the answer.",
        "Look at landmarks, buildings, the skyline, signs, vegetation and architecture, and "
        "recognise the building or landmark by name where it can be recognised. Write the "
        "evidence for a pass as well: every landmark or distinctive building seen, where in the "
        "frame, and the city it belongs to. Fail when something belongs to another place, such "
        "as a landmark of another city, or contradicts the description. Details the description "
        "does not mention are not a fault." + _INHERITED,
        evidence_required=True,
    )


def _openings() -> Asked:
    return Asked(
        "openings",
        "major",
        "location",
        "Does every door, window and stair in the picture stand in a wall or a floor, with none "
        "free-standing in the room?",
        "Find each door, doorway, window and staircase and what it is set into. Fail on a door "
        "or window frame that is free-standing in open space or in front of a wall without being "
        "part of it, a door that opens onto nothing, or a stair that starts or ends in mid-air. "
        'When none is in the frame, answer pass with the evidence "no door, window or stair in '
        'view"; answer unverified only when an opening is in view but what it is set into '
        "cannot be seen." + _INHERITED,
    )


def _lighting(lighting: str) -> Asked:
    return Asked(
        "light:lighting",
        "major",
        "light",
        f"Does the light come from the sources the place has: {lighting}?",
        "Find where the light enters and where the shadows fall. Fail when the picture is lit "
        "from a source the description does not give, such as a window in a room that has "
        "none, or when a source it names is missing. Small differences of mood are not a fault."
        + _INHERITED,
    )


def _hour(time_of_day: str) -> Asked:
    return Asked(
        "light:time_of_day",
        "major",
        "light",
        f"Does the picture show the time of day it is set at: {time_of_day}?",
        "Judge the colour and the angle of the light, the sky if it is in view, and lit lamps "
        "or windows. Fail when the hour is clearly another, such as full daylight at night."
        + _INHERITED,
    )


def _light_people(people: tuple[ShownPerson, ...], lights: tuple[ShownLight, ...]) -> Asked:
    """A person carried in from a reference sheet keeps its even light unless the scene relights
    them, and the question of the place's light does not look at people."""
    sources = _joined([f"{light.source} {_FROM[light.side]}" for light in lights])
    who = f"Is {people[0].name}" if len(people) == 1 else f"Are {_names(people)}"
    return Asked(
        "light_people",
        "major",
        "light",
        f"{who} lit by the light of the scene, {sources}, and not by an even light of their own?",
        "Find where the light falls on each person: the bright side of the face and body, the "
        "shadow side and the shadows they cast. Fail when a person is lit evenly from the front, "
        "as on a reference sheet, while the scene is lit as the question says; when the bright "
        "side of a person faces away from the source; or when a person is lit brighter, softer "
        "or in another colour than the place around them. A person turned so that the light "
        "falls on the back or the side is no fault. In a take, light that the first frame it "
        'starts from already shows is not a fault of the take: pass it and write "as in R<n>".',
    )


def _medium(medium: ShownMedium, signals: MediumSignals) -> tuple[list[Asked], list[str]]:
    look = signals.look(medium)
    if look is None:
        return [], [f"no medium question: the medium is {medium.family}, so any look may show"]
    return [Asked("medium", "major", "artefact", look.ask, look.look_for)], []


def _extent(size_cm: float, axis: str) -> str:
    return f"{size_cm:g} cm {_EXTENT[axis]}"


_OFF_RULE = (
    f"a drawn ratio off by {MAJOR_OFF - 1:.0%} of the expected one or more is a fault, and by "
    f"{CRITICAL_OFF - 1:.0%} or more a critical one"
)


def _scale(pair: ScalePair) -> Asked:
    target, anchor = pair.target, pair.anchor
    ask = (
        f"How large is {target.phrase} against {anchor.phrase}? {target.phrase[:1].upper()}"
        f"{target.phrase[1:]} is "
        f"{_extent(target.size_cm, target.axis)} and {anchor.phrase} is "
        f"{_extent(anchor.size_cm, anchor.axis)}, so {target.possessive} divided by "
        f"{anchor.possessive} should be {pair.expected:.3g}."
    )
    look = (
        "Measure both along those dimensions in the picture, at about the same distance from the "
        "camera or allowing for perspective, and answer with observed_ratio, the drawn ratio as "
        "a number, instead of pass or fail: the decision is made from that number. A thing "
        "nearer the camera than the other looks larger by perspective, so correct for the "
        "distance and never answer from the raw pixel sizes of two things at different depths. "
        f"Give the ratio you read even when it is close to the expected one: {_OFF_RULE}. "
        "A crouching, leaning or sitting person is measured as the standing height their body "
        "implies. Answer unverified when either is hidden, cut by the frame or too foreshortened."
    )
    return Asked(pair.key, None, "scale", ask, look, scale=pair)


def _faces(
    people: tuple[ShownPerson, ...], references: Mapping[str, tuple[str, ...]]
) -> tuple[list[Asked], list[str]]:
    asked: list[Asked] = []
    notes: list[str] = []
    for person in people:
        if not person.face_seen:
            continue
        found = references.get(person.name.strip().casefold())
        if found is None:
            notes.append(f"no face question for {person.name}: no reference among the inputs")
            continue
        asked.append(_face(person, found))
    return asked, notes


def questions_from(
    shows: RequestShows,
    references: Mapping[str, tuple[str, ...]],
    signals: MediumSignals | None = None,
    scope: PairScope | None = None,
) -> ShowsQuestions:
    """The questions a request's `shows` asks.

    `references` maps a casefolded person name to the R numbers of the pictures of their face;
    `signals` defaults to the shipped medium signs; `scope` keeps out the size pairs the
    picture cannot show both of.
    """
    if not isinstance(shows, RequestShows):
        raise ValueError(f"shows must be RequestShows, got {type(shows).__name__}")
    asked: list[Asked] = []
    notes: list[str] = []
    people = shows.people
    if people is not None:
        asked.append(_extra_person(people))
        faces, face_notes = _faces(people, references)
        asked += faces
        notes += face_notes
        # A hidden face may half-show in shadow, as on s36-r30 of motion_round that a reviewer
        # passed (round of 2026-11-27), so only a face out of the frame is asked.
        asked += [_face_kept(person) for person in people if person.face == "out_of_frame"]
        asked += [_wardrobe(person) for person in people if person.wears is not None]
        asked += [_build(person) for person in people if person.build is not None]
    positioned: list[ShownPerson | ShownProp] = [*(people or ()), *(shows.props or ())]
    asked += [_placement(each) for each in positioned if each.placed is not None]
    if shows.place is not None:
        asked += _place(shows.place)
    if people and shows.light is not None:
        asked.append(_light_people(people, shows.light))
    if shows.medium is not None:
        found, medium_notes = _medium(
            shows.medium, shipped_medium_signals() if signals is None else signals
        )
        asked += found
        notes += medium_notes
    pairs: PairList = pairs_of(shows, scope=scope)
    asked += [_scale(pair) for pair in pairs.pairs]
    notes += pairs.unasked
    if pairs.left_out:
        notes.append(f"{pairs.left_out} more size pair(s) are not asked: the sheet holds the first")
    LOG.debug("shows give %d question(s) and %d note(s)", len(asked), len(notes))
    return ShowsQuestions(tuple(asked), tuple(notes))
