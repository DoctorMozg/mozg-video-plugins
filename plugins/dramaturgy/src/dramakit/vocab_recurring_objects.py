"""CHR-033: an object that the story or the shots name in more than one place is a prop."""

from __future__ import annotations

import dataclasses
import logging
import re
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Character, Location, Package, Prop
from dramakit.package_staged import is_written
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)

# The word lists below are ours and read lower-case English; UNTESTED as lists.
_FUNCTION = (
    "of|in|on|at|to|from|with|without|and|or|but|into|onto|under|over|beside|near|by|for|as|"
    "then|while|when|is|are|was|were|has|have|had|before|after|behind|between|through|across|"
    "against|toward|towards|around|inside|outside|up|down|out|off|that|which|who"
)
_DETERMINER = r"(?:a|an|the|his|her|their|its|my|our|another|some|one|two|three)"
# An object named as the thing a clause ends on or hands to a preposition: "carries a wet rope",
# "steps onto the pier". A subject followed by a verb is not read: the verbs are too many to list.
_NOUN_PHRASE = re.compile(
    rf"\b{_DETERMINER}\s+(?P<middle>(?:(?!(?:{_FUNCTION})\b)[a-z]{{3,}}\s+){{0,2}})"
    rf"(?P<noun>(?!(?:{_FUNCTION})\b)[a-z]{{3,}})(?=\s*(?:[,.;:!?]|$|\b(?:{_FUNCTION})\b))",
    re.IGNORECASE,
)
# What a bible never declares as a prop: weather, body, place, light, sound and camera words.
_NOT_OBJECTS = frozenset(
    {
        "mist",
        "fog",
        "rain",
        "snow",
        "wind",
        "smoke",
        "dust",
        "water",
        "light",
        "shadow",
        "sky",
        "sun",
        "moon",
        "air",
        "ground",
        "floor",
        "wall",
        "ceiling",
        "room",
        "door",
        "window",
        "corner",
        "side",
        "edge",
        "middle",
        "end",
        "way",
        "moment",
        "time",
        "hand",
        "eye",
        "face",
        "head",
        "arm",
        "feet",
        "foot",
        "body",
        "voice",
        "sound",
        "silence",
        "camera",
        "frame",
        "shot",
        "picture",
        "scene",
        "line",
        "word",
        "beat",
        "story",
        "day",
        "night",
        "morning",
        "evening",
        "dark",
        "darkness",
        "other",
        "same",
        "next",
        "first",
        "last",
        "rest",
        "part",
        "one",
        "place",
    }
)
# A subject and its verb also land in the noun slot ("the cup stands still"). Tuned on 12 kept
# packages (2026-11-19): 135 hits fell to 23, and the 12 that were props all stayed.
_POSTURE_AND_MOTION = frozenset(
    [
        "stand",
        "lie",
        "sit",
        "hold",
        "hang",
        "hover",
        "rest",
        "wait",
        "idle",
        "lean",
        "float",
        "rise",
        "fall",
        "drop",
        "step",
        "roll",
        "swing",
        "sway",
        "slip",
        "stumble",
        "freeze",
        "turn",
        "move",
        "stay",
        "remain",
        "burst",
        "pop",
        "flash",
        "glint",
        "wave",
        "blow",
        "spin",
        "shake",
    ]
)
_ADVERBS = frozenset(
    [
        "still",
        "once",
        "twice",
        "again",
        "alone",
        "away",
        "apart",
        "aside",
        "ahead",
        "back",
        "below",
        "above",
        "left",
        "right",
        "forward",
        "backward",
        "behind",
        "open",
        "shut",
        "lit",
        "dead",
        "empty",
        "small",
        "half",
        "top",
        "instant",
        "hundred",
        "unseen",
    ]
)
_BODY_AND_GESTURE = frozenset(
    [
        "shoulder",
        "hip",
        "finger",
        "waist",
        "heel",
        "chin",
        "ear",
        "forehead",
        "chest",
        "knee",
        "cheek",
        "lap",
        "neck",
        "leg",
        "lip",
        "mouth",
        "nose",
        "hair",
        "wrist",
        "elbow",
        "palm",
        "thumb",
        "toe",
        "jaw",
        "brow",
        "skin",
        "figure",
        "form",
        "pose",
        "flick",
        "smirk",
        "nod",
        "glance",
        "gaze",
        "smile",
        "grin",
        "frown",
        "shrug",
        "breath",
        "tear",
        "arc",
        "lens",
        "foreground",
        "background",
        "colour",
    ]
)
_IGNORED = _NOT_OBJECTS | _POSTURE_AND_MOTION | _ADVERBS | _BODY_AND_GESTURE
# How many places a message names before it counts the rest.
NAMED_PLACES = 3


