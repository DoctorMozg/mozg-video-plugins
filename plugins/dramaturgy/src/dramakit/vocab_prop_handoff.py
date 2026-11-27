"""SHT-070: a hand is free before it takes a prop, and each prop is in the take once."""

from __future__ import annotations

import logging
import re
from typing import NamedTuple

from dramakit.family_terms import phrases_said
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Prop
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown, spelling_key

LOG = logging.getLogger(__name__)

# The word lists below are ours and read spelling keys; UNTESTED as lists. A thing in a hand:
_HOLDING = re.compile(
    r"\b(?:holds?|holding|carr(?:y|ies|ying|ied)|clutch(?:es|ing|ed)?|grip(?:s|ping|ped)?"
    r"|in (?:her|his|their|one|each|both) hands?)\b"
)
# A hand let go of what it held, before the take:
_FREEING = re.compile(
    r"\b(?:(?:puts?|putting|sets?|setting|lays?|laying) (?:\w+ ){0,3}down|drops?|dropp(?:ed|ing)"
    r"|lets? go|letting go|releas(?:e|es|ed|ing)|pocket(?:s|ed|ing)?|stows?|stow(?:ed|ing)"
    r"|plac(?:e|es|ed|ing)|tucks?|tuck(?:ed|ing)|passes|hands? over)\b"
)
# The hand that takes is named, anywhere in the take:
_WHICH_HAND = re.compile(r"\b(?:free|other|empty|left|right) hand\b")
_ANOTHER = r"(?:another|a second|a new|a spare|two)"
# What a take verb takes that is no thing in a hand, as in "takes a step":
_NO_THING = re.compile(
    r"(?:(?:a|an|the|one|her|his|their) )?(?:steps?|breaths?|looks?|glance|seat|moment|turn|sip"
    r"|bow|aim|hold|place|part|off|over|notice|care)\b"
)


class _Take(NamedTuple):
    """The first take verb of an action, with the spelling keys of what is said before and after."""

    verb: str
    before: str
    after: str


def _first_take(action: str, take_verbs: tuple[str, ...]) -> _Take | None:
    """The first place the action takes a thing; a take of a step or a breath is none."""
    key = f" {spelling_key(action)} "
    takes = [
        _Take(verb, key[:at], key[at + len(f" {spelling_key(verb)} ") :])
        for verb in phrases_said(take_verbs, action)
        for at in _places(key, f" {spelling_key(verb)} ")
    ]
    held = [take for take in takes if not _NO_THING.match(take.after)]
    return min(held, key=lambda take: len(take.before), default=None)


def _places(key: str, run: str) -> list[int]:
    return [at for at in range(len(key)) if key.startswith(run, at)]


def _head(prop: Prop) -> str:
    """The last word of the name, which a text calls the prop by: `boat` for `Small blue boat`."""
    return spelling_key(prop.name).split()[-1]


def _says(key: str, word: str) -> bool:
    return f" {word} " in f" {key} "


def _props_of(package: Package, listed: ListedShot) -> list[Prop]:
    wanted = set(listed.shot.props)
    return [prop for prop in package.props if prop.id in wanted and spelling_key(prop.name)]


def prop_handoff(subject: Subject) -> list[Issue]:
    """SHT-070: a hand that holds a thing takes another only once freed, and a prop held is not
    taken again nor asked for twice, which a model draws as a third hand or a second copy.
    """
    actions = subject.catalog.families.actions
    if actions is None:
        raise Unavailable("the family table lists no action words")
    package = subject.package
    issues = [
        issue
        for listed in generated_shots(package)
        for issue in _shot_issues(listed, _props_of(package, listed), actions.take_verbs)
    ]
    LOG.debug("%d findings of a full hand or a prop shown twice", len(issues))
    return issues


def _shot_issues(listed: ListedShot, props: list[Prop], take_verbs: tuple[str, ...]) -> list[Issue]:
    return [*_twice(listed, props), *_handoff(listed, props, take_verbs)]


def _twice(listed: ListedShot, props: list[Prop]) -> list[Issue]:
    action = spelling_key(listed.shot.action or "")
    return [
        _twice_issue(listed, prop, found.group(0))
        for prop in props
        if (found := re.search(rf"\b{_ANOTHER} {re.escape(_head(prop))}s?\b", action))
    ]


def _handoff(listed: ListedShot, props: list[Prop], take_verbs: tuple[str, ...]) -> list[Issue]:
    shot = listed.shot
    take = _first_take(shot.action or "", take_verbs)
    start = spelling_key(shot.start_state or "")
    if take is None or _WHICH_HAND.search(f"{start} {take.before} {take.after}"):
        return []
    held = _HOLDING.search(start) or _HOLDING.search(take.before)
    if held is None or _FREEING.search(take.before):
        return []
    opening = f"{start} {take.before}"
    again = [
        prop for prop in props if _says(opening, _head(prop)) and _says(take.after, _head(prop))
    ]
    if again:
        return [_held_issue(listed, again[0], take.verb)]
    return [_full_hand_issue(listed, take.verb, held.group(0))]


def _full_hand_issue(listed: ListedShot, verb: str, held: str) -> Issue:
    path = f"{listed.path}.action"
    return Issue(
        path,
        f"In shot {shown(listed.shot.id)} a hand that holds a thing then {verb} another, and "
        "nothing frees it first, so the model may draw a third hand or lose what is held.",
        f"shot {shown(listed.shot.id)} says {shown(held)} before {shown(verb)} and frees no hand",
        FixKind.CREATIVE,
        "Free a hand before the take, such as setting the cup down first, or say which hand is "
        "free; one hand holds one thing.",
    )


def _held_issue(listed: ListedShot, prop: Prop, verb: str) -> Issue:
    name, head = shown(prop.name), shown(_head(prop))
    return Issue(
        f"{listed.path}.action",
        f"In shot {shown(listed.shot.id)} a hand {verb} the prop {name} while the start already "
        "has it in a hand, so the model draws a second copy to take.",
        f"shot {shown(listed.shot.id)} has {head} in a hand before {shown(verb)}, then {verb} "
        f"{head}",
        FixKind.CREATIVE,
        f"Start the take with {name} where it lies, or move it from one hand to the other with a "
        "verb that passes it; a prop is one copy from storage to use.",
    )


def _twice_issue(listed: ListedShot, prop: Prop, phrase: str) -> Issue:
    name = shown(prop.name)
    return Issue(
        f"{listed.path}.action",
        f"Shot {shown(listed.shot.id)} asks for {shown(phrase)} while it shows the prop {name} "
        "once, so the model draws the picture of the prop twice.",
        f"{listed.path}.action holds {shown(phrase)}; {listed.path}.props lists {shown(prop.id)}",
        FixKind.CREATIVE,
        f"Make the second one a prop of its own with its own plate, or keep one {name} in the "
        "shot.",
    )
