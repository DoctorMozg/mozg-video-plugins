"""The span of a take that an insert plays over: the one thing a journal row and the ledger export
share about a fault the insert hides."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from falkit.text import quoted
from falkit.validate import is_number

COVER_FIELD = "under_insert"
# Frame times are rounded, so a fault that starts a hair before the insert is still under it.
TOLERANCE_S = 0.05


@dataclass(frozen=True)
class Cover:
    """The span of a take, in seconds of its file, that an insert plays over."""

    insert: str
    from_s: float
    to_s: float

    def __post_init__(self) -> None:
        if not isinstance(self.insert, str) or not self.insert.strip():
            raise ValueError(f"insert must name the shot that covers, got {quoted(self.insert)}")
        if (
            not (is_number(self.from_s) and is_number(self.to_s))
            or not 0 <= self.from_s < self.to_s
        ):
            raise ValueError(
                f"the span must run from 0 s or later to a later second, got {self.from_s!r} "
                f"to {self.to_s!r}"
            )

    def as_field(self) -> dict[str, object]:
        return {"insert": self.insert, "from_s": self.from_s, "to_s": self.to_s}

    def holds(self, record_from_s: float, record_to_s: float | None) -> bool:
        """Whether a fault from one second to another lies under the insert."""
        last = record_from_s if record_to_s is None else record_to_s
        return record_from_s >= self.from_s - TOLERANCE_S and last <= self.to_s + TOLERANCE_S

    @classmethod
    def of_field(cls, value: object) -> Cover | None:
        """The cover a journal field holds; None where the field is not one."""
        if not isinstance(value, Mapping) or set(value) != {"insert", "from_s", "to_s"}:
            return None
        try:
            return cls(value["insert"], value["from_s"], value["to_s"])
        except ValueError:
            return None
