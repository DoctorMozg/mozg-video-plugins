"""The fal MCP tools the guard knows, each in one class, as dated rows of the tools data file."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Literal, cast, get_args

from falkit.config import STALE_AFTER_DAYS, TOOLS_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole, require_text

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1

# `library` writes the user's fal library: saved assets, tags, collections and entities.
ToolClass = Literal["free", "platform_read", "billable", "upload", "account", "library", "blocked"]
TOOL_CLASSES: tuple[str, ...] = get_args(ToolClass)

_NAME = re.compile(r"[a-z][a-z0-9_]*")


class ToolDataError(FalError):
    """The tools data file breaks a rule of its own format; the message names the place."""


@dataclass(frozen=True)
class ToolSource:
    """A page of the vendor that a tool row was read from."""

    key: str
    url: str
    title: str


@dataclass(frozen=True)
class ToolRow:
    """One tool: its class, where it was seen, when, and why a blocked one is blocked."""

    name: str
    tool_class: ToolClass
    source: ToolSource
    verified_on: date
    note: str
    reason: str = ""

    def age_days(self, today: date) -> int:
        return (today - self.verified_on).days

    def is_stale(self, today: date) -> bool:
        return self.age_days(today) > STALE_AFTER_DAYS


def short_name(tool_name: str) -> str:
    """The name of the tool itself: what follows the last `__` of an MCP tool name."""
    return require_text(tool_name, "tool_name").rsplit("__", 1)[-1]


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, ToolDataError)

    def table(self, document: object) -> dict[str, ToolRow]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "sources", "tools"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        sources = self._sources(top["sources"])
        rows = self.as_object(top["tools"], "tools")
        if not rows:
            raise self.failure("tools", "must name at least one tool")
        return {name: self._row(name, raw, sources) for name, raw in rows.items()}

    def _sources(self, raw: object) -> dict[str, ToolSource]:
        table = self.as_object(raw, "sources")
        if not table:
            raise self.failure("sources", "must name at least one page")
        found: dict[str, ToolSource] = {}
        for key, entry in table.items():
            where = f"sources/{key}"
            body = self.as_object(entry, where)
            self.require_keys(body, where, ("url", "title"))
            found[key] = ToolSource(
                key, self.require_url(body, "url", where), self.require_text(body, "title", where)
            )
        return found

    def _row(self, name: str, raw: object, sources: Mapping[str, ToolSource]) -> ToolRow:
        where = f"tools/{name}"
        if not _NAME.fullmatch(name):
            raise self.failure(where, "is not a usable tool name")
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("class", "source", "verified_on", "note"), ("reason",))
        tool_class = cast(ToolClass, self.require_choice(body, "class", TOOL_CLASSES, where))
        source_key = self.require_text(body, "source", where)
        if source_key not in sources:
            raise self.failure(f"{where}/source", f"names {source_key!r}, which is not in sources")
        if (tool_class == "blocked") != ("reason" in body):
            raise self.failure(where, "a blocked tool needs a reason, and no other tool takes one")
        return ToolRow(
            name=name,
            tool_class=tool_class,
            source=sources[source_key],
            verified_on=self.require_day(body, "verified_on", where),
            note=self.require_text(body, "note", where),
            reason=self.optional_text(body, "reason", where),
        )


class ToolTable:
    """The classified tools; a name that has no row is not audited and the guard denies it."""

    def __init__(self, rows: Mapping[str, ToolRow]) -> None:
        self._rows = MappingProxyType(dict(rows))

    @classmethod
    def parse(cls, document: object, origin: str = "tools data") -> ToolTable:
        return cls(_Reader(origin).table(document))

    @classmethod
    def load(cls, path: Path = TOOLS_PATH) -> ToolTable:
        try:
            document = read_json_file(path, "tools data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("tools data %s cannot be read: %s", path, error)
            raise ToolDataError(str(error)) from error
        table = cls.parse(document, str(path))
        LOG.debug("tools data %s: %d classified tools", path, len(table.rows()))
        return table

    def rows(self) -> tuple[ToolRow, ...]:
        return tuple(self._rows.values())

    def names(self, tool_class: ToolClass) -> tuple[str, ...]:
        return tuple(row.name for row in self._rows.values() if row.tool_class == tool_class)

    def lookup(self, tool_name: str) -> ToolRow | None:
        """The row of an MCP tool name, matched on the part after the last `__`."""
        return self._rows.get(short_name(tool_name))

    def stale_rows(self, today: date) -> tuple[ToolRow, ...]:
        return tuple(row for row in self._rows.values() if row.is_stale(today))
