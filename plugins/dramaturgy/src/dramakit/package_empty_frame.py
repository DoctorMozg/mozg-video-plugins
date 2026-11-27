"""SHT-047 and SHT-048: a generated shot that lists who is in the frame does not empty it."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package, Shot
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def empty_frame_characters(subject: Subject) -> list[Issue]:
    """SHT-047: a generated shot with characters in it does not stage an empty frame."""
    package = subject.package
    listing = [listed for listed in _staged(package) if listed.shot.characters]
    if not listing:
        raise Unavailable("no generated shot that carries staging lists a character")
    told = [_characters_issue(listed) for listed in listing if _declares_empty(listed.shot)]
    LOG.debug(
        "%s: %d generated shots list characters and stage nobody", package.package_id, len(told)
    )
    return told


def empty_frame_props(subject: Subject) -> list[Issue]:
    """SHT-048: a generated shot with props and no character does not stage an empty frame."""
    package = subject.package
    listing = [
        listed for listed in _staged(package) if listed.shot.props and not listed.shot.characters
    ]
    if not listing:
        raise Unavailable("no generated shot that carries staging lists a prop and no character")
    told = [_props_issue(listed) for listed in listing if _declares_empty(listed.shot)]
    LOG.debug("%s: %d generated shots list props and stage nobody", package.package_id, len(told))
    return told


def _staged(package: Package) -> list[ListedShot]:
    """The generated shots with staging, since a shot with none says nothing of its frame."""
    staged = [listed for listed in generated_shots(package) if listed.shot.staging is not None]
    if not staged:
        raise Unavailable("no generated shot carries staging")
    return staged


def _declares_empty(shot: Shot) -> bool:
    return shot.staging is not None and not shot.staging.subjects


def _the(noun: str, ids: Sequence[str]) -> str:
    """`the character 'a'` or `the characters 'a' and 'b'`."""
    plural = noun if len(ids) == 1 else f"{noun}s"
    return f"the {plural} {and_list([shown(each) for each in ids])}"


def _characters_issue(listed: ListedShot) -> Issue:
    shot, path = listed.shot, f"{listed.path}.staging.subjects"
    who = _the("character", shot.characters)
    return Issue(
        path,
        f"The generated shot {shown(shot.id)} lists {who} and stages nobody, so its prompt sends "
        "the identity and the picture of everyone it lists and then says that nobody is in "
        "the frame.",
        f"{path} is empty, which says that nobody is in the frame, while "
        f"{listed.path}.characters lists {and_list([shown(each) for each in shot.characters])}",
        FixKind.CREATIVE,
        f"Place each listed character in {path} with a screen side and a facing, or take the "
        f"character out of {listed.path}.characters if nobody is to be seen in {shown(shot.id)}.",
    )


def _props_issue(listed: ListedShot) -> Issue:
    shot, path = listed.shot, f"{listed.path}.staging.subjects"
    what = _the("prop", shot.props)
    return Issue(
        path,
        f"The generated shot {shown(shot.id)} lists {what} and stages nobody, so its prompt "
        "describes what it lists and then says that nobody is in the frame.",
        f"{path} is empty, which says that nobody is in the frame, while "
        f"{listed.path}.props lists {and_list([shown(each) for each in shot.props])} and "
        f"{listed.path}.characters lists none",
        FixKind.CREATIVE,
        f"Place each listed prop in {path} with a screen side and a facing. If the frame is meant "
        "to hold no person, waive this with that reason.",
    )
