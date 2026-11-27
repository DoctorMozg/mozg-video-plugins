"""One thing the `data` command can show, and how an id from the command line finds it."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from types import MappingProxyType

from dramakit.evidence import Evidence
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

# How many ids a message lists before it sends the reader to `data list`.
_LISTED = 12


def jsonable(value: object) -> object:
    """The value as JSON data: dataclasses and mappings become objects, tuples and lists lists."""
    if isinstance(value, Enum):
        return jsonable(value.value)
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: jsonable(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return named(value)
    # Sets are left out on purpose: their order changes with the hash seed.
    if isinstance(value, list | tuple):
        return [jsonable(item) for item in value]
    raise ValueError(f"{type(value).__name__} cannot be shown as data: {value!r}")


def named(members: Mapping[str, object]) -> dict[str, object]:
    """The members of a mapping with plain text names and JSON data as values."""
    return {_member_name(name): jsonable(item) for name, item in members.items()}


def _member_name(name: object) -> str:
    if isinstance(name, Enum):
        return str(name.value)
    if isinstance(name, str):
        return name
    raise ValueError(f"a name of data must be text, got {name!r}")


@dataclass(frozen=True)
class Entry:
    """A row with the sources behind it, or a group of rows that has no sources of its own."""

    id: str
    what: str
    values: Mapping[str, object]
    summary: str = ""
    aliases: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    rows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_text(self.id, "the id of a data entry")
        require_text(self.what, f"what {self.id} says")
        object.__setattr__(self, "aliases", tuple(self.aliases))
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "rows", tuple(self.rows))
        if bool(self.evidence) == bool(self.rows):
            raise ValueError(
                f"{self.id} is a row with evidence or a group of rows, not both nor none"
            )
        if self.id in self.aliases:
            raise ValueError(f"{self.id} lists its own id among its aliases")
        if not isinstance(self.values, Mapping):
            raise ValueError(f"the values of {self.id} must be named, got {self.values!r}")
        object.__setattr__(self, "values", MappingProxyType(named(self.values)))


def find_entry(kind: str, entries: Sequence[Entry], requested: str) -> Entry:
    """The entry that `requested` names by its id or an alias; else a ValueError listing the ids."""
    require_text(kind, "the kind of data")
    fits = [entry for entry in entries if requested == entry.id or requested in entry.aliases]
    if len(fits) == 1:
        LOG.debug("%r is the %s entry %s", requested, kind, fits[0].id)
        return fits[0]
    if fits:
        names = ", ".join(entry.id for entry in fits)
        raise ValueError(f"{requested!r} fits several {kind} entries, {names}; name one of them")
    if not entries:
        raise ValueError(f"there is no {kind} entry {requested!r}; the data holds none")
    raise ValueError(
        f"there is no {kind} entry {requested!r}; the ids are "
        f"{_listed(kind, [entry.id for entry in entries])}"
    )


def _listed(kind: str, ids: Sequence[str]) -> str:
    shown = ", ".join(ids[:_LISTED])
    if len(ids) <= _LISTED:
        return shown
    return f"{shown} and {len(ids) - _LISTED} more (`dramakit data list {kind}` prints them all)"
