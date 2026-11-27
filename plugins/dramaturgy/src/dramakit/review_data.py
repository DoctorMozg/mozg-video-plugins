"""What a run does at each length of piece: how deep the review goes and which questions the
user is asked, the cut-offs of the rubric the review scores with, and the labels a judge gives.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.gates import Question
from dramakit.validate import require_positive, require_whole

_WORD = re.compile(r"[a-z][a-z0-9-]*")
_RULE_ID = re.compile(r"[A-Z]{3}-[0-9]{3}")

# The format of the research grid; the cut-offs below are data, the shape of the grid is not.
CRITERIA = 12
SCORES = (0, 1, 2)
MAX_TOTAL = CRITERIA * max(SCORES)
RUBRIC_ROWS = ("ship_from", "revise_from", "guarded_criteria")


def _word(value: object, what: str) -> str:
    if not isinstance(value, str) or not _WORD.fullmatch(value):
        raise ValueError(f"{what} is a lower case word joined by dashes; got {value!r}")
    return value


@dataclass(frozen=True)
class RuntimeClass:
    """A length of piece: the passes that join the review once a piece is at least this long,
    and the questions the run puts to the user at that length.
    """

    seconds: int
    joins: tuple[str, ...]
    audition: bool
    questions: tuple[Question, ...]
    fact: Fact

    def __post_init__(self) -> None:
        require_whole(self.seconds, "the length of a runtime class", least=1)
        object.__setattr__(
            self,
            "joins",
            tuple(_word(name, f"a pass joining the {self.seconds} s class") for name in self.joins),
        )
        if not self.joins:
            raise ValueError(f"the {self.seconds} s class adds no pass to the review")
        if len(set(self.joins)) != len(self.joins):
            raise ValueError(f"the {self.seconds} s class lists a pass twice: {list(self.joins)}")
        if not isinstance(self.audition, bool):
            raise ValueError(f"audition of the {self.seconds} s class must be true or false")
        object.__setattr__(self, "questions", tuple(self.questions))
        if not self.questions:
            raise ValueError(f"the {self.seconds} s class puts no question to the user")


@dataclass(frozen=True)
class Rubric:
    """The totals that decide a verdict and the criteria that a zero keeps from `ship`."""

    ship_from: int
    revise_from: int
    guarded: tuple[int, ...]
    facts: Mapping[str, Fact]

    def __post_init__(self) -> None:
        require_whole(self.revise_from, "the total from which a piece is revised", least=1)
        require_whole(self.ship_from, "the total from which a piece ships", least=1)
        if not self.revise_from < self.ship_from <= MAX_TOTAL:
            raise ValueError(
                f"the totals must satisfy 0 < revise_from < ship_from <= {MAX_TOTAL}; "
                f"got revise_from {self.revise_from} and ship_from {self.ship_from}"
            )
        guarded = tuple(
            require_whole(number, "a guarded criterion", least=1) for number in self.guarded
        )
        if not guarded or len(set(guarded)) != len(guarded) or max(guarded) > CRITERIA:
            raise ValueError(
                f"the guarded criteria are distinct numbers from 1 to {CRITERIA}, "
                f"at least one; got {list(self.guarded)}"
            )
        object.__setattr__(self, "guarded", guarded)
        if set(self.facts) != set(RUBRIC_ROWS):
            raise ValueError(
                f"the rubric needs the rows {list(RUBRIC_ROWS)}, got {list(self.facts)}"
            )
        object.__setattr__(self, "facts", MappingProxyType(dict(self.facts)))


class LabelUnit(StrEnum):
    """What the path of a label names: an item of a list of the script map, a line of the script
    file, or a place anywhere in the piece for a label of the whole piece.
    """

    BEAT = "beat"
    FACT = "fact"
    LINE = "line"
    PIECE = "piece"


@dataclass(frozen=True)
class LabelKind:
    """A word a judge gives each unit of one kind, from a closed list that code counts."""

    name: str
    unit: LabelUnit
    values: tuple[str, ...]
    fact: Fact

    def __post_init__(self) -> None:
        _word(self.name, "the name of a label kind")
        if not isinstance(self.unit, LabelUnit):
            raise ValueError(f"the unit of the label {self.name} must be a LabelUnit")
        values = tuple(_word(value, f"a value of the label {self.name}") for value in self.values)
        if len(values) < 2 or len(set(values)) != len(values):
            raise ValueError(
                f"the label {self.name} needs two or more distinct values, got {list(values)}"
            )
        object.__setattr__(self, "values", values)


@dataclass(frozen=True)
class ExcerptRule:
    """A judged rule whose finding the gate keeps only with `least` distinct quoted excerpts."""

    rule: str
    least: int
    fact: Fact

    def __post_init__(self) -> None:
        if not isinstance(self.rule, str) or not _RULE_ID.fullmatch(self.rule):
            raise ValueError(f"an excerpt rule names a rule id such as SCR-039, got {self.rule!r}")
        # One excerpt is what every finding needs, so a row asks for more or says nothing.
        require_whole(self.least, f"the excerpts {self.rule} needs", least=2)


@dataclass(frozen=True)
class ReviewData:
    """The classes, the fallback pass, the rubric, the label kinds and the excerpts some rules
    need, with the evidence behind each row.
    """

    fallback: str
    assignment: Fact
    classes: tuple[RuntimeClass, ...]
    rubric: Rubric
    labels: tuple[LabelKind, ...]
    excerpts: tuple[ExcerptRule, ...]
    # The pass that reads a bound cut; it joins no class, as no stage of a package holds a cut.
    cut: str | None = None
    # The pass that reads an episode against its series canon: on every round of an episode but a
    # round on the cut, so it joins no class either.
    canon: str | None = None

    def __post_init__(self) -> None:
        _word(self.fallback, "the fallback pass")
        object.__setattr__(self, "classes", tuple(self.classes))
        if not self.classes:
            raise ValueError("the review needs at least one runtime class")
        lengths = [item.seconds for item in self.classes]
        if lengths != sorted(set(lengths)):
            raise ValueError(f"the runtime classes run from the shortest, once each; got {lengths}")
        joined = [name for item in self.classes for name in item.joins]
        twice = sorted({name for name in joined if joined.count(name) > 1})
        if twice:
            raise ValueError(f"the passes {twice} join the review at more than one class")
        if self.fallback not in self.classes[0].joins:
            raise ValueError(
                f"the fallback pass {self.fallback!r} must join at the shortest class, "
                f"or the rules of the passes that join later would go unread there"
            )
        if self.cut is not None and _word(self.cut, "the cut pass") in joined:
            raise ValueError(
                f"the cut pass {self.cut!r} joins a runtime class, and it runs only on a cut"
            )
        if self.canon is not None and _word(self.canon, "the canon pass") in joined:
            raise ValueError(
                f"the canon pass {self.canon!r} joins a runtime class, "
                f"and it runs only on an episode of a series"
            )
        if self.canon is not None and self.canon == self.cut:
            raise ValueError(f"the canon pass and the cut pass are both {self.canon!r}")
        object.__setattr__(self, "labels", tuple(self.labels))
        names = [kind.name for kind in self.labels]
        if len(set(names)) != len(names):
            raise ValueError(f"a label kind is listed twice: {names}")
        object.__setattr__(self, "excerpts", tuple(self.excerpts))
        ruled = [item.rule for item in self.excerpts]
        if len(set(ruled)) != len(ruled):
            raise ValueError(f"a rule is given its excerpts twice: {ruled}")

    @property
    def least_excerpts(self) -> Mapping[str, int]:
        """The quoted excerpts a finding of each listed rule needs; any other rule needs one."""
        return MappingProxyType({item.rule: item.least for item in self.excerpts})

    @property
    def evaluators(self) -> tuple[str, ...]:
        """Every pass the classes add, in the order they add them."""
        return tuple(name for item in self.classes for name in item.joins)

    @property
    def all_passes(self) -> tuple[str, ...]:
        """The passes of the classes, then the cut and canon passes, which join none."""
        outside = tuple(name for name in (self.cut, self.canon) if name is not None)
        return self.evaluators + outside

    def runtime_class(self, runtime_s: float) -> RuntimeClass:
        """The first class at least as long as the piece; a longer piece takes the last."""
        require_positive(runtime_s, "the runtime of a piece")
        for item in self.classes:
            if runtime_s <= item.seconds:
                return item
        return self.classes[-1]

    def passes_at(self, level: RuntimeClass) -> tuple[str, ...]:
        """The passes that run for a piece of this class: its own and those of every shorter one."""
        if level not in self.classes:
            raise ValueError(f"{level.seconds} s is not a class of this review")
        shorter = self.classes[: self.classes.index(level) + 1]
        return tuple(name for item in shorter for name in item.joins)

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        """Every row with its id, for the checks that hold a data file's evidence to account."""
        yield "assignment", self.assignment.evidence
        for item in self.classes:
            yield f"class.{item.seconds}", item.fact.evidence
        for name in RUBRIC_ROWS:
            yield f"rubric.{name}", self.rubric.facts[name].evidence
        for kind in self.labels:
            yield f"label.{kind.name}", kind.fact.evidence
        for excerpt in self.excerpts:
            yield f"excerpts.{excerpt.rule}", excerpt.fact.evidence
