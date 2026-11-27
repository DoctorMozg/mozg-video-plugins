"""The closed list of tags a verdict may carry, read from the journal tags data file."""

from __future__ import annotations

import argparse
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from falkit.config import JOURNAL_TAGS_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
# The tag that fal's content filter earns by itself, with no one to say it.
FILTER_TAG = "filter"
_NAME = re.compile(r"[a-z][a-z0-9_]*")


class JournalTagError(FalError):
    """The tags data file breaks a rule of its own format, or a tag is not on the list."""


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, JournalTagError)

    def tags(self, document: object) -> dict[str, str]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "decided_on", "what", "tags"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_day(top, "decided_on", "the file")
        self.require_text(top, "what", "the file")
        rows = self.as_object(top["tags"], "tags")
        found = {name: self._definition(name, raw) for name, raw in rows.items()}
        if FILTER_TAG not in found:
            raise self.failure("tags", f"must hold {FILTER_TAG!r}, which the code assigns itself")
        return found

    def _definition(self, name: str, raw: object) -> str:
        where = f"tags/{name}"
        if not _NAME.fullmatch(name):
            raise self.failure(where, "is not a usable tag name")
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("definition",))
        return self.require_text(body, "definition", where)


@dataclass(frozen=True)
class JournalTags:
    """The tags a verdict may carry, each with its one-line definition, in the order of the file."""

    definitions: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "definitions", MappingProxyType(dict(self.definitions)))

    @classmethod
    def parse(cls, document: object, origin: str = "journal tags data") -> JournalTags:
        return cls(_Reader(origin).tags(document))

    @classmethod
    def load(cls, path: Path = JOURNAL_TAGS_PATH) -> JournalTags:
        try:
            document = read_json_file(path, "journal tags data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("journal tags data %s cannot be read: %s", path, error)
            raise JournalTagError(str(error)) from error
        tags = cls.parse(document, str(path))
        LOG.debug("journal tags data %s: %d tags", path, len(tags.definitions))
        return tags

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self.definitions)

    def require(self, tags: object) -> tuple[str, ...]:
        """The tags of a verdict, each once and on the list; anything else is refused by name."""
        if not isinstance(tags, list | tuple):
            raise JournalTagError(f"tags must be a list, got {quoted(tags)}")
        for tag in tags:
            if tag not in self.definitions:
                raise JournalTagError(
                    f"{quoted(tag)} is not a journal tag; the tags are {', '.join(self.names)}"
                )
        return tuple(dict.fromkeys(tags))


@lru_cache(maxsize=1)
def shipped_tags() -> JournalTags:
    """The list that came with the plugin, read once per process."""
    return JournalTags.load()


def tag_name(text: str) -> str:
    """A command-line tag: it must be on the shipped list, or the option is refused by name."""
    found = text.strip()
    try:
        return shipped_tags().require([found])[0]
    except JournalTagError as error:
        raise argparse.ArgumentTypeError(str(error)) from None
