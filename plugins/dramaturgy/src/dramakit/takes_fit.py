"""Windows fitted to the stretches of their kept takes that may be cut, inserts locked to the
impact onsets of their anchors, and sync events held against theirs. Nothing changes here: each
fit is a proposal for a package edit."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dramakit.package import Package, Shot
from dramakit.package_takes import Take
from dramakit.package_terms import AudioContent
from dramakit.take_record import KeptTake, Span, TakeRecord
from dramakit.takes_sync import EventKind, EventSync, sync_events
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# Seconds are written to the millisecond, so a smaller move of an insert is no move.
_WRITTEN_S: Final = 0.001
# Sums of seconds pick up float noise in the last digits, which a proposal should not carry.
_DIGITS: Final = 6

Stretch = tuple[float, float]


class FitKind(StrEnum):
    FITS = "fits"
    MOVE = "move"
    NO_ROOM = "no_room"
    FIXED = "fixed"
    UNSET = "unset"
    NO_TAKE = "no_take"


@dataclass(frozen=True)
class WindowFit:
    """What the fit makes of one window; `moved_to` is the proposed in and out of a move."""

    shot_id: str
    owner_id: str
    kind: FitKind
    in_s: float
    out_s: float
    reason: str
    moved_to: Stretch | None = None


@dataclass(frozen=True)
class OnsetLock:
    """An insert whose start is proposed at an impact onset in the take of its anchor."""

    insert_id: str
    anchor_id: str
    at_s: float
    onset_s: float
    locked_at_s: float


@dataclass(frozen=True)
class TakesFit:
    windows: tuple[WindowFit, ...]
    locks: tuple[OnsetLock, ...]
    events: tuple[EventSync, ...]


def fit_takes(package: Package, record: TakeRecord) -> TakesFit:
    """Each window of each kept take placed inside its usable stretches, the onset locks and the
    sync events."""
    if not isinstance(package, Package):
        raise ValueError(f"package must be a Package, got {package!r}")
    if not isinstance(record, TakeRecord):
        raise ValueError(f"record must be a TakeRecord, got {record!r}")
    inserts = [shot for shot in package.in_play_order() if shot.insert_over is not None]
    hanging: dict[str, list[str]] = {}
    for insert in inserts:
        hanging.setdefault(str(insert.insert_over), []).append(insert.id)
    windows: list[WindowFit] = []
    for owner in package.in_play_order():
        if owner.makes_request and package.takes.fault_of(owner) is None:
            fitter = _OwnerFit(record.kept(owner.id), hanging)
            windows += fitter.fit(package.takes.windows_of(owner))
    locks = [lock for insert in inserts if (lock := _lock(package, record, insert)) is not None]
    events = sync_events(package, record)
    moves = sum(each.kind is FitKind.MOVE for each in windows)
    shifts = sum(each.kind is EventKind.MOVE for each in events)
    LOG.info(
        "%s: %d window(s) to move, %d insert(s) to lock, %d event(s) to move",
        package.package_id,
        moves,
        len(locks),
        shifts,
    )
    return TakesFit(tuple(windows), tuple(locks), events)


def _synced(take: Take) -> str | None:
    """What a window plays against, which fixes where it lies in its take; None when nothing."""
    shots = (take.shot, take.owner)
    if any(shot.song_sync for shot in shots):
        return "the song"
    if any(shot.base_sync for shot in shots):
        return "the sound under it"
    if any(shot.audio_content is AudioContent.SPEECH_LIPSYNC for shot in shots):
        return "its lip-synced line"
    return None


class _OwnerFit:
    """The windows of one take: those that stay keep their stretch, the others move around them."""

    def __init__(self, kept: KeptTake | None, hanging: dict[str, list[str]]) -> None:
        self._kept = kept
        self._hanging = hanging
        self._taken: list[Stretch] = []

    def fit(self, takes: tuple[Take, ...]) -> list[WindowFit]:
        found: dict[str, WindowFit] = {}
        for take in takes:
            stays = self._standing(take)
            if stays is not None:
                found[take.shot.id] = stays
                self._taken.append((take.in_s, take.out_s))
        # Movers go in play order, after every window that stays, so none lands on another.
        for take in takes:
            if take.shot.id not in found:
                found[take.shot.id] = self._move(take)
        return [found[take.shot.id] for take in takes]

    def _usable(self, take: Take) -> list[Span]:
        """The usable stretches cut to the length asked of the take, which bounds every window."""
        spans = () if self._kept is None or self._kept.usable is None else self._kept.usable
        cut = [
            Span(max(each.from_s, 0.0), min(each.to_s, take.length_s), each.source)
            for each in spans
        ]
        return [each for each in cut if each.to_s > each.from_s + EPSILON]

    def _inside(self, take: Take) -> bool:
        return any(
            span.from_s - EPSILON <= take.in_s and take.out_s <= span.to_s + EPSILON
            for span in self._usable(take)
        )

    def _standing(self, take: Take) -> WindowFit | None:
        """The fit of a window that stays where it is, or None for one to move."""
        kept = self._kept
        against = _synced(take)
        hanging = self._hanging.get(take.shot.id)
        if against is not None or hanging:
            why = (
                f"it plays against {against}"
                if against
                else f"{', '.join(hanging or ())} hangs on it"
            )
            usable = kept is not None and kept.usable is not None
            if usable and not self._inside(take):
                why += ", though part of it lies outside the usable stretches"
            return _fit(take, FitKind.FIXED, f"{why}, so it is never moved")
        if kept is None:
            return _fit(take, FitKind.NO_TAKE, f"the export keeps no take of {take.owner.id}")
        if kept.usable is None:
            return _fit(take, FitKind.UNSET, f"nobody set the usable stretches of {kept.path}")
        if self._inside(take):
            return _fit(take, FitKind.FITS, "it lies inside a usable stretch")
        return None

    def _move(self, take: Take) -> WindowFit:
        """The nearest place for the window inside a free usable stretch, or no room."""
        length = take.shot.planned_s
        best: tuple[float, float] | None = None
        for low, high in self._free(take):
            if high - low < length - EPSILON:
                continue
            start = min(max(take.in_s, low), high - length)
            if best is None or abs(start - take.in_s) < best[0] - EPSILON:
                best = (abs(start - take.in_s), start)
        if best is None:
            return _fit(
                take,
                FitKind.NO_ROOM,
                f"no usable stretch of the {take.length_s:g} s asked of {take.owner.id} that no "
                f"other window shows holds its {length:g} s; a longer take would be a new request",
            )
        moved = (round(best[1], _DIGITS), round(best[1] + length, _DIGITS))
        self._taken.append(moved)
        LOG.debug("%s: window %.3f-%.3f to %.3f-%.3f", take.shot.id, take.in_s, take.out_s, *moved)
        reason = f"moved inside a usable stretch, {moved[0]:g} to {moved[1]:g} s"
        return WindowFit(*_fields(take, FitKind.MOVE, reason), moved)

    def _free(self, take: Take) -> list[Stretch]:
        """The usable stretches less what the windows already placed show, earliest first."""
        free: list[Stretch] = []
        for span in self._usable(take):
            pieces = [(span.from_s, span.to_s)]
            for start, end in self._taken:
                pieces = [cut for piece in pieces for cut in _without(piece, start, end)]
            free += pieces
        return sorted(free)


def _without(piece: Stretch, start: float, end: float) -> list[Stretch]:
    low, high = piece
    parts = [(low, min(high, start)), (max(low, end), high)]
    return [(left, right) for left, right in parts if right > left + EPSILON]


def _fields(take: Take, kind: FitKind, reason: str) -> tuple[str, str, FitKind, float, float, str]:
    return take.shot.id, take.owner.id, kind, take.in_s, take.out_s, reason


def _fit(take: Take, kind: FitKind, reason: str) -> WindowFit:
    return WindowFit(*_fields(take, kind, reason))


def _lock(package: Package, record: TakeRecord, insert: Shot) -> OnsetLock | None:
    """The insert's start at the onset nearest to it inside its anchor's window, when one is."""
    anchor = package.shot(str(insert.insert_over))
    if anchor is None or insert.at_s is None or package.takes.fault_of(anchor) is not None:
        return None
    window = package.takes.of(anchor)
    kept = record.kept(window.owner.id)
    onsets = () if kept is None or kept.impacts is None else kept.impacts
    inside = [each for each in onsets if window.in_s - EPSILON <= each < window.out_s]
    now = window.in_s + insert.at_s
    onset = min(inside, key=lambda each: abs(each - now), default=None)
    if onset is None or abs(onset - now) < _WRITTEN_S:
        return None
    locked = round(onset - window.in_s, _DIGITS)
    LOG.debug("%s: at_s %.3f locked to the onset at %.3f s", insert.id, insert.at_s, onset)
    return OnsetLock(insert.id, anchor.id, insert.at_s, onset, locked)
