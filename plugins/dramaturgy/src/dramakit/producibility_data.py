"""The limits of data/producibility.json: what a shot may ask of the video models before it is
marked as a risk. Every number in it is a heuristic read from the judged takes of four films.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.evidence import Evidence
from dramakit.jsondata import (
    as_choice,
    as_list,
    as_number,
    as_object,
    as_text,
    as_texts,
    as_whole,
    broken,
    guarded,
    optional_number,
    read_each,
    read_evidence_list,
)
from dramakit.strict_json import read_json_file
from dramakit.text import one_line, spelling_key
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "producibility.json"

_TOP_KEYS = (
    "what",
    "evidence",
    "counts",
    "kinds",
    "simple_moves",
    "scale",
    "face_out",
    "high_when_medium",
    "rubric",
)
COUNT_IDS = ("references", "props", "people")


class Risk(StrEnum):
    """The class of a shot, from the mildest to the harshest."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return tuple(Risk).index(self)


@dataclass(frozen=True)
class CountLimit:
    """How many references, props or people make a shot medium or high risk."""

    id: str
    medium_from: int | None
    high_from: int
    restage: str

    def __post_init__(self) -> None:
        if self.id not in COUNT_IDS:
            raise ValueError(f"a count limit is one of {', '.join(COUNT_IDS)}, got {self.id!r}")
        require_text(self.restage, f"the restaging of the count {self.id}")
        if self.medium_from is not None and self.medium_from >= self.high_from:
            raise ValueError(
                f"the count {self.id} is high from {self.high_from}, not above its medium"
            )

    def risk_of(self, number: int) -> Risk:
        if number >= self.high_from:
            return Risk.HIGH
        if self.medium_from is not None and number >= self.medium_from:
            return Risk.MEDIUM
        return Risk.LOW


@dataclass(frozen=True)
class Kind:
    """A kind of ask that a word list recognises in the texts of a shot."""

    id: str
    risk: Risk
    restage: str
    words: tuple[str, ...]

    def __post_init__(self) -> None:
        require_text(self.id, "the id of a kind of ask")
        require_text(self.restage, f"the restaging of the kind {self.id}")
        if self.risk is Risk.LOW:
            raise ValueError(f"the kind {self.id} is low risk, which names no reason")
        if not self.words:
            raise ValueError(f"the kind {self.id} has no words")
        for word in self.words:
            if not spelling_key(word) or one_line(word) != word:
                raise ValueError(f"the word {word!r} of the kind {self.id} is not a clean word")


@dataclass(frozen=True)
class ScaleLimit:
    """A prop next to a person: the person's height and the ratios that make the pair high risk."""

    person_height_cm: float
    small_below: float
    large_above: float
    restage: str

    def __post_init__(self) -> None:
        if self.person_height_cm <= 0 or not 0 < self.small_below < self.large_above:
            raise ValueError(
                "the scale limit needs a positive person height and 0 < small_below < large_above"
            )
        require_text(self.restage, "the restaging of the scale limit")


@dataclass(frozen=True)
class ProducibilityTable:
    """The shipped limits, the evidence behind them and the cut-offs that read the shots as a
    score for the rubric.
    """

    what: str
    evidence: tuple[Evidence, ...]
    counts: tuple[CountLimit, ...]
    kinds: tuple[Kind, ...]
    simple_moves: tuple[str, ...]
    scale: ScaleLimit
    face_out_restage: str
    high_when_medium: int
    two_up_to: float
    one_up_to: float

    def __post_init__(self) -> None:
        require_text(self.what, "what the producibility limits are")
        if not self.evidence:
            raise ValueError("the producibility limits need at least one evidence entry")
        if sorted(each.id for each in self.counts) != sorted(COUNT_IDS):
            raise ValueError(f"the counts are exactly {', '.join(COUNT_IDS)}")
        if self.high_when_medium < 2:
            raise ValueError("high_when_medium is two or more, since one reason is already medium")
        if not 0 <= self.two_up_to < self.one_up_to <= 1:
            raise ValueError("the rubric shares are 0 <= two_up_to < one_up_to <= 1")

    def count(self, name: str) -> CountLimit:
        return next(each for each in self.counts if each.id == name)

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        yield "producibility", self.evidence


ProducibilitySource = Callable[[], ProducibilityTable]


def load_producibility(path: Path | None = None) -> ProducibilityTable:
    """Loads the shipped limits, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the producibility file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    table = parse_producibility(data, str(target))
    LOG.info("loaded %d kinds of ask from %s", len(table.kinds), target)
    return table


@cache
def shipped_producibility() -> ProducibilityTable:
    """The limits the plugin ships, read once: they are the same for every package."""
    return load_producibility()


def parse_producibility(data: object, source: str) -> ProducibilityTable:
    """Builds the table from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    what = guarded(problems, lambda: as_text(top["what"], "what"), "")
    evidence: tuple[Evidence, ...] = guarded(
        problems, lambda: read_evidence_list(top["evidence"], "evidence"), ()
    )
    counts = read_each(problems, "counts", _list(problems, top, "counts"), _count)
    kinds = read_each(problems, "kinds", _list(problems, top, "kinds"), _kind)
    simple: tuple[str, ...] = guarded(
        problems, lambda: as_texts(top["simple_moves"], "simple_moves"), ()
    )
    scale = guarded(problems, lambda: _scale(top["scale"]), None)
    face_out = guarded(problems, lambda: _face_out(top["face_out"]), "")
    medium = guarded(problems, lambda: as_whole(top["high_when_medium"], "high_when_medium"), 0)
    rubric = guarded(problems, lambda: _rubric(top["rubric"]), (0.0, 0.0))
    if problems or scale is None:
        raise broken(source, problems or ["scale is missing"])
    try:
        return ProducibilityTable(
            what, evidence, tuple(counts), tuple(kinds), simple, scale, face_out, medium, *rubric
        )
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _list(problems: list[str], top: dict[str, object], name: str) -> list[object]:
    return guarded(problems, lambda: as_list(top[name], name), [])


def _count(raw: object) -> CountLimit:
    obj = as_object(raw, "the count", ("id", "medium_from", "high_from", "restage"))
    medium = optional_number(obj, "medium_from", "the count")
    return CountLimit(
        id=as_text(obj["id"], "id"),
        medium_from=None if medium is None else int(medium),
        high_from=as_whole(obj["high_from"], "high_from"),
        restage=as_text(obj["restage"], "restage"),
    )


def _kind(raw: object) -> Kind:
    obj = as_object(raw, "the kind", ("id", "risk", "restage", "words"))
    return Kind(
        id=as_text(obj["id"], "id"),
        risk=as_choice(obj["risk"], "risk", Risk),
        restage=as_text(obj["restage"], "restage"),
        words=as_texts(obj["words"], "words"),
    )


def _scale(raw: object) -> ScaleLimit:
    obj = as_object(raw, "scale", ("person_height_cm", "small_below", "large_above", "restage"))
    return ScaleLimit(
        person_height_cm=as_number(obj["person_height_cm"], "person_height_cm"),
        small_below=as_number(obj["small_below"], "small_below"),
        large_above=as_number(obj["large_above"], "large_above"),
        restage=as_text(obj["restage"], "restage"),
    )


def _face_out(raw: object) -> str:
    return as_text(as_object(raw, "face_out", ("restage",))["restage"], "restage")


def _rubric(raw: object) -> tuple[float, float]:
    obj = as_object(raw, "rubric", ("two_up_to", "one_up_to"))
    return as_number(obj["two_up_to"], "two_up_to"), as_number(obj["one_up_to"], "one_up_to")
