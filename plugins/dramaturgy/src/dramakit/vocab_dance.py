"""SHT-091: dance that generators draw badly, in a shot or asked of every shot by the brief."""

from __future__ import annotations

import logging
import re
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import is_blank, shown
from dramakit.vocab_shared import ShotText, shot_texts

LOG = logging.getLogger(__name__)

# The word lists are the plugin's own, made from one film's failed dance takes; UNTESTED as lists.
_SENTENCES = re.compile(r"(?<=[.!?])\s+|[;\n]")
_DANCE = re.compile(r"\b(?:danc\w*|choreograph\w*|waltz\w*|tango\w*|ballroom)\b", re.IGNORECASE)
_ROUTINE = re.compile(
    r"\b(?:routines?|footwork|spin(?:s|ning)?|spun|twirl\w*|pirouette\w*|dips? (?:her|him|them))\b"
    r"|\bchoreograph\w*|\blift\w*\s+(?:\w+\s+){0,3}(?:off the (?:ground|floor)|into the air"
    r"|overhead|above)",
    re.IGNORECASE,
)
_COUPLE = re.compile(
    r"\b(?:waltz\w*|tango\w*|slow[- ]danc\w*|together|partners?|couples?|each other|embrace\w*)\b",
    re.IGNORECASE,
)
# A limit that puts dance in all the shots, in either order of the words.
_EVERY = r"(?:every|each|all|any)\b[^.;]{0,40}\b(?:shots?|clips?|takes?|frames?)"
_EVERYWHERE = re.compile(
    rf"\b{_EVERY}[^.;]*{_DANCE.pattern}|{_DANCE.pattern}[^.;]*\b{_EVERY}", re.IGNORECASE
)

_FIX = (
    "Write small sharp moves a clip can hold, such as a shoulder roll, a head turn, a hair flick "
    "or a held pose, and keep a routine, spin, lift or couple dance out of the take."
)


_KINDS = (("a dance routine, spin or lift", _ROUTINE), ("a couple dance", _COUPLE))


class _Hit(NamedTuple):
    kind: str
    phrase: str


def _hits(text: str) -> list[_Hit]:
    found: list[_Hit] = []
    for sentence in _SENTENCES.split(text):
        if not _DANCE.search(sentence):
            continue
        for kind, pattern in _KINDS:
            match = pattern.search(sentence)
            if match and (kind, match.group(0)) not in found:
                found.append(_Hit(kind, match.group(0)))
    return found


def dance_routine(subject: Subject) -> list[Issue]:
    """SHT-091: a generated dance of many moves, a spin, a lift or two people dancing together
    plays badly; so does a brief that asks for dance in every shot.
    """
    package = subject.package
    issues = [
        _shot_issue(listed, part, hits)
        for listed in generated_shots(package)
        for part in shot_texts(listed)
        if (hits := _hits(part.text))
    ]
    issues.extend(_constraint_issues(package))
    LOG.debug("%d dance findings in %d shots", len(issues), len(package.shots))
    return issues


def _shot_issue(listed: ListedShot, part: ShotText, hits: list[_Hit]) -> Issue:
    kinds = and_list(list(dict.fromkeys(each.kind for each in hits)))
    phrases = ", ".join(shown(each.phrase) for each in hits)
    return Issue(
        part.path,
        f"Shot {shown(listed.shot.id)} asks for {kinds} ({phrases}), and generators draw it badly.",
        f"{part.path} holds {phrases}, which is {kinds}",
        FixKind.CREATIVE,
        _FIX,
    )


def _constraint_issues(package: Package) -> list[Issue]:
    return [
        Issue(
            f"brief.constraints[{place}]",
            "This limit puts dance in every shot, which pushes a move into takes where it plays "
            "badly.",
            text,
            FixKind.CREATIVE,
            "Ask for dance in some shots only, and write small sharp moves for them: a shoulder "
            "roll, a head turn, a hair flick or a held pose.",
        )
        for place, text in enumerate(package.brief.constraints)
        if not is_blank(text) and _EVERYWHERE.search(text)
    ]
