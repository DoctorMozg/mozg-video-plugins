"""What every profile has: a kind, a name a rule can cite, a revision, a statement and its rows."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from dramakit.facts import FactTable
from dramakit.rates import Rate, Unit
from dramakit.text import one_line
from dramakit.validate import require_text, require_whole

_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*")
_ROW_ID = re.compile(r"[a-z][a-z0-9_]*")


class ProfileKind(StrEnum):
    GENERATOR = "generator"
    VOICE = "voice"
    IMAGE = "image"
    MUSIC = "music"
    SOUND = "sound"


@dataclass(frozen=True, kw_only=True)
class Profile:
    """A name, a revision, a statement and rows; `ROWS` are the rows that hold a value."""

    KIND: ClassVar[ProfileKind]
    ROWS: ClassVar[tuple[str, ...]]

    name: str
    revision: int
    what: str
    facts: FactTable

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.fullmatch(self.name):
            raise ValueError(
                "a profile name is lower case letters, digits, dots, dashes and underscores, "
                f"such as seedance-2.5; got {self.name!r}"
            )
        object.__setattr__(
            self, "revision", require_whole(self.revision, f"the revision of {self.name}", 1)
        )
        require_text(self.what, f"what the profile {self.name} describes")
        if one_line(self.what) != self.what:
            raise ValueError(f"what the profile {self.name} describes must be a single clean line")
        for row_id in self.facts.facts:
            if not _ROW_ID.fullmatch(row_id):
                raise ValueError(
                    f"a row id of {self.name} is a lower case word with underscores; got {row_id!r}"
                )
        for row_id in self.ROWS:
            if row_id not in self.facts.facts:
                raise ValueError(f"the profile {self.name} has no row {row_id!r} to back its value")

    @property
    def ref(self) -> str:
        """The way a brief names the profile: `seedance-2.5@1`."""
        return f"{self.name}@{self.revision}"

    def _require_rate(
        self, rate: Rate, unit: Unit, field: str, shape: Callable[[Rate], object]
    ) -> None:
        """The rate is in `unit`, and `shape` reads it as the field needs: a band or one value."""
        if rate.unit is not unit:
            raise ValueError(
                f"{field} of {self.name} is {rate.id}, in {rate.unit.value}; "
                f"it must be in {unit.value}"
            )
        try:
            shape(rate)
        except ValueError as error:
            raise ValueError(f"{field} of {self.name}: {error}") from None
