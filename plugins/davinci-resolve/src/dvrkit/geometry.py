"""A box in pixels, shared by the tools that read numbers off a rendered still."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    """A box in pixels with the origin at the top left; edges are kept as given, never reordered."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2

    def contains(self, other: Rect) -> bool:
        """Whether the other box lies inside this one; shared edges count as inside."""
        if not isinstance(other, Rect):
            raise ValueError(f"a Rect can only contain another Rect, got {type(other).__name__}")
        return (
            self.x0 <= other.x0
            and self.y0 <= other.y0
            and other.x1 <= self.x1
            and other.y1 <= self.y1
        )
