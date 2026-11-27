"""SHT-015, SHT-016 and SHT-017: how the camera fields of a generated shot word a move."""

from __future__ import annotations

import re
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package_terms import Origin
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown, spelling_key
from dramakit.vocab_shared import shown_as

# The words of the intensifier arm of the camera probe of 2026-08-20, and their kin. Of "sharp" and
# "sweeping" only the adverbs count; "sharp focus" and "a sweeping crane" are plain camera words.
_INTENSIFIER = re.compile(
    r"\b(?:(?:aggressive|rapid|violent|abrupt|sudden|swift|wild|fierce|furious|intense|explosive)"
    r"(?:ly)?|(?:dramatic|frantic)(?:ally)?|(?:sharp|sweeping)ly|rush(?:es|ed|ing)?"
    r"|slam(?:s|med|ming)?|hurtl(?:e|es|ed|ing))\b",
    re.IGNORECASE,
)
# Words that give a direction, a pace or the move itself and show nothing.
_PLAIN_WORDS = """
    a an the of to and or then is are be it its as at on by with from into onto
    left right up down forward forwards backward backwards back in out toward towards away
    clockwise counterclockwise anticlockwise around over ahead sideways upward upwards downward
    downwards inward inwards outward outwards horizontal horizontally vertical vertically
    straight along across closer further farther second seconds
    slow slowly steady steadily gentle gently smooth smoothly soft softly constant constantly
    even evenly measured gradual gradually careful carefully patient patiently slight slightly
    little bit just only very really quite so more less fast quick quickly
    camera cam shot move moves moving movement motion push pushes pushing pull pulls pulling
    pan pans panning tilt tilts tilting track tracks tracking dolly orbit orbits orbiting zoom
    zooms zooming handheld hand held drift drifts drifting glide glides gliding follow follows
    following crane rise rises rising pedestal static locked lock still hold holds
"""
_PLAIN = frozenset(_PLAIN_WORDS.split())


class _Phrase(NamedTuple):
    path: str
    field: str
    text: str


class _Move(NamedTuple):
    """A generated shot whose camera moves, with the character it keeps a face reference for."""

    listed: ListedShot
    movement: str
    note: str
    character: str | None


def _phrases(listed: ListedShot) -> list[_Phrase]:
    camera = listed.shot.camera
    if camera is None:
        return []
    fields = (("movement", camera.movement), ("note", camera.note))
    return [_Phrase(f"{listed.path}.camera.{field}", field, text) for field, text in fields if text]


def _intensifiers_in(text: str) -> list[str]:
    found = (match.group(0).casefold() for match in _INTENSIFIER.finditer(text))
    return list(dict.fromkeys(found))


def _intensifier_issue(
    listed: ListedShot, phrase: _Phrase, words: list[str], generator: GeneratorProfile
) -> Issue:
    held = ", ".join(shown(word) for word in words)
    return Issue(
        phrase.path,
        f"Shot {shown(listed.shot.id)} words the camera {phrase.field} with {held}, "
        f"and an intensifier overshoots the move on {generator.ref}.",
        f"{phrase.path} holds {held}; {generator.ref} reads the amplitude of a move from the "
        "physical move and its visible result",
        FixKind.CREATIVE,
        "Take the intensifiers out and name the physical move and what it makes visible.",
    )


def intensifiers(subject: Subject) -> list[Issue]:
    generator = subject.generator
    phrased = [
        (listed, phrase)
        for listed in listed_shots(subject.package, Origin.GENERATED)
        if listed.shot.on_fal
        for phrase in _phrases(listed)
    ]
    if not phrased:
        raise Unavailable("no generated shot words a camera movement or note")
    issues = []
    for listed, phrase in phrased:
        words = _intensifiers_in(phrase.text)
        if words:
            issues.append(_intensifier_issue(listed, phrase, words, generator))
    return issues


def _is_bare(note: str) -> bool:
    """A note with nothing in it but direction, pace and the words for the move itself."""
    words = spelling_key(note).split()
    return all(word in _PLAIN or word.isdigit() or _INTENSIFIER.fullmatch(word) for word in words)


def _moves(subject: Subject) -> list[_Move]:
    camera_words = subject.catalog.families.camera
    package = subject.package
    drawn = {asset.subject_id for asset in package.assets}
    moves = []
    for listed in listed_shots(package, Origin.GENERATED):
        camera = listed.shot.camera
        if not listed.shot.on_fal or camera is None or camera.movement is None:
            continue
        key = spelling_key(camera.movement)
        if key and not camera_words.is_still(camera.movement):
            character = next(
                (
                    who
                    for who in listed.shot.characters
                    if drawn.intersection(shown_as(package, listed.shot, who))
                ),
                None,
            )
            moves.append(_Move(listed, camera.movement, (camera.note or "").strip(), character))
    return moves


def _bare_issue(move: _Move, generator: GeneratorProfile) -> Issue:
    path = f"{move.listed.path}.camera.note"
    said = "sets no camera note"
    held = "is not set"
    if move.note:
        said = f"words the note as a direction only ({shown(move.note)})"
        held = f"is {shown(move.note)}"
    return Issue(
        path,
        f"Shot {shown(move.listed.shot.id)} moves the camera ({shown(move.movement)}) and {said}, "
        "so no visible result is named.",
        f"{path} {held}; {generator.ref} reads the amplitude of a move from the result it names",
        FixKind.CREATIVE,
        "Say in the camera note what the move makes visible, such as what grows, "
        "leaves the frame or comes into view.",
    )


def bare_direction(subject: Subject) -> list[Issue]:
    generator = subject.generator
    moves = [move for move in _moves(subject) if move.character is None]
    if not moves:
        raise Unavailable(
            "no generated shot moves its camera, apart from shots built on a face reference"
        )
    return [_bare_issue(move, generator) for move in moves if _is_bare(move.note)]


def _plain_issue(move: _Move, character: str, generator: GeneratorProfile) -> Issue:
    path = f"{move.listed.path}.camera.note"
    return Issue(
        path,
        f"Shot {shown(move.listed.shot.id)} is built on the face reference of "
        f"{shown(character)}, and its camera note {shown(move.note)} describes the move "
        "or names a visible result.",
        f"{path} is {shown(move.note)}; {generator.ref} keeps the move of a face-reference shot "
        "to a term and a direction",
        FixKind.CREATIVE,
        "Keep the camera note to a direction or a pace, such as 'slow', and leave out the "
        "description of the sweep and the visible result.",
    )


def face_reference_movement(subject: Subject) -> list[Issue]:
    generator = subject.generator
    faced = [(move, move.character) for move in _moves(subject) if move.character is not None]
    if not faced:
        raise Unavailable("no generated shot that moves its camera is built on a face reference")
    return [_plain_issue(move, who, generator) for move, who in faced if not _is_bare(move.note)]
