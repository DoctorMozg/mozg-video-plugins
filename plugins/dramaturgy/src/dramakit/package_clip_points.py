"""SHT-043: a footage shot names its clip and both points; a generated shot may name a window
and no clip, and a still or a title nothing of the three."""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Shot
from dramakit.package_terms import Origin
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


class _Part(NamedTuple):
    """A member of a shot that cuts a stretch out of a clip, and how a finding names it."""

    member: str
    named: str
    lacking: str


_PARTS = (
    _Part("clip_id", "a clip", "no clip"),
    _Part("in_s", "an in point", "no in point"),
    _Part("out_s", "an out point", "no out point"),
)
# The window of a generated shot is a stretch of its own take, so its points are not a clip's.
_WINDOW_MEMBERS = ("in_s", "out_s")


def clip_points(subject: Subject) -> list[Issue]:
    """SHT-043: only a footage shot is cut from a clip, and it names the clip and both points; a
    generated shot may carry the points of a window of its take, and no clip.
    """
    package = subject.package
    if not package.shots:
        raise Unavailable("the package has no shot")
    issues = [
        issue
        for place, shot in enumerate(package.shots)
        if (issue := _fault(place, shot)) is not None
    ]
    LOG.debug(
        "%s: %d shots whose clip range does not fit their origin", package.package_id, len(issues)
    )
    return issues


def _fault(place: int, shot: Shot) -> Issue | None:
    held = _held(shot)
    if shot.origin is Origin.FOOTAGE:
        lacking = tuple(part for part in _PARTS if part not in held)
        return _uncut(place, shot, lacking) if lacking else None
    allowed = _WINDOW_MEMBERS if shot.origin is Origin.GENERATED else ()
    excess = tuple(part for part in held if part.member not in allowed)
    return _cut_from_nothing(place, shot, excess, allowed) if excess else None


def _held(shot: Shot) -> tuple[_Part, ...]:
    given = {"clip_id": shot.clip_id, "in_s": shot.in_s, "out_s": shot.out_s}
    return tuple(part for part in _PARTS if given[part.member] is not None)


def _uncut(place: int, shot: Shot, lacking: tuple[_Part, ...]) -> Issue:
    path = f"shots[{place}]"
    members = and_list([part.member for part in lacking])
    return Issue(
        path,
        f"The footage shot {shown(shot.id)} names {and_list([part.lacking for part in lacking])}.",
        f"{path}.origin is footage and {path} lacks {members}; a footage shot is cut from the "
        "stretch of a clip that these name",
        FixKind.CREATIVE,
        f"Set {members} to the stretch of footage the shot is cut from, or give the shot another "
        "origin if no footage is cut for it.",
    )


def _cut_from_nothing(
    place: int, shot: Shot, held: tuple[_Part, ...], allowed: tuple[str, ...]
) -> Issue:
    path = f"shots[{place}]"
    members = and_list([part.member for part in held])
    holds = (
        f"a {shot.origin.value} shot holds {and_list(list(allowed))}, the window of its take, "
        "and never a clip"
        if allowed
        else "a shot of any origin but footage holds none of them"
    )
    return Issue(
        path,
        f"The {shot.origin.value} shot {shown(shot.id)} names "
        f"{and_list([part.named for part in held])}, and only a footage shot is cut from a clip.",
        f"{path}.origin is {shot.origin.value} and {path} holds {members}; {holds}",
        FixKind.CREATIVE,
        f"Take {members} out of the shot, or set its origin to footage if it is cut from the clip.",
    )
