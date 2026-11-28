"""What `judge redraw` tells the agent: the new request, what it moves, the price, what is next."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.estimate import Estimate
from falkit.estimate_core import usd
from falkit.estimate_render import JsonObject
from falkit.failure_registry import Restaging, shipped_registry
from falkit.judge_answer import QuestionAnswer
from falkit.judge_place_view import PlateOpening
from falkit.judge_redraw import RedrawEdit
from falkit.report_json import to_json
from falkit.text import one_line, shell_word

RESTAGINGS_HEADING = (
    "  restagings to offer the person instead, each priced as one call "
    "(advice from the failure registry, UNTESTED; the plan is not changed):"
)


@dataclass(frozen=True)
class PricedRestaging:
    """A cheaper staging the registry names for a fault's tag, priced on the redraw's request."""

    tag: str
    restaging: Restaging
    estimate: Estimate | None
    price_problem: str | None = None


@dataclass(frozen=True)
class Redrawn:
    """The edit with what the command learned around it: the price, the file and its layout."""

    edit: RedrawEdit
    endpoint: str
    estimate: Estimate | None
    price_problem: str | None
    plan: Path
    layout: str
    layout_before: str
    restagings: tuple[PricedRestaging, ...] = ()


def offered_restagings(
    faults: Sequence[QuestionAnswer], *, take: bool, opening: PlateOpening | None = None
) -> tuple[tuple[str, Restaging], ...]:
    """The registry's restagings for the faults, by tag, each once in the order of the faults; one
    that sets a length is offered for a take only, and one that needs a take opening on the plate
    of its place only for the `opening` of a take, once however many tags ask."""
    records = shipped_registry().records
    found: dict[tuple[str, str], tuple[str, Restaging]] = {}
    for fault in faults:
        tag = fault.question.tag
        record = records.get(tag)
        for staging in () if record is None else record.restagings:
            if not staging.fits(fault.question.key) or not (take or staging.seconds is None):
                continue
            offer = (
                staging if staging.needs is None else _opened(staging, opening if take else None)
            )
            if offer is not None:
                owner = tag if staging.needs is None else ""
                found.setdefault((owner, staging.id), (tag, offer))
    return tuple(found.values())


def _opened(staging: Restaging, opening: PlateOpening | None) -> Restaging | None:
    """The restaging that needs a take opening on the plate, told the views and the shot."""
    if opening is None or (staging.needs == "place_view") != bool(opening.views):
        return None
    return staging.told(opening.views, opening.shot)


def restaged_input(fields: Mapping[str, object], staging: Restaging) -> dict[str, object]:
    """The input a restaging is priced on: the redraw's, at the restaging's length if it names one,
    written as the request writes its duration (digits for Seedance, a number for H3)."""
    found = dict(fields)
    if staging.seconds is not None:
        asked = found.get("duration")
        found["duration"] = str(staging.seconds) if isinstance(asked, str) else staging.seconds
    return found


def _cost_text(estimate: Estimate | None, problem: str | None) -> str:
    if estimate is None:
        return f"not known ({one_line(problem or 'no estimate')})"
    return f"expected {usd(estimate.expected_usd)}, worst case {usd(estimate.worst_case_usd)}"


def _price_line(redrawn: Redrawn) -> str:
    estimate = redrawn.estimate
    if estimate is None:
        return f"  price: {_cost_text(None, redrawn.price_problem)}"
    return (
        f"  price: {_cost_text(estimate, None)} (one call; the plan's worst case already counts it)"
    )


def _restaging_lines(found: Sequence[PricedRestaging]) -> list[str]:
    if not found:
        return []
    lines = [RESTAGINGS_HEADING]
    for each in found:
        staging = each.restaging
        length = "" if staging.seconds is None else f" ({staging.seconds} s)"
        lines.append(
            f"    {staging.id} ({each.tag}): {one_line(staging.text)}{length}; "
            f"{_cost_text(each.estimate, each.price_problem)}"
        )
    return lines


def _restaging_document(each: PricedRestaging) -> JsonObject:
    estimate = each.estimate
    return {
        "tag": each.tag,
        "id": each.restaging.id,
        "text": each.restaging.text,
        "seconds": each.restaging.seconds,
        "price": None
        if estimate is None
        else {"expected_usd": estimate.expected_usd, "worst_case_usd": estimate.worst_case_usd},
        "price_problem": each.price_problem,
    }


def _layout_line(layout: str, before: str) -> str:
    if before == layout:
        return f"({layout})"
    return f"(it was in another layout; now the {layout})"


def redraw_text(redrawn: Redrawn) -> str:
    """The new request, the fix of a first frame if any, who takes it, price, and the next step."""
    edit = redrawn.edit
    lines = [
        f"redraw added: {edit.request_id} ({redrawn.endpoint}), redraw {edit.number} of "
        f"{edit.root}, right after the request judged",
        f"  prompt: {one_line(edit.prompt)}",
    ]
    if edit.first_frame_fix is not None:
        fix = edit.first_frame_fix
        lines.append(
            f"  first frame fixed first: {fix.request_id} repairs {fix.request['fixes']}, "
            f"and {edit.request_id} starts from it"
        )
        lines.append(f"    fix prompt: {one_line(fix.prompt)}")
        if fix.repointed:
            lines.append(f"    now take that fix instead: {', '.join(fix.repointed)}")
    if edit.first_frame_redraw is not None:
        frame = edit.first_frame_redraw
        lines.append(
            f"  first frame drawn again first: {frame.request_id} redraws {frame.root}, "
            f"and {edit.request_id} starts from it"
        )
        lines.append(f"    redraw prompt: {one_line(frame.prompt)}")
        if frame.repointed:
            lines.append(f"    now take that redraw instead: {', '.join(frame.repointed)}")
    if edit.repointed:
        lines.append(f"  now take it instead: {', '.join(edit.repointed)}")
    if edit.kept:
        lines.append(
            f"  kept on the old output (already called): {', '.join(edit.kept)}; "
            "a retake of each is the person's decision"
        )
    lines += [f"  note: {note}" for note in edit.notes]
    lines.append(_price_line(redrawn))
    lines += _restaging_lines(redrawn.restagings)
    lines += [
        f"plan file replaced: {redrawn.plan} {_layout_line(redrawn.layout, redrawn.layout_before)}",
        f"next: falkit plan check {shell_word(str(redrawn.plan))}, then send "
        f"{edit.request_id} through the guard like any other request",
    ]
    first = edit.first_frame_fix or edit.first_frame_redraw
    if first is not None:
        lines.append(f"      and send {first.request_id} first: {edit.request_id} waits for it")
    return "\n".join(lines) + "\n"


def _fix_document(redrawn: Redrawn) -> dict[str, object] | None:
    fix = redrawn.edit.first_frame_fix
    if fix is None:
        return None
    return {
        "request": fix.request_id,
        "fixes": fix.request["fixes"],
        "prompt": fix.prompt,
        "repointed": list(fix.repointed),
        "kept_with_calls": list(fix.kept),
    }


def _redraw_document(redrawn: Redrawn) -> dict[str, object] | None:
    frame = redrawn.edit.first_frame_redraw
    if frame is None:
        return None
    return {
        "request": frame.request_id,
        "root": frame.root,
        "number": frame.number,
        "prompt": frame.prompt,
        "repointed": list(frame.repointed),
        "kept_with_calls": list(frame.kept),
    }


def redraw_document(redrawn: Redrawn) -> dict[str, object]:
    edit = redrawn.edit
    estimate = redrawn.estimate
    return {
        "decision": "redraw",
        "request": edit.request_id,
        "root": edit.root,
        "number": edit.number,
        "endpoint": redrawn.endpoint,
        "prompt": edit.prompt,
        "repointed": list(edit.repointed),
        "kept_with_calls": list(edit.kept),
        "first_frame_fix": _fix_document(redrawn),
        "first_frame_redraw": _redraw_document(redrawn),
        "notes": list(edit.notes),
        "price": None
        if estimate is None
        else {"expected_usd": estimate.expected_usd, "worst_case_usd": estimate.worst_case_usd},
        "restagings": [_restaging_document(each) for each in redrawn.restagings],
        "plan": str(redrawn.plan),
    }


def redraw_output(redrawn: Redrawn, *, as_json: bool) -> str:
    return to_json(redraw_document(redrawn)) if as_json else redraw_text(redrawn)
