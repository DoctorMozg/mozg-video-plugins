"""Names that language models pick for characters again and again, with the evidence for them."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.text import one_line
from dramakit.validate import require_text

_ID = re.compile(r"[a-z][a-z0-9_]*")
_SET_NAME = re.compile(r"[a-z][a-z0-9_]*")
_LANGUAGE = re.compile(r"[a-z]{2}")


def _checked(
    list_id: str, field: str, names: tuple[str, ...], words: int | None
) -> tuple[str, ...]:
    """The names of one field; `words` is the word count a name must have, None for two or more."""
    seen: set[str] = set()
    for name in names:
        require_text(name, f"a {field} name in the list {list_id}")
        if one_line(name) != name:
            raise ValueError(f"the {field} name {name!r} in the list {list_id} is not a clean line")
        count = len(name.split())
        if (words is None and count < 2) or (words is not None and count != words):
            wanted = "a given and a family name" if words is None else "one word"
            raise ValueError(f"the {field} name {name!r} in the list {list_id} must be {wanted}")
        if name.casefold() in seen:
            raise ValueError(f"the {field} names of the list {list_id} hold {name!r} twice")
        seen.add(name.casefold())
    return names


@dataclass(frozen=True, kw_only=True)
class NameList:
    """Names that one report or measurement found models choosing too often, and its sources."""

    id: str
    fact: Fact
    given: tuple[str, ...] = ()
    family: tuple[str, ...] = ()
    full: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID.fullmatch(self.id):
            raise ValueError(
                f"a name list id is a lower case word with underscores; got {self.id!r}"
            )
        object.__setattr__(self, "given", _checked(self.id, "given", tuple(self.given), 1))
        object.__setattr__(self, "family", _checked(self.id, "family", tuple(self.family), 1))
        object.__setattr__(self, "full", _checked(self.id, "full", tuple(self.full), None))
        if not (self.given or self.family or self.full):
            raise ValueError(f"the name list {self.id} holds no name")

    @property
    def what(self) -> str:
        return self.fact.what

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        return self.fact.evidence


@dataclass(frozen=True, kw_only=True)
class NameSet:
    """The name lists of one purpose in one language, such as the defaults of models in English."""

    name: str
    language: str
    what: str
    lists: tuple[NameList, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _SET_NAME.fullmatch(self.name):
            raise ValueError(
                f"a name set is called by a lower case word with underscores; got {self.name!r}"
            )
        if not isinstance(self.language, str) or not _LANGUAGE.fullmatch(self.language):
            raise ValueError(
                f"the language of a name set is a two letter lower case code such as 'en', "
                f"got {self.language!r}"
            )
        require_text(self.what, f"what the name set {self.name} holds")
        if one_line(self.what) != self.what:
            raise ValueError(f"what the name set {self.name} holds must be a single clean line")
        object.__setattr__(self, "lists", tuple(self.lists))
        if not self.lists:
            raise ValueError(f"the name set {self.id} holds no list")
        ids = [item.id for item in self.lists]
        twice = sorted({list_id for list_id in ids if ids.count(list_id) > 1})
        if twice:
            raise ValueError(f"the list ids {twice} are used twice in the name set {self.id}")

    @property
    def id(self) -> str:
        """What a rule names in `rests_on`: `llm_defaults.en`, then `/` and the list."""
        return f"{self.name}.{self.language}"

    def get(self, list_id: str) -> NameList:
        for item in self.lists:
            if item.id == list_id:
                return item
        ids = [item.id for item in self.lists]
        raise ValueError(f"there is no name list {list_id!r} in {self.id}; the ids are {ids}")

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        for item in self.lists:
            yield f"{self.id}/{item.id}", item.evidence
