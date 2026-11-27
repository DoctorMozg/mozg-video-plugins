"""The ledger as text: a line for each shot, and what the shot holds under it."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.ledger_flips import Flip
from dramakit.ledger_table import Ledger, LedgerRow
from dramakit.package import StagedSubject, TrackedState
from dramakit.package_terms import Transition
from dramakit.text import clipped, counted, is_blank

# How much of a state one line shows; the JSON keeps the whole text.
TEXT_LIMIT = 100
_INDENT = "      "
_LABEL_WIDTH = len("tracked")
_UNSTAGED = "unstaged"


@dataclass(frozen=True)
class _Widths:
    order: int
    shot: int
    scene: int


def ledger_text(ledger: Ledger) -> str:
    """The headline, then each shot in play order; anything but a continuous shot is a cut."""
    widths = _Widths(
        order=max((len(str(row.played.shot.order)) for row in ledger.rows), default=1),
        shot=max((len(row.played.shot.id) for row in ledger.rows), default=1),
        scene=max((len(row.played.shot.scene_id) for row in ledger.rows), default=1),
    )
    lines = [_headline(ledger)]
    for row in ledger.rows:
        lines.extend(_block(row, widths))
    if ledger.rows and ledger.staged == 0:
        lines.append("no shot carries staging, so no cut can be judged for a flip")
    return "\n".join(lines)


def _headline(ledger: Ledger) -> str:
    flips = ledger.flips
    unexplained = sum(1 for flip in flips if flip.reason is None)
    return (
        f"{ledger.package_id}: {counted(len(ledger.rows), 'shot')} in play order, "
        f"{ledger.staged} staged, {counted(len(flips), 'flip')} ({unexplained} without a reason)"
    )


def _block(row: LedgerRow, widths: _Widths) -> list[str]:
    shot = row.played.shot
    side = f"side {shot.staging.camera_side}" if shot.staging else _UNSTAGED
    header = (
        f"{shot.order:>{widths.order}}  {shot.id:<{widths.shot}}  "
        f"{shot.scene_id:<{widths.scene}}  {side:<{len(_UNSTAGED)}}  {_join(row)}{_mark(row)}"
    )
    lines = [header]
    if shot.staging is not None:
        lines.append(_detail("stands", _stands(shot.staging.subjects)))
    if shot.tracked:
        lines.append(_detail("tracked", "; ".join(_tracked(each) for each in shot.tracked)))
    lines.extend(_state("start", shot.start_state))
    lines.extend(_state("end", shot.end_state))
    for flip in row.flips:
        lines.extend(_flip(flip))
    return lines


def _join(row: LedgerRow) -> str:
    if row.played.shot.transition is not Transition.CONTINUOUS:
        return "cut"
    return f"continues {row.continues}" if row.continues else "continuous, continues nothing"


def _mark(row: LedgerRow) -> str:
    """What a reader running an eye down the headers sees of the flips of the shot."""
    if not row.flips:
        return ""
    kinds = ", ".join(dict.fromkeys(flip.kind.value for flip in row.flips))
    unexplained = any(flip.reason is None for flip in row.flips)
    return f"  ! {kinds} flip" + (" without a reason" if unexplained else "")


def _detail(label: str, text: str) -> str:
    return f"{_INDENT}{label:<{_LABEL_WIDTH}}  {text}"


def _state(label: str, text: str | None) -> list[str]:
    """The line of a state, or none when the shot gives no state or a blank one."""
    return [] if text is None or is_blank(text) else [_detail(label, clipped(text, TEXT_LIMIT))]


def _stands(subjects: tuple[StagedSubject, ...]) -> str:
    if not subjects:
        return "nobody"
    return "; ".join(f"{each.id} {each.screen} facing {each.facing}" for each in subjects)


def _tracked(tracked: TrackedState) -> str:
    return f"{tracked.id}.{tracked.state} = {tracked.level}"


def _flip(flip: Flip) -> list[str]:
    verdict = "no reason" if flip.reason is None else "explained"
    lines = [_detail("flip", f"{flip.kind} flip, {verdict}: {flip.what}")]
    if flip.reason is not None:
        lines.append(_detail("reason", clipped(flip.reason, TEXT_LIMIT)))
    return lines
