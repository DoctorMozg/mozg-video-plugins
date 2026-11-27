"""The `fills` of a shot: a generated shot that plays right after its parent to cover seconds the
parent's kept picture lacks, written on its request for the cut and the trim.
"""

from __future__ import annotations

import logging

from dramakit.export_context import PlanContext
from dramakit.export_first_frame import opens_on_a_picture, opens_on_a_take
from dramakit.export_model import JsonObject
from dramakit.export_text import seconds_of
from dramakit.package import Shot
from dramakit.package_terms import FillKind, Origin
from dramakit.shot_list import ListedShot, main_line

LOG = logging.getLogger(__name__)


def refuse_unmade_fills(ctx: PlanContext) -> None:
    """A fill is a take of the main line with a request of its own; any other shot that claims
    to fill a gap has nothing to cover it with.
    """
    for listed in ctx.index.shots:
        shot = listed.shot
        if shot.fills is not None and (not shot.makes_request or shot.is_insert):
            ctx.tally.problem(
                f"{listed.path}.fills",
                "a fill is a generated shot of the main line that makes its own request, and "
                f"{shot.id} is {_what(shot)}",
            )


def _what(shot: Shot) -> str:
    if shot.is_insert:
        return "an insert"
    return "a reuse of another take" if shot.is_reuse else f"a {shot.origin.value} shot"


def fills_of(ctx: PlanContext, listed: ListedShot, clips: dict[str, str]) -> JsonObject | None:
    """The `fills` of the request of a fill shot; None for any other shot, or where the shot has
    problems, which the tally holds.
    """
    shot = listed.shot
    if shot.fills is None:
        return None
    where = f"{listed.path}.fills"
    before = ctx.tally.problem_count
    parent = _parent(ctx, shot, where)
    if parent is not None:
        _check_place(ctx, shot, parent, where)
        _check_opening(ctx, shot, parent, where)
    if shot.fills.seconds <= 0 or shot.fills.seconds > shot.planned_s:
        ctx.tally.problem(
            f"{where}.seconds",
            f"the gap is {seconds_of(shot.fills.seconds)} s, and the shot plays "
            f"{seconds_of(shot.planned_s)} s: a gap is more than 0 s and at most the shot",
        )
    if ctx.tally.problem_count > before or parent is None:
        return None
    request = clips.get(parent.id)
    if request is None:
        LOG.warning("%s fills after %s, which makes no request", shot.id, parent.id)
        return None
    return {
        "after": request,
        "kind": shot.fills.kind.value,
        "seconds": seconds_of(shot.fills.seconds),
    }


def _parent(ctx: PlanContext, shot: Shot, where: str) -> Shot | None:
    """The shot a fill follows, which must be a take of the main line that is no fill itself."""
    assert shot.fills is not None
    name = shot.fills.after
    parent = ctx.package.shot(name)
    if parent is None:
        ctx.tally.problem(f"{where}.after", f"names {name}, which is no shot")
    elif parent.id == shot.id:
        ctx.tally.problem(f"{where}.after", "names the shot itself")
    elif parent.origin is not Origin.GENERATED or parent.is_insert or parent.fills is not None:
        ctx.tally.problem(
            f"{where}.after",
            f"names {name}, which is no generated shot of the main line; only a take that is "
            "no fill has a kept picture to run short",
        )
    else:
        return parent
    return None


def _check_place(ctx: PlanContext, shot: Shot, parent: Shot, where: str) -> None:
    """A fill plays right after its parent, or after another fill of the same parent."""
    assert shot.fills is not None
    line = [each.shot for each in main_line(ctx.package)]
    before = line[: line.index(shot)]
    for earlier in reversed(before):
        if earlier.id == parent.id:
            return
        if earlier.fills is None or earlier.fills.after != parent.id:
            break
    ctx.tally.problem(
        f"{where}.after",
        f"the shot plays right after {parent.id} or after another fill of it, and it does not",
    )


def _check_opening(ctx: PlanContext, shot: Shot, parent: Shot, where: str) -> None:
    assert shot.fills is not None
    if shot.fills.kind is FillKind.CONTINUE:
        if shot.continuity_from != parent.id or not opens_on_a_take(shot):
            ctx.tally.problem(
                f"{where}.kind",
                f"a continue fill opens on the last kept frame of {parent.id}: set continuity_from "
                f"to {parent.id} and first_frame_source to take_end",
            )
    elif not opens_on_a_picture(shot) or shot.continuity_from == parent.id:
        ctx.tally.problem(
            f"{where}.kind",
            f"a cutback fill opens on a picture of a shot before {parent.id}: set first_frame, "
            "or first_frame_source take_end with continuity_from naming that shot",
        )