def recurring_objects(subject: Subject) -> list[Issue]:
    """CHR-033: an object named in two or more beats, facts or shots has no plate and no spec
    unless it is a prop, so each shot that shows it draws it afresh.
    """
    package = subject.package
    if any(is_blank(each.spec) for each in package.locations):
        # The set dressing of a place has no home until its spec is written, and CHR-020 asks first.
        raise Unavailable("a location has no spec yet, so CHR-020 comes before this check")
    texts = list(_texts(package))
    if not texts:
        raise Unavailable("no beat, fact or shot has words to read")
    held = _held(package)
    # For each object, the first path in each beat, fact or shot that names it.
    named: dict[str, dict[str, str]] = {}
    for path, text in texts:
        for noun in _nouns(text):
            if _stem(noun) not in held:
                named.setdefault(noun, {}).setdefault(_owner(path), path)
    issues = [_issue(noun, list(each.values())) for noun, each in named.items() if len(each) > 1]
    LOG.debug("%d objects are named in several places and declared nowhere", len(issues))
    return issues


def _texts(package: Package) -> Iterator[tuple[str, str]]:
    for place, beat in enumerate(package.script.beats):
        for name in ("state_change", "anchor"):
            yield from _field(f"script.beats[{place}].{name}", getattr(beat, name))
        for name in ("plants", "pays_off"):
            for index, text in enumerate(getattr(beat, name)):
                yield from _field(f"script.beats[{place}].{name}[{index}]", text)
    # At G2 the shots are not written yet, so the beats alone are read.
    if is_written(package.script, "facts"):
        for place, fact in enumerate(package.script.facts):
            yield from _field(f"script.facts[{place}].value", fact.value)
    if is_written(package, "shots"):
        for place, shot in enumerate(package.shots):
            for name in ("action", "start_state", "end_state"):
                yield from _field(f"shots[{place}].{name}", getattr(shot, name))


def _field(path: str, text: object) -> Iterator[tuple[str, str]]:
    if isinstance(text, str):
        yield path, text


def _nouns(text: str) -> tuple[str, ...]:
    found = (match for match in _NOUN_PHRASE.finditer(text))
    return tuple(
        noun
        for match in found
        if not _verb_form(noun := match["noun"].lower(), bool(match["middle"]))
        and not {noun, _stem(noun)} & _IGNORED
    )


def _verb_form(word: str, after_another: bool) -> bool:
    """A past form ("turned"), or an -ing form behind another word ("the lamp glowing").

    Right after the determiner an -ing word is kept: "the railing" can be a prop.
    """
    past = len(word) >= 5 and word.endswith("ed") and not word.endswith("eed")
    return past or (after_another and word.endswith("ing"))


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _held(package: Package) -> frozenset[str]:
    """The stems of every word a character, a place or a prop of the bible already says."""
    bible: list[Character | Location | Prop] = [
        *package.characters,
        *package.locations,
        *package.props,
    ]
    records = [dataclasses.asdict(each) for each in bible]
    return frozenset(
        _stem(word) for text in _strings(records) for word in re.findall(r"[a-z]{3,}", text.lower())
    )


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for each in value.values():
            yield from _strings(each)
    elif isinstance(value, (list, tuple)):
        for each in value:
            yield from _strings(each)


def _owner(path: str) -> str:
    """The beat, fact or shot a field belongs to: `shots[2]` for `shots[2].start_state`."""
    return re.sub(r"\.[a-z_]+(?:\[\d+\])?$", "", path)


def _issue(noun: str, paths: list[str]) -> Issue:
    named = and_list(paths[:NAMED_PLACES])
    more = len(paths) - NAMED_PLACES
    where = named if more <= 0 else f"{named} and {more} more"
    return Issue(
        paths[0],
        f"The object {shown(noun)} is named by {where}, and no prop, character or place of the "
        "bible says it, so each shot that shows it draws it afresh.",
        f"{where} name {shown(noun)}; props[] has no record whose id, name or spec says it",
        FixKind.CREATIVE,
        f"If {shown(noun)} must look the same each time, add it to props[] with a spec, a size and "
        "a reason; if it is set dressing, say it in the spec of the place.",
    )
