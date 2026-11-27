"""How the path of a finding is read: a place in the package file, or a line of its script.
A list item is named by position, `shots[2]`, or by id, `shots[s03]`, which holds when items move.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import fields, is_dataclass
from typing import NamedTuple

from dramakit.validate import require_text

# An id in a bracket may carry a dot, which must not split a step.
_STEP = re.compile(r"(?P<name>[^.\[\]]+)(?P<keys>(?:\[[^\[\]]+\])*)")
_KEY = re.compile(r"\[([^\[\]]+)\]")
_POSITION = re.compile(r"[0-9]+")
# The id pattern of the contract, which a bracket may also hold with a colon in it.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]*")
_SCRIPT_PLACE = re.compile(r"(?P<file>.+):(?P<line>[0-9]+)")

# Told apart from None, which is a member that exists and holds nothing.
ABSENT = object()

# Where an item of a list is: its position, or its id.
Key = int | str


class Step(NamedTuple):
    """A member of the node before it, and the items entered below that member."""

    name: str
    keys: tuple[Key, ...] = ()


def script_place(path: str) -> tuple[str, int] | None:
    """The file and line of a place such as `harbour.fountain:12`, or None for any other path."""
    found = _SCRIPT_PLACE.fullmatch(require_text(path, "the path to look up"))
    if found is None or int(found["line"]) < 1:
        return None
    return found["file"], int(found["line"])


def parse_path(path: str) -> tuple[Step, ...] | None:
    """The steps of a package place such as `shots[2].action` or `shots[s03].action`, or None
    where the path is not written so. Digits alone in a bracket are a position, so an id of
    digits alone cannot be told from one; any other id of the contract's pattern is an id.
    """
    steps: list[Step] = []
    at = 0
    while True:
        found = _STEP.match(path, at)
        keys = None if found is None else _keys_of(found["keys"])
        if found is None or keys is None:
            return None
        steps.append(Step(found["name"], keys))
        at = found.end()
        if at == len(path):
            return tuple(steps)
        if path[at] != ".":
            return None
        at += 1


def path_of(steps: Iterable[Step]) -> str:
    """The path that `parse_path` reads as these steps."""
    return ".".join(step.name + "".join(f"[{key}]" for key in step.keys) for step in steps)


def _keys_of(brackets: str) -> tuple[Key, ...] | None:
    keys: list[Key] = []
    for held in _KEY.findall(brackets):
        if _POSITION.fullmatch(held):
            keys.append(int(held))
        elif _ID.fullmatch(held):
            keys.append(held)
        else:
            return None
    return tuple(keys)


def place_in(root: object, steps: Sequence[Step]) -> object:
    """The value below `root` at the steps, or `ABSENT` where there is none. The root is a package
    or the decoded JSON of one; an id step takes the first item of the list that has the id.
    """
    node = root
    for step in steps:
        node = _member(node, step.name)
        for key in step.keys:
            node = _item(node, key)
    return node


def document_place(document: object, path: str) -> object:
    """The value at a package place such as `shots[2].action` in the decoded JSON of a package
    file, or `ABSENT` where the file has none.
    """
    steps = parse_path(require_text(path, "the path to look up"))
    return ABSENT if steps is None else place_in(document, steps)


def canonical_path(path: str, root: object) -> str:
    """The path with each position written as the id of the item there, where that id names
    the item alone in its list and is not digits only; any other step, and a path that is no
    package place, such as a script line, stays as written. This is the form that is stored.
    """
    return _rewritten(path, root, _by_id)


def positional_path(path: str, root: object) -> str:
    """The inverse of `canonical_path`: each id written as the position of the first item
    that has it; an id that names no item stays.
    """
    return _rewritten(path, root, _by_position)


def _rewritten(path: str, root: object, rekey: Callable[[object, Key], Key]) -> str:
    steps = parse_path(path)
    if steps is None:
        return path
    node = root
    rewritten: list[Step] = []
    for step in steps:
        node = _member(node, step.name)
        keys: list[Key] = []
        for key in step.keys:
            keys.append(rekey(node, key))
            node = _item(node, key)
        rewritten.append(Step(step.name, tuple(keys)))
    # Left as it was when nothing changes, so that `[007]` is not respelled for nothing.
    return path if tuple(rewritten) == steps else path_of(rewritten)


def _by_id(items: object, key: Key) -> Key:
    if not isinstance(key, int) or not isinstance(items, list | tuple) or key >= len(items):
        return key
    named = _id_of(items[key])
    if named is None or not _ID.fullmatch(named) or _POSITION.fullmatch(named):
        return key
    # An id that two items share would send the second one to the first.
    return named if sum(_id_of(each) == named for each in items) == 1 else key


def _by_position(items: object, key: Key) -> Key:
    if isinstance(key, int) or not isinstance(items, list | tuple):
        return key
    return next((at for at, each in enumerate(items) if _id_of(each) == key), key)


def _id_of(item: object) -> str | None:
    named = _member(item, "id")
    return named if isinstance(named, str) and named else None


def _member(node: object, name: str) -> object:
    if is_dataclass(node) and not isinstance(node, type):
        return getattr(node, name) if name in {each.name for each in fields(node)} else ABSENT
    if isinstance(node, Mapping):
        return node.get(name, ABSENT)
    return ABSENT


def _item(node: object, key: Key) -> object:
    if not isinstance(node, list | tuple):
        return ABSENT
    if isinstance(key, int):
        return node[key] if key < len(node) else ABSENT
    return next((each for each in node if _id_of(each) == key), ABSENT)
