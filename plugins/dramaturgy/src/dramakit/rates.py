"""The rates of one language: speech density, voice tempo, lip-sync budget and subtitle limits."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from dramakit.evidence import Binds, Evidence
from dramakit.text import one_line
from dramakit.validate import require_positive, require_text


class Unit(StrEnum):
    WORDS_PER_MINUTE = "words per minute"
    WORDS_PER_SECOND = "words per second"
    WORDS_PER_15_S = "words per 15 s"
    TIMES_NATURAL = "times the natural tempo"
    CHARACTERS_PER_LINE = "characters per line"
    LINES = "lines"
    CHARACTERS_PER_SECOND = "characters per second"
    SECONDS_PER_WORD = "seconds per word"
    SECONDS = "seconds"


# One group is read in one kind of unit, so a rate edited into the wrong unit fails on load.
GROUPS: dict[str, frozenset[Unit]] = {
    "density": frozenset({Unit.WORDS_PER_MINUTE}),
    "tempo": frozenset({Unit.WORDS_PER_SECOND}),
    "speed": frozenset({Unit.TIMES_NATURAL}),
    "lipsync": frozenset({Unit.WORDS_PER_15_S}),
    "script": frozenset({Unit.WORDS_PER_MINUTE}),
    "subtitles": frozenset({Unit.CHARACTERS_PER_LINE, Unit.LINES, Unit.CHARACTERS_PER_SECOND}),
    "supers": frozenset({Unit.SECONDS_PER_WORD, Unit.SECONDS}),
}

_RATE_ID = re.compile(r"(?P<group>[a-z]+)\.[a-z0-9]+(?:_[a-z0-9]+)*")
_LANGUAGE = re.compile(r"[a-z]{2}")


def _positive(number: float | None, what: str) -> float | None:
    return None if number is None else require_positive(number, what)


@dataclass(frozen=True)
class Rate:
    """One quantity: a value, a band, or a typical value inside a band, with what backs it."""

    id: str
    what: str
    unit: Unit
    evidence: tuple[Evidence, ...]
    value: float | None = None
    low: float | None = None
    high: float | None = None
    binds: Binds = field(default_factory=Binds)

    def __post_init__(self) -> None:
        match = _RATE_ID.fullmatch(self.id) if isinstance(self.id, str) else None
        if match is None or match["group"] not in GROUPS:
            raise ValueError(
                f"{self.id!r} is not a rate id: a group from {list(GROUPS)}, "
                "a dot and a lower case name"
            )
        require_text(self.what, f"what {self.id} measures")
        if one_line(self.what) != self.what:
            raise ValueError(f"what {self.id} measures must be a single clean line")
        allowed = GROUPS[match["group"]]
        if self.unit not in allowed:
            raise ValueError(
                f"{self.id} is in {self.unit.value}, but the {match['group']} group is in "
                f"{sorted(unit.value for unit in allowed)}"
            )
        object.__setattr__(self, "evidence", tuple(self.evidence))
        if not self.evidence:
            raise ValueError(f"{self.id} needs at least one evidence entry")
        for name in ("value", "low", "high"):
            object.__setattr__(self, name, _positive(getattr(self, name), f"{name} of {self.id}"))
        self._require_consistent_numbers()

    def _require_consistent_numbers(self) -> None:
        if self.value is None and self.low is None and self.high is None:
            raise ValueError(f"{self.id} gives no number: set a value, or a low and a high")
        if (self.low is None) != (self.high is None):
            raise ValueError(f"{self.id} gives one end of a band; low and high come together")
        if self.low is None or self.high is None:
            return
        if self.low > self.high:
            raise ValueError(f"{self.id} has a low of {self.low} above its high of {self.high}")
        if self.value is not None and not self.low <= self.value <= self.high:
            raise ValueError(
                f"{self.id} has a value of {self.value} outside its band {self.low} to {self.high}"
            )

    @property
    def group(self) -> str:
        return self.id.split(".", 1)[0]

    @property
    def number(self) -> float:
        """The single value; a rate that is only a band has none."""
        if self.value is None:
            raise ValueError(f"{self.id} is a band from {self.low} to {self.high}, not one value")
        return self.value

    @property
    def band(self) -> tuple[float, float]:
        """The low and the high end; a rate that is only a value has none."""
        if self.low is None or self.high is None:
            raise ValueError(f"{self.id} is the single value {self.value}, not a band")
        return self.low, self.high

    def as_dict(self) -> dict[str, object]:
        """The rate as it is written in the rates file; what is not set is left out."""
        data: dict[str, object] = {"id": self.id, "what": self.what, "unit": self.unit.value}
        for name, number in (("value", self.value), ("low", self.low), ("high", self.high)):
            if number is not None:
                data[name] = number
        if self.binds != Binds():
            data["binds"] = self.binds.as_dict()
        data["evidence"] = [entry.as_dict() for entry in self.evidence]
        return data


@dataclass(frozen=True)
class RatePack:
    """Every rate of one language, in id order; another language is another pack."""

    language: str
    rates: tuple[Rate, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.language, str) or not _LANGUAGE.fullmatch(self.language):
            raise ValueError(
                f"the language of a rate pack is a two letter lower case code such as 'en', "
                f"got {self.language!r}"
            )
        object.__setattr__(self, "rates", tuple(self.rates))
        if not self.rates:
            raise ValueError("a rate pack needs at least one rate")
        for before, after in zip(self.rates, self.rates[1:], strict=False):
            if before.id == after.id:
                raise ValueError(f"rate ids must be unique; {after.id} appears twice")
            if before.id > after.id:
                raise ValueError(
                    f"rates must be listed in id order; {after.id} comes after {before.id}"
                )
        for rate in self.rates:
            if rate.binds.language not in (None, self.language):
                raise ValueError(
                    f"{rate.id} is bound to the language {rate.binds.language!r}, "
                    f"but the pack is {self.language!r}"
                )

    def get(self, rate_id: str) -> Rate:
        for rate in self.rates:
            if rate.id == rate_id:
                return rate
        raise ValueError(
            f"there is no rate {rate_id!r}; the ids are {[rate.id for rate in self.rates]}"
        )

    def select(self, group: str | None = None) -> tuple[Rate, ...]:
        if group is not None and group not in GROUPS:
            raise ValueError(f"unknown group {group!r}; choose from {list(GROUPS)}")
        return tuple(rate for rate in self.rates if group is None or rate.group == group)

    def evidence_entries(self) -> Iterator[tuple[Rate, Evidence]]:
        for rate in self.rates:
            for entry in rate.evidence:
                yield rate, entry

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        for rate in self.rates:
            yield rate.id, rate.evidence

    def as_dict(self) -> dict[str, object]:
        return {"language": self.language, "rates": [rate.as_dict() for rate in self.rates]}
