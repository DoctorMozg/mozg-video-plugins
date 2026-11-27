"""Where a generated shot's window goes when the ledger marks which stretches of its take may be
cut into the film."""

from __future__ import annotations

from dataclasses import dataclass

# Windows are compared to the microsecond, as the manifest writes them.
_PLACES = 6


@dataclass(frozen=True)
class UsableSpan:
    """A stretch of a take that may be cut into the film, in seconds from its first frame."""

    from_s: float
    to_s: float
    # True where the user kept this stretch; the ledger's other sources only mark what may be cut.
    user: bool = False

    @property
    def length_s(self) -> float:
        return self.to_s - self.from_s


@dataclass(frozen=True)
class CleanWindow:
    """A clean stretch of a refused take: the attempt it belongs to and its span in seconds."""

    attempt: int
    span: UsableSpan


def longest_clean(windows: tuple[CleanWindow, ...]) -> CleanWindow | None:
    """The longest stretch, the newer attempt on a tie; None when there is none."""
    return max(windows, key=lambda each: (each.span.length_s, each.attempt), default=None)


def usable_window(
    window: tuple[float, float], spans: tuple[UsableSpan, ...]
) -> tuple[float, float]:
    """The window of the same length inside the usable stretch that overlaps the planned one most
    (the longer stretch on a tie), as near the planned start as that stretch allows. A stretch
    shorter than the window gives itself whole: the shot then runs short and the gap is told."""
    if not spans:
        return window
    start, end = window
    wanted = end - start
    chosen = max(spans, key=lambda span: (_overlap(span, window), span.length_s))
    if chosen.length_s < wanted:
        return _rounded(chosen.from_s, chosen.to_s)
    first = min(max(start, chosen.from_s), chosen.to_s - wanted)
    return _rounded(first, first + wanted)


def placed_window(
    window: tuple[float, float], spans: tuple[UsableSpan, ...]
) -> tuple[float, float]:
    """Where a shot's planned window goes among the stretches of its take. A stretch the user kept
    is the window, whole, whatever length the plan gave; without one the plan's length is kept
    and the window moves into the stretch that suits it (`usable_window`)."""
    kept = [span for span in spans if span.user]
    if not kept:
        return usable_window(window, spans)
    chosen = max(kept, key=lambda span: (_overlap(span, window), span.length_s))
    return _rounded(chosen.from_s, chosen.to_s)


def _overlap(span: UsableSpan, window: tuple[float, float]) -> float:
    return max(0.0, min(span.to_s, window[1]) - max(span.from_s, window[0]))


def _rounded(start: float, end: float) -> tuple[float, float]:
    return round(start, _PLACES), round(end, _PLACES)
