"""The owner's words about a place, a scene or a shot, kept as said; a "no X" in them keeps X out
of the pictures at once, the way the owner meant it.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dramakit.errors import DramaError
from dramakit.keep_out import KeepOut
from dramakit.package_edit import (
    PackageFile,
    read_package_file,
    with_members,
    write_package_file,
)

LOG = logging.getLogger(__name__)

# What says a thing is there instead when the owner gave no words for it.
PLAIN_INSTEAD = "Where it would be, the picture is plain and empty."
# A "no" that is not a thing: "no longer", "no more".
_NOT_THINGS = frozenset(
    {"longer", "more", "less", "one", "need", "way", "doubt", "problem", "idea"}
)
_WHERE = r"on|in|at|from|above|over|under|near|with|of|by|to|visible|showing|anywhere|at all"
_NO = re.compile(
    rf"\bno\s+(?:(?:a|an|the|any)\s+)?(?P<thing>[a-z][a-z'-]*(?:\s+[a-z][a-z'-]*)*?)"
    rf"(?=\s+(?:{_WHERE})\b|[,.;:!?]|$)",
    re.IGNORECASE,
)
_MOST_WORDS = 3


class Scope(StrEnum):
    PLACE = "place"
    SCENE = "scene"
    SHOT = "shot"


# The list of the package that holds each kind, and the member of a note that names one.
_LISTS = {Scope.PLACE: "locations", Scope.SCENE: "scenes", Scope.SHOT: "shots"}


@dataclass(frozen=True)
class Added:
    note_id: str
    kept_out: tuple[KeepOut, ...]
    layout_kept: bool


def keep_out_things(words: str) -> list[str]:
    """The things a text says there is none of, as short as it names them: "no lamp on top" is
    the lamp. A "no" that names no thing, such as "no longer", is none.
    """
    found: list[str] = []
    for match in _NO.finditer(words):
        thing = " ".join(match["thing"].lower().split())
        words_of = thing.split()
        if thing and words_of[0] not in _NOT_THINGS and len(words_of) <= _MOST_WORDS:
            found.append(thing)
    return found


def add_note(
    package: Path, scope: Scope, target: str, words: str, instead: str | None, stamp: str
) -> Added:
    """Writes the note, and an entry for each "no X" in it, into the package file."""
    if not words.strip():
        raise DramaError("a note needs the owner's words, got blank text")
    original = read_package_file(package)
    item = _item(original.document, scope, target)
    notes = [*_list(original.document, "owner_notes")]
    note_id = f"n{len(notes) + 1}"
    notes.append({"id": note_id, "at": stamp, "text": words, f"{scope.value}_id": target})
    kept = _list(item, "keep_out")
    held = {str(each.get("what", "")).casefold() for each in kept if isinstance(each, dict)}
    added = _entries(keep_out_things(words), held, instead or PLAIN_INSTEAD)
    kept.extend({"what": each.what, "instead": each.instead} for each in added)
    layout_kept = _write(original, scope, target, kept, notes)
    LOG.info(
        "note %s kept for %s %s, keeping out %s", note_id, scope, target, [e.what for e in added]
    )
    return Added(note_id, tuple(added), layout_kept)


def lift(package: Path, scope: Scope, target: str, what: str) -> bool:
    """Takes the entry that keeps `what` out of the place, scene or shot; the notes stay as the
    record of what was said. Says whether the file kept its layout.
    """
    original = read_package_file(package)
    item = _item(original.document, scope, target)
    kept = _list(item, "keep_out")
    left = [
        each
        for each in kept
        if not (isinstance(each, dict) and each.get("what", "").casefold() == what.casefold())
    ]
    if len(left) == len(kept):
        listed = ", ".join(str(each.get("what")) for each in kept if isinstance(each, dict))
        raise DramaError(
            f"{scope.value} {target} keeps out {listed or 'nothing'}, "
            f"so it has no entry for {what!r}"
        )
    LOG.info("entry %r lifted from %s %s", what, scope, target)
    return _write(original, scope, target, left, _list(original.document, "owner_notes"))


def _entries(things: list[str], held: set[str], instead: str) -> list[KeepOut]:
    found: list[KeepOut] = []
    for thing in things:
        if thing.casefold() in held:
            continue
        held.add(thing.casefold())
        try:
            found.append(KeepOut(what=thing, instead=instead))
        except ValueError as error:
            raise DramaError(f"cannot keep {thing!r} out: {error}") from error
    return found


def _list(owner: Mapping[str, object], name: str) -> list[object]:
    held = owner.get(name)
    return list(held) if isinstance(held, list) else []


def _item(document: Mapping[str, object], scope: Scope, target: str) -> dict[str, object]:
    for each in _list(document, _LISTS[scope]):
        if isinstance(each, dict) and each.get("id") == target:
            return each
    raise DramaError(f"{target} is no {scope.value} of the package")


def _write(
    original: PackageFile, scope: Scope, target: str, kept: list[object], notes: list[object]
) -> bool:
    items = [
        _with_keep_out(each, kept) if isinstance(each, dict) and each.get("id") == target else each
        for each in _list(original.document, _LISTS[scope])
    ]
    members: dict[str, object] = {_LISTS[scope]: items}
    if notes:
        members["owner_notes"] = notes
    return write_package_file(original, with_members(original.document, members))


def _with_keep_out(item: dict[str, object], kept: list[object]) -> dict[str, object]:
    others = {key: value for key, value in item.items() if key != "keep_out"}
    return {**others, "keep_out": kept} if kept else others
