"""The premise classes of data/premises.json: real-world breaks a shot may hold on purpose."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.jsondata import (
    as_choice,
    as_list,
    as_object,
    as_text,
    as_texts,
    broken,
    guarded,
    read_each,
    read_fact,
)
from dramakit.package_terms import Premise
from dramakit.strict_json import read_json_file
from dramakit.text import one_line, spelling_key
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "premises.json"

_TOP_KEYS = ("what", "premises")
_CLASS_KEYS = ("id", "what", "words", "evidence")

WordGroups = tuple[tuple[str, ...], ...]


def _checked_words(premise: Premise, groups: WordGroups) -> WordGroups:
    # A spelling in two groups would let one word stand for both, so keys are unique per class.
    if not groups:
        raise ValueError(f"the premise class {premise} has no words")
    seen: dict[str, str] = {}
    for position, group in enumerate(groups):
        if not group:
            raise ValueError(f"the word group {position} of the premise class {premise} is empty")
        for word in group:
            require_text(word, f"a word of the premise class {premise}")
            if one_line(word) != word:
                raise ValueError(
                    f"the word {word!r} of the premise class {premise} is not a clean line"
                )
            key = spelling_key(word)
            if not key:
                raise ValueError(f"the word {word!r} of the premise class {premise} has no letters")
            if key in seen:
                raise ValueError(
                    f"the premise class {premise} spells {seen[key]!r} and {word!r} alike"
                )
            seen[key] = word
    return groups


@dataclass(frozen=True, kw_only=True)
class PremiseClass:
    """One premise break, the words that name it in a shot and the sources behind it.
    A shot names the class when its texts hold a word of every group.
    """

    id: Premise
    fact: Fact
    words: WordGroups

    def __post_init__(self) -> None:
        if not isinstance(self.id, Premise):
            raise ValueError(f"a premise class id is a Premise, got {self.id!r}")
        groups = tuple(tuple(group) for group in self.words)
        object.__setattr__(self, "words", _checked_words(self.id, groups))

    @property
    def what(self) -> str:
        return self.fact.what

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        return self.fact.evidence


@dataclass(frozen=True)
class PremiseSet:
    """Every premise class of the contract's closed list, once each, in the order of the file."""

    what: str
    classes: tuple[PremiseClass, ...]

    def __post_init__(self) -> None:
        require_text(self.what, "what the premise classes are")
        if one_line(self.what) != self.what:
            raise ValueError("what the premise classes are must be a single clean line")
        object.__setattr__(self, "classes", tuple(self.classes))
        ids = [each.id for each in self.classes]
        twice = sorted({premise.value for premise in ids if ids.count(premise) > 1})
        if twice:
            raise ValueError(f"the premise classes {twice} are listed twice")
        missing = [premise.value for premise in Premise if premise not in ids]
        if missing:
            raise ValueError(f"the premise classes {missing} of the contract are not listed")

    def get(self, premise: Premise) -> PremiseClass:
        return next(each for each in self.classes if each.id is premise)

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        for each in self.classes:
            yield each.id.value, each.evidence


PremisesSource = Callable[[], PremiseSet]


def load_premises(path: Path | None = None) -> PremiseSet:
    """Loads the shipped classes, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the premises file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    premises = parse_premises(data, str(target))
    LOG.info("loaded %d premise classes from %s", len(premises.classes), target)
    return premises


@cache
def shipped_premises() -> PremiseSet:
    """The classes the plugin ships, read once: they are the same for every package."""
    return load_premises()


def parse_premises(data: object, source: str) -> PremiseSet:
    """Builds the premise set from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    what = guarded(problems, lambda: as_text(top["what"], "what"), "")
    raw: list[object] = guarded(problems, lambda: as_list(top["premises"], "premises"), [])
    classes = read_each(problems, "premises", raw, _premise_class)
    if problems:
        raise broken(source, problems)
    try:
        return PremiseSet(what, tuple(classes))
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _premise_class(raw: object) -> PremiseClass:
    obj = as_object(raw, "the class", _CLASS_KEYS)
    groups = as_list(obj["words"], "words")
    return PremiseClass(
        id=as_choice(obj["id"], "id", Premise),
        fact=read_fact(obj, "the class"),
        words=tuple(as_texts(group, f"words[{index}]") for index, group in enumerate(groups)),
    )
