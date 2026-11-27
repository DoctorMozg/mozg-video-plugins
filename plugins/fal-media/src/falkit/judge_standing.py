"""Where a judged request stands in the plan: its chain, who took its output, its first frame."""

from __future__ import annotations

from dataclasses import dataclass, replace

from falkit.judge_chain import (
    build_on,
    chain_members,
    chain_root,
    fixes_in_chain,
    has_fix,
    later_in_chain,
    redraws_in_chain,
    with_calls,
)
from falkit.judge_labels import first_frame_request
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus

# The budget chosen on 2026-11-01: two edits per still, then it is flagged, never a third.
MAX_FIXES = 2
# The budget chosen on 2026-11-01: two redraws per request, counted in the worst-case estimate.
MAX_REDRAWS = 2
# A first frame is a still of the plan, or a frame cut from one of its takes by `@frame:`.
_FRAME_SOURCES = ("image", "video")


@dataclass(frozen=True)
class FirstFrame:
    """The picture a take starts from, and why that picture cannot be fixed (None when it can)."""

    request: str | None
    blocker: str | None
    # Why it cannot be drawn again, for a fault of framing that an edit keeps; None when it can.
    redraw_blocker: str | None = None
    # Cut from the take `request` names: no edit reaches it, only a redraw of that take.
    cut: bool = False

    def __post_init__(self) -> None:
        if self.cut and (self.request is None or self.blocker != self.redraw_blocker):
            raise ValueError(
                f"a cut frame names its take and has that take's redraw blocker only, got {self}"
            )


@dataclass(frozen=True)
class Standing:
    """What the plan and the ledger say about the judged request, apart from the answer."""

    kind: str
    fixes_in_chain: int
    has_fix: bool
    built_on_with_calls: tuple[str, ...]
    redraws_in_chain: int = 0
    is_redraw: bool = False
    # The requests of the chain that stand after it: its output has been replaced already.
    later: tuple[str, ...] = ()
    # Only a take has one.
    first_frame: FirstFrame | None = None
    # What the run allows a chain: the budget, or less when the run sets a lower one.
    redraw_limit: int = MAX_REDRAWS
    # The tags the earlier judgements of the chain recorded; a redraw that fails with nothing new
    # in them changed no input, only words.
    earlier_tags: frozenset[str] = frozenset()
    # The first request of the chain; a restage names it in `redraws` to stand for the chain.
    root: str | None = None


def restage_advice(root: str | None) -> str:
    """Why a failed redraw is better followed by a restage than by another redraw, and the field
    that makes the restage the chain's current take."""
    named = root or "the id of the chain's first request"
    return (
        "a restage is likelier to pass than another redraw: a new request under a new id with a "
        "changed design (fewer references or props, simpler motion, another framing), set "
        f'"redraws": "{named}" so it stands for the chain (heuristic from one log analysis, '
        "2026-11-12: takes passed the judge 19%, redraws 22%, 14%, 8% in turn)"
    )


def fix_blocker(standing: Standing) -> str | None:
    """Why this picture gets no edit, in a line; None when an edit may be made."""
    if standing.is_redraw:
        return "it is itself a redraw, and a redrawn picture gets no edits"
    if standing.fixes_in_chain >= MAX_FIXES:
        return f"its chain already holds {standing.fixes_in_chain} fixes, the most allowed"
    if standing.has_fix:
        return "a fix of this picture is already in the plan; judge that one"
    if standing.later:
        return f"{', '.join(standing.later)} already stands after it; judge that one"
    if standing.built_on_with_calls:
        used = ", ".join(standing.built_on_with_calls)
        return f"{used} already took this picture and has a call, so it is kept"
    return None


def redraw_blocker(standing: Standing) -> str | None:
    """Why this request gets no redraw, in a line; None when a redraw may be made."""
    if standing.later:
        return f"{', '.join(standing.later)} already stands after it; judge that one"
    if standing.redraws_in_chain >= standing.redraw_limit:
        held = f"{standing.redraws_in_chain} redraw{'s' * (standing.redraws_in_chain != 1)}"
        reached = (
            "the most allowed"
            if standing.redraw_limit == MAX_REDRAWS
            else (f"the limit this run sets is {standing.redraw_limit}")
        )
        return f"its chain already holds {held}, {reached}"
    if standing.built_on_with_calls:
        used = ", ".join(standing.built_on_with_calls)
        return f"{used} already took this output and has a call, so it is kept"
    return None


def _first_frame(status: PlanStatus, take: Step, limit: int) -> FirstFrame:
    target = first_frame_request(take)
    frame = None if target is None else status.plan.step(target)
    if frame is None or frame.kind not in _FRAME_SOURCES:
        gone = "its first frame is not a picture that this plan makes"
        return FirstFrame(None, gone, gone)
    # The take and its redraws are what the mended frame is for: they do not hold it back.
    chain = frozenset(each.id for each in chain_members(status.plan, take))
    standing = _own_standing(status, frame, chain, limit)
    if frame.kind == "video":
        # Whatever the fault, the frame changes only when the take it is cut from is drawn again.
        blocker = redraw_blocker(standing)
        return FirstFrame(frame.id, blocker, blocker, cut=True)
    return FirstFrame(frame.id, fix_blocker(standing), redraw_blocker(standing))


def _own_standing(status: PlanStatus, step: Step, ignoring: frozenset[str], limit: int) -> Standing:
    """The standing of a request apart from its first frame, so a frame source is not followed."""
    plan = status.plan
    takers = tuple(each for each in build_on(plan, step.id) if each.id not in ignoring)
    return Standing(
        kind=step.kind,
        fixes_in_chain=fixes_in_chain(plan, step),
        has_fix=has_fix(plan, step),
        built_on_with_calls=with_calls(status, takers),
        redraws_in_chain=redraws_in_chain(plan, step),
        root=chain_root(plan, step).id,
        is_redraw=step.redraws is not None,
        later=later_in_chain(plan, step),
        redraw_limit=limit,
    )


def standing_of(
    status: PlanStatus,
    step: Step,
    ignoring: frozenset[str] = frozenset(),
    redraw_limit: int = MAX_REDRAWS,
) -> Standing:
    """The standing of a request; the requests in `ignoring` do not count as taking its output."""
    own = _own_standing(status, step, ignoring, redraw_limit)
    if step.kind != "video":
        return own
    return replace(own, first_frame=_first_frame(status, step, redraw_limit))
