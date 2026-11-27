"""SHT-092: a big vehicle that moves inside a take, and a gangway that has no size."""

from __future__ import annotations

import logging
import re

from dramakit.allowance import Allowance, allowed
from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown
from dramakit.vocab_shared import ShotText, shot_texts

LOG = logging.getLogger(__name__)

# The word lists are the plugin's own, made from one film's failed vehicle takes; 5 of 6 fires
# were true on 12 packages, 2026-11-19, and the 4 of 8 moving cars missed were then added.
# A small boat is left out: a dinghy drifting is a take a generator holds.
_SENTENCES = re.compile(r"(?<=[.!?])\s+|[;\n]")
_VEHICLE = re.compile(
    r"\b(?:yachts?|ships?|liners?|airliners?|airplanes?|aeroplanes?|planes?|jets?|aircraft"
    r"|helicopters?|trains?|locomotives?|trams?|cars?|limousines?|limos?|trucks?|buses|bus|vans?)\b",
    re.IGNORECASE,
)
_MOTION = re.compile(
    r"\b(?:driv(?:e|es|ing)|drove|sail(?:s|ed|ing)?|taxi(?:s|es|ed|ing)?|tak(?:es|ing) off"
    r"|lift(?:s|ing)? off|land(?:s|ed|ing)?|depart(?:s|ed|ing)?"
    r"|pull(?:s|ed|ing)? (?:away|out|off|in)"
    r"|leav(?:es|ing)|cruis(?:es|ed|ing)|glid(?:e|es|ed|ing)|rac(?:es|ed|ing)|speed(?:s|ed|ing)?"
    r"|accelerat\w*|roll(?:s|ed|ing)? (?:\w+ ){0,3}?(?:away|off|past|by|out|forward)"
    r"|pass(?:es|ed|ing)? by|launch(?:es|ed|ing)?|lurch(?:es|ed|ing)?|creep(?:s|ing)?|crept"
    # A roar or an ease moves nothing alone: "the engine roars", "eases her grip".
    r"|roar(?:s|ed|ing)? (?:past|away|off|by|up|out|in|through|along|down)"
    r"|eas(?:es|ed|ing) (?:to a halt|forward|out|in|away|off|into|up)"
    r"|head(?:s|ed|ing)? (?:out|off)|set(?:s|ting)? off|motor(?:s|ed|ing)?|steam(?:s|ed|ing)?"
    r"|arriv(?:es|ed|ing)|approach(?:es|ed|ing)?|speeds? past)\b",
    re.IGNORECASE,
)
_BOARDING = re.compile(
    r"\b(?:gangways?|airstairs?|air[- ]stairs?|passerelles?|boarding (?:stairs?|ramps?|steps?))\b",
    re.IGNORECASE,
)

_FIX = (
    "Do not move the vehicle inside the take: hold it still at the start and show the place "
    "empty after a cut, two shots, there and then gone, and let a shot of the people carry the "
    "leaving."
)
_RESTAGE = (
    "Keep the vehicle in the film but restage it: a locked-off prop with a moving background, "
    "or a departure as two cuts, the vehicle there and then gone."
)


def vehicle_motion(subject: Subject) -> list[Issue]:
    """SHT-092: a generator draws a yacht, a plane, a train or a car moving at the wrong scale
    or the wrong way, so its leaving is two shots; a gangway or airstair is told its size.
    """
    package = subject.package
    issues = [
        _motion_issue(listed, part, hit, package.brief.allowances)
        for listed in generated_shots(package)
        for part in shot_texts(listed)
        if (hit := _moving(part.text))
    ]
    issues.extend(_gangway_issues(package))
    LOG.debug("%d vehicle findings in %d shots", len(issues), len(package.shots))
    return issues


def _moving(text: str) -> tuple[str, str] | None:
    """The vehicle and the verb of the first sentence that holds both."""
    for sentence in _SENTENCES.split(text):
        vehicle, motion = _VEHICLE.search(sentence), _MOTION.search(sentence)
        if vehicle and motion:
            return vehicle.group(0), motion.group(0)
    return None


def _motion_issue(
    listed: ListedShot, part: ShotText, hit: tuple[str, str], allowances: tuple[Allowance, ...]
) -> Issue:
    vehicle, motion = hit
    where = f"{part.path} holds {shown(vehicle)} and {shown(motion)}"
    ids = (listed.shot.id, vehicle)
    if (found := allowed(allowances, "SHT-092", ids, part.text)) is not None:
        # The brief allows the car, but generation failed these shots, so the risk stays.
        return Issue(
            part.path,
            f"Shot {shown(listed.shot.id)} moves a {vehicle.lower()} ({shown(motion)}) inside one "
            f"take, which the brief allows ({found.note}), but generation has failed such "
            "shots every time.",
            where,
            FixKind.CREATIVE,
            _RESTAGE,
        )
    return Issue(
        part.path,
        f"Shot {shown(listed.shot.id)} moves a {vehicle.lower()} ({shown(motion)}) inside one "
        "take, and generators draw a big vehicle's motion badly.",
        where,
        FixKind.CREATIVE,
        _FIX,
    )


def _gangway_issues(package: Package) -> list[Issue]:
    return [
        Issue(
            f"props[{place}].size_cm",
            f"The prop {shown(prop.id)} is a gangway or an airstair with no size, so a take draws "
            "it as long as the ship or the plane it serves.",
            f"props[{place}].size_cm and size_axis are not both set on {shown(prop.name)}",
            FixKind.CREATIVE,
            "Give it a size_cm and the axis it is measured along, its length for a gangway or "
            "its height for an airstair, so the prompt can say how big it is next to a person.",
        )
        for place, prop in enumerate(package.props)
        if not prop.has_size and _BOARDING.search(f"{prop.id} {prop.name} {prop.spec or ''}")
    ]
