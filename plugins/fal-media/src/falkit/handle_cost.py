"""What the handles of a take add to the price of its request: the seconds asked beyond the
part of the take the shot plans to use."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from falkit.estimate import Estimate
from falkit.estimate_core import PRECISION, usd
from falkit.estimate_render import Outcome, Priced
from falkit.plan_model import Plan, Step
from falkit.validate import is_number


@dataclass(frozen=True)
class Handles:
    """The seconds before and after the planned window, and their share of the price."""

    step_id: str
    head_s: float
    tail_s: float
    expected_usd: float
    worst_case_usd: float

    @property
    def seconds(self) -> float:
        return self.head_s + self.tail_s


def requested_s(step: Step) -> float | None:
    """The length of the file the request asks for: what the plan expects, else its duration."""
    if step.expect.duration_s is not None:
        return step.expect.duration_s
    asked = step.input.get("duration")
    if isinstance(asked, str):
        try:
            asked = float(asked)
        except ValueError:
            return None
    return float(asked) if is_number(asked) and asked > 0 else None


def handles_of(step: Step, estimate: Estimate) -> Handles | None:
    """The handles the request asks for, priced as their share of the seconds it asks, which
    holds for an endpoint billed by the second (UNTESTED for any other); None for a request
    with no window or no length, or whose window is the whole file."""
    window = step.expect.window
    total = requested_s(step)
    if window is None or total is None:
        return None
    head, tail = window.in_s, max(0.0, total - window.out_s)
    if head + tail <= 0:
        return None
    share = (head + tail) / total
    return Handles(
        step.id,
        head,
        tail,
        round(estimate.expected_usd * share, PRECISION),
        round(estimate.worst_case_usd * share, PRECISION),
    )


def plan_handles(plan: Plan, outcomes: Sequence[Outcome]) -> list[Handles]:
    """The handles of each priced request of the plan; outcomes follow the order of its steps."""
    found: list[Handles] = []
    for step, outcome in zip(plan.steps, outcomes, strict=True):
        handles = handles_of(step, outcome.estimate) if isinstance(outcome, Priced) else None
        if handles is not None:
            found.append(handles)
    return found


def _seconds(value: float) -> str:
    return f"{value:g} s"


def handles_text(handles: Sequence[Handles]) -> str:
    """One line for each request with handles and their total; empty where there are none."""
    if not handles:
        return ""
    lines = [
        f"handles on {each.step_id}: {_seconds(each.head_s)} before and {_seconds(each.tail_s)} "
        f"after the planned part add {usd(each.expected_usd)} expected, "
        f"{usd(each.worst_case_usd)} worst case"
        for each in handles
    ]
    expected = round(sum(each.expected_usd for each in handles), PRECISION)
    worst = round(sum(each.worst_case_usd for each in handles), PRECISION)
    lines.append(
        f"handles in all: {len(handles)} request(s), {_seconds(sum(h.seconds for h in handles))}, "
        f"{usd(expected)} expected, {usd(worst)} worst case, already in the prices above"
    )
    return "\n".join(lines) + "\n"


def handles_document(handles: Sequence[Handles]) -> dict[str, object]:
    return {
        "requests": [
            {
                "request": each.step_id,
                "head_s": each.head_s,
                "tail_s": each.tail_s,
                "expected_usd": each.expected_usd,
                "worst_case_usd": each.worst_case_usd,
            }
            for each in handles
        ],
        "seconds": sum(each.seconds for each in handles),
        "expected_usd": round(sum(each.expected_usd for each in handles), PRECISION),
        "worst_case_usd": round(sum(each.worst_case_usd for each in handles), PRECISION),
    }
