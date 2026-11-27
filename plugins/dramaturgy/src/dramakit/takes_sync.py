"""Sync sound held against the take: the second a `sync_sfx` shot sets for its event, against the
impact onsets the motion scan measured in the kept take. A difference is a proposal, not an edit."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dramakit.package import Package, Shot
from dramakit.package_takes import Take
from dramakit.package_terms import AudioContent
from dramakit.take_record import KeptTake, TakeRecord
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# How far the onset may lie from event_s before a move is proposed: about two frames at 24 fps,
# so a scan that sees the hit a frame late proposes nothing. UNTESTED against a viewer: the one
# kept pair read on 2026-11-19 agreed to 0.000 s, so the tolerance was never exercised.
TOLERANCE_S: Final = 0.1
# Seconds are written to the millisecond.
_DIGITS: Final = 3


class EventKind(StrEnum):
    ON_TIME = "on_time"
    MOVE = "move"
    NO_ONSET = "no_onset"
    NOT_MEASURED = "not_measured"
    NO_TAKE = "no_take"


@dataclass(frozen=True)
class EventSync:
    """One event held against its take; a move proposes `onset_s` as the new event_s."""

    shot_id: str
    owner_id: str
    event_s: float
    kind: EventKind
    reason: str
    onset_s: float | None = None


def sync_events(package: Package, record: TakeRecord) -> tuple[EventSync, ...]:
    """Each `sync_sfx` shot that sets an event_s, in play order, against its kept take."""
    found: list[EventSync] = []
    for shot in package.in_play_order():
        if shot.audio_content is not AudioContent.SYNC_SFX or shot.event_s is None:
            continue
        # A window that cannot be told is SHT-052's to name.
        if package.takes.fault_of(shot) is None:
            window = package.takes.of(shot)
            found.append(_held(shot, shot.event_s, window, record.kept(window.owner.id)))
    moves = sum(each.kind is EventKind.MOVE for each in found)
    LOG.debug("%s: %d of %d events off their onset", package.package_id, moves, len(found))
    return tuple(found)


def _held(shot: Shot, event_s: float, window: Take, kept: KeptTake | None) -> EventSync:
    owner = window.owner.id
    if kept is None:
        return EventSync(
            shot.id, owner, event_s, EventKind.NO_TAKE, f"the export keeps no take of {owner}"
        )
    if kept.impacts is None:
        reason = f"not measured: the scan did not look for impact onsets in {kept.path}"
        return EventSync(shot.id, owner, event_s, EventKind.NOT_MEASURED, reason)
    shown = [
        each for each in kept.impacts if window.in_s - EPSILON <= each <= window.out_s + EPSILON
    ]
    onset = min(shown, key=lambda each: abs(each - event_s), default=None)
    if onset is None:
        reason = (
            f"the scan found no impact onset in {window.in_s:g} to {window.out_s:g} s of "
            f"{kept.path}, the part of it the shot shows"
        )
        return EventSync(shot.id, owner, event_s, EventKind.NO_ONSET, reason)
    off = round(onset - event_s, _DIGITS)
    if abs(off) <= TOLERANCE_S + EPSILON:
        reason = f"the impact onset at {onset:g} s lies within {TOLERANCE_S:g} s of it"
        return EventSync(shot.id, owner, event_s, EventKind.ON_TIME, reason, onset)
    late = "late" if off > 0 else "early"
    reason = f"the impact onset at {onset:g} s of {kept.path} is {abs(off):g} s {late}"
    LOG.debug("%s: event_s %.3f, onset %.3f", shot.id, event_s, onset)
    return EventSync(shot.id, owner, event_s, EventKind.MOVE, reason, onset)
