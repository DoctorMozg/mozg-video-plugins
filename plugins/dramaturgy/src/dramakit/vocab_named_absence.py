"""CHR-030: a text that names an object only to say it is absent or out of frame."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.keep_out import KeepOut
from dramakit.package import Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_PLACE = r"(?:the\s+)?(?:frame|shot|picture|image|view|sight|camera)"
_UNSEEN = (
    rf"(?:out\s+of\s+{_PLACE}|off[- ]?(?:screen|frame|camera)"
    rf"|not\s+(?:visible|seen|shown|in\s+{_PLACE})"
    rf"|never\s+(?:seen|shown|visible)|unseen|hidden)"
)
_WORD = r"(?!(?:is|are|stays?|remains?)\b)[a-z][a-z-]*"
_THING = rf"(?:{_WORD}\s+)?(?P<thing>{_WORD})"
_PATTERNS = (
    re.compile(
        rf"\b(?:its|their|the|a|an)\s+{_THING}(?:'s)?\s+(?:is\s+|are\s+|stays?\s+|remains?\s+)?{_UNSEEN}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\bno\s+{_THING}\s+(?:is\s+|are\s+)?(?:visible|shown|seen|in\s+{_PLACE})", re.IGNORECASE
    ),
    re.compile(
        rf"\bwithout\s+(?:a|an|the|any)\s+{_THING}\s+(?:visible|shown|in\s+{_PLACE})",
        re.IGNORECASE,
    ),
    re.compile(rf"\bwhere\s+the\s+{_THING}\s+is\s+{_UNSEEN}", re.IGNORECASE),
)
# Words a pattern catches in front of the object that are no object: "nobody is out of breath".
_NOT_OBJECTS = frozenset({"it", "this", "that", "he", "she", "they", "one", "all", "part", "rest"})


def named_absence(subject: Subject) -> list[Issue]:
    """CHR-030: an object named to say it is not there is drawn anyway, because a prompt that
    names a thing is read as asking for it; the text should say what is there instead.
    """
    package = subject.package
    texts = list(_texts(package))
    if not texts:
        raise Unavailable("no place, asset or shot has words to read")
    kept = {each.what.casefold() for each in _kept_out(package)}
    issues = [
        _issue(path, thing)
        for path, text in texts
        for thing in dict.fromkeys(_absent_things(text))
        if thing.casefold() not in kept
    ]
    LOG.debug("%d texts name an object only to say it is absent", len(issues))
    return issues


def _absent_things(text: str) -> Iterator[str]:
    for pattern in _PATTERNS:
        for match in pattern.finditer(text):
            thing = match["thing"].lower()
            if thing not in _NOT_OBJECTS:
                yield thing


def _kept_out(package: Package) -> Iterator[KeepOut]:
    for entries in (
        *(each.keep_out for each in package.locations),
        *(each.keep_out for each in package.scenes),
        *(each.keep_out for each in package.shots),
    ):
        yield from entries


def _texts(package: Package) -> Iterator[tuple[str, str]]:
    for place, location in enumerate(package.locations):
        yield from _fields(f"locations[{place}]", location, ("spec", "lighting", "close_spec"))
        for index, light in enumerate(location.light):
            yield f"locations[{place}].light[{index}].source", light.source
    for index, asset in enumerate(package.assets):
        yield from _fields(f"assets[{index}]", asset, ("brief",))
    for index, shot in enumerate(package.shots):
        yield from _fields(f"shots[{index}]", shot, ("action", "start_state", "end_state"))


def _fields(path: str, owner: object, names: tuple[str, ...]) -> Iterator[tuple[str, str]]:
    for name in names:
        text = getattr(owner, name, None)
        if isinstance(text, str):
            yield f"{path}.{name}", text


def _issue(path: str, thing: str) -> Issue:
    return Issue(
        path,
        f"The text names the {shown(thing)} only to say it is not there, which makes a generator "
        "draw it.",
        f"{path} names {shown(thing)} as absent or out of frame",
        FixKind.CREATIVE,
        f"Say what is there instead of the {thing} (for a light, what it falls from or on) and "
        f"leave the {thing} out of the words; if the owner said no to it, add it to keep_out "
        "with the sentence of what is there.",
    )
