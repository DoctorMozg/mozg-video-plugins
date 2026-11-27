"""A closed range of numbers, the shape of every limit that a data file gives as low and high."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.validate import require_number


@dataclass(frozen=True)
class Band:
    """The numbers from `low` to `high`, both ends included."""

    low: float
    high: float

    def __post_init__(self) -> None:
        low = require_number(self.low, "the low end of a band")
        high = require_number(self.high, "the high end of a band")
        if low > high:
            raise ValueError(f"a band cannot have its low end {low:g} above its high end {high:g}")
        object.__setattr__(self, "low", low)
        object.__setattr__(self, "high", high)

    def contains(self, value: float) -> bool:
        return self.low <= require_number(value, "the value to place in a band") <= self.high

    def scaled(self, factor: float) -> Band:
        """Both ends times a positive factor, for a limit that grows with the runtime."""
        if require_number(factor, "the factor of a band") <= 0:
            raise ValueError(f"the factor of a band must be positive, got {factor!r}")
        return Band(self.low * factor, self.high * factor)

    def as_dict(self) -> dict[str, float]:
        return {"low": self.low, "high": self.high}

    def __str__(self) -> str:
        return f"{self.low:g} to {self.high:g}"
