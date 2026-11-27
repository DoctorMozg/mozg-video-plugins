"""The money kept back for the judge's fixes and redraws, and the candidate takes of key shots."""

from __future__ import annotations

from dataclasses import dataclass

from falkit.estimate_core import PRECISION


@dataclass(frozen=True)
class ReserveLine:
    """One still and the edits it may still get, each at the worst-case price of its size."""

    request: str
    edits_left: int
    edit_usd: float

    @property
    def usd(self) -> float:
        return round(self.edits_left * self.edit_usd, PRECISION)


@dataclass(frozen=True)
class JudgeReserve:
    lines: tuple[ReserveLine, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def edits(self) -> int:
        return sum(line.edits_left for line in self.lines)

    @property
    def usd(self) -> float:
        return round(sum(line.usd for line in self.lines), PRECISION)


@dataclass(frozen=True)
class RedrawLine:
    """One request and the redraws it may still get, each at the worst-case price of its own."""

    request: str
    redraws_left: int
    redraw_usd: float

    @property
    def usd(self) -> float:
        return round(self.redraws_left * self.redraw_usd, PRECISION)


@dataclass(frozen=True)
class RedrawReserve:
    lines: tuple[RedrawLine, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def redraws(self) -> int:
        return sum(line.redraws_left for line in self.lines)

    @property
    def usd(self) -> float:
        return round(sum(line.usd for line in self.lines), PRECISION)


@dataclass(frozen=True)
class RelipLine:
    """One speaking take and the one relip it may get, at the worst case of one started minute."""

    request: str
    relip_usd: float


@dataclass(frozen=True)
class RelipReserve:
    lines: tuple[RelipLine, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def relips(self) -> int:
        return len(self.lines)

    @property
    def usd(self) -> float:
        return round(sum(line.relip_usd for line in self.lines), PRECISION)


@dataclass(frozen=True)
class CandidateLine:
    """One key request and the takes past its first, made as candidates, each at its own price."""

    request: str
    more: int
    expected_usd: float
    worst_case_usd: float

    @property
    def expected(self) -> float:
        return round(self.more * self.expected_usd, PRECISION)

    @property
    def usd(self) -> float:
        return round(self.more * self.worst_case_usd, PRECISION)


@dataclass(frozen=True)
class CandidateTakes:
    """The candidate takes of a plan's key requests: planned takes, so in the expected too."""

    n: int
    # True while no row of the user sets the count for this plan file.
    by_default: bool
    keys: int
    lines: tuple[CandidateLine, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def takes(self) -> int:
        return sum(line.more for line in self.lines)

    @property
    def expected_usd(self) -> float:
        return round(sum(line.expected for line in self.lines), PRECISION)

    @property
    def usd(self) -> float:
        return round(sum(line.usd for line in self.lines), PRECISION)
