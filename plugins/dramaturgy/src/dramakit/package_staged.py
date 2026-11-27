"""A package read before every stage is written: a member not written yet refuses to be read."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from types import MappingProxyType
from typing import TypeVar, cast

from dramakit.package import Package, ScriptMap, Tail
from dramakit.subject import Unavailable

Section = TypeVar("Section", Package, ScriptMap, Tail)


class _Unwritten:
    """Reading a member named in `unwritten` raises Unavailable with the reason, so a check that
    needs it is skipped and says why, instead of running on an empty stand-in.
    """

    unwritten: Mapping[str, str]

    def __getattribute__(self, name: str) -> object:
        reason = object.__getattribute__(self, "unwritten").get(name)
        if reason is not None:
            raise Unavailable(reason)
        return object.__getattribute__(self, name)

    def __repr__(self) -> str:
        # The generated repr reads every member, so it would raise for those not written.
        return f"<{type(self).__name__} without {', '.join(self.unwritten)}, not written yet>"


class StagedPackage(_Unwritten, Package):
    pass


class StagedScriptMap(_Unwritten, ScriptMap):
    pass


class StagedTail(_Unwritten, Tail):
    pass


_STAGED: dict[type, type] = {
    Package: StagedPackage,
    ScriptMap: StagedScriptMap,
    Tail: StagedTail,
}


def is_written(section: object, member: str) -> bool:
    """Whether `member` of a package or of one of its sections can be read; a package that is
    whole has every member written, one read stage by stage may still wait for some.
    """
    if not is_dataclass(section) or isinstance(section, type):
        raise ValueError(f"{section!r} is not a package or a section of one")
    if member not in {each.name for each in fields(section)}:
        raise ValueError(f"{type(section).__name__} has no member {member!r}")
    return member not in getattr(section, "unwritten", {})


def held_back(section: Section, unwritten: Mapping[str, str]) -> Section:
    """`section` with the members in `unwritten` (member to reason) refusing a read; a section
    with nothing unwritten is given back as it is.
    """
    staged = _STAGED.get(type(section))
    if staged is None:
        raise ValueError(f"a {type(section).__name__} has no form that holds members back")
    members = {member.name for member in fields(section)}
    unknown = sorted(set(unwritten) - members)
    if unknown:
        raise ValueError(f"{type(section).__name__} has no member {unknown[0]!r} to hold back")
    if not unwritten:
        return section
    clone = cast(Section, object.__new__(staged))
    for name in members:
        object.__setattr__(clone, name, getattr(section, name))
    object.__setattr__(clone, "unwritten", MappingProxyType(dict(unwritten)))
    return clone


def with_stand_ins(section: Section, members: tuple[str, ...]) -> Section:
    """`section` with each of `members` that is not written yet read as empty; a dotted member,
    such as `script.beats`, stands in within that section. Only a reader that an empty stand-in
    cannot make wrong, such as a count of words or a page of what is written so far, may read it.
    """
    unwritten = dict(getattr(section, "unwritten", {}))
    standing = [name for name in members if name in unwritten]
    inner: dict[str, list[str]] = {}
    for name in members:
        head, dot, rest = name.partition(".")
        if dot and head not in unwritten:
            inner.setdefault(head, []).append(rest)
    parts = {
        head: with_stand_ins(getattr(section, head), tuple(rest)) for head, rest in inner.items()
    }
    changed = {head: part for head, part in parts.items() if part is not getattr(section, head)}
    if not standing and not changed:
        return section
    clone = object.__new__(type(section))
    object.__getattribute__(clone, "__dict__").update(vars(section))
    for name in standing:
        object.__setattr__(clone, name, ())
        del unwritten[name]
    for head, part in changed.items():
        object.__setattr__(clone, head, part)
    object.__setattr__(clone, "unwritten", MappingProxyType(unwritten))
    return clone
