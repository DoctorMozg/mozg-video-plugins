"""A take kept shorter than the shot uses, or than the voice line over it, leaves a gap: what
could fill it with a generated shot, and at what price."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from falkit.estimate import Estimate, Estimator
from falkit.estimate_core import usd
from falkit.fill_request import FillSpec, asked_seconds, fill_endpoint, fill_input
from falkit.handle_cost import requested_s
from falkit.journal_rows import Row
from falkit.judge_chain import superseded_roots
from falkit.ledger_cli_write import Refusal
from falkit.models import UnpricedError
from falkit.plan_model import Step
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import PlanStatus, StepStatus
from falkit.trim_window import TrimLimits, kept_extent, shipped_limits

LOG = logging.getLogger(__name__)

FillKind = Literal["continue", "cutback", "take"]
_NOTHING_RUNS = (
    "nothing runs until the user says yes; or the user takes a shorter shot in the plan. "
    "A hold, a slow-down or a push-in of the last frame is not a fill."
)
# Only the price is asked of this input, so the words of the action do not matter.
_PRICED_ONLY = "the action of the fill"


@dataclass(frozen=True)
class Gap:
    """Seconds the shot needs that the kept part of its take does not hold, after the fills it
    already has. `voice_s` is the voice line over the shot, when one runs longer than its plan."""

    step_id: str
    file: str
    kept_from_s: float
    kept_to_s: float
    planned_s: float
    voice_s: float | None = None
    filled_s: float = 0.0

    @property
    def kept_s(self) -> float:
        return self.kept_to_s - self.kept_from_s

    @property
    def needed_s(self) -> float:
        return max(self.planned_s, self.voice_s or 0.0)

    @property
    def missing_s(self) -> float:
        return self.needed_s - self.kept_s - self.filled_s


@dataclass(frozen=True)
class Fill:
    """One way to fill a gap; `estimate` is None where it cannot be offered and `how` says why."""

    kind: FillKind
    how: str
    seconds: float | None = None
    estimate: Estimate | None = None


def planned_use_s(step: Step) -> float | None:
    """The seconds of the take the shot uses: its window, else the length its file is to have
    or the request asks for."""
    window = step.expect.window
    if window is not None:
        return window.length_s
    return requested_s(step)


def gap_of(
    step: Step,
    file: Path,
    sha256: str,
    rows: Sequence[Row],
    limits: TrimLimits | None = None,
    *,
    voice_s: float | None = None,
    filled_s: float = 0.0,
) -> Gap | None:
    """The gap the kept part of this take leaves; None for a take cut to enough or not cut."""
    if step.kind != "video" or step.fills is not None:
        return None
    limits = limits or shipped_limits()
    planned = planned_use_s(step)
    kept = kept_extent(rows, file, sha256)
    if planned is None or kept is None:
        return None
    gap = Gap(step.id, file.name, kept[0], kept[1], planned, voice_s, filled_s)
    return gap if gap.missing_s > limits.gap_tolerance_s else None


def _standing_file(item: StepStatus) -> tuple[Path, str] | None:
    chosen = item.chosen
    if chosen is None or chosen.entry.state != "verified":
        return None
    for record in chosen.entry.files:
        path, sha = record.get("path"), record.get("sha256")
        if isinstance(path, str) and isinstance(sha, str):
            return Path(path), sha
    return None


def kept_of(status: PlanStatus, step: Step, rows: Sequence[Row]) -> tuple[float, float] | None:
    """The part of the standing take of this request that the cut keeps, if it is cut."""
    item = status.status_of(step.id)
    stands = None if item is None else _standing_file(item)
    return None if stands is None else kept_extent(rows, *stands)


def fills_cover_s(status: PlanStatus, step: Step, rows: Sequence[Row]) -> float:
    """The seconds the verified fills after this request cover: what each kept, else what it
    was made for."""
    covered = 0.0
    for item in status.steps:
        fills = item.step.fills
        stands = _standing_file(item)
        if fills is None or fills.after != step.id or stands is None:
            continue
        kept = kept_extent(rows, *stands)
        covered += min(fills.seconds, fills.seconds if kept is None else kept[1] - kept[0])
    return covered


def gaps_of(
    status: PlanStatus,
    rows: Sequence[Row],
    limits: TrimLimits | None = None,
    voice: Mapping[str, float] | None = None,
) -> list[Gap]:
    """The open gaps of the plan: one for each request whose standing take is cut short, less
    the fills made for it. `voice` maps a request or shot id to the seconds of the voice line
    over it."""
    found: list[Gap] = []
    drawn_again = superseded_roots(status, rows)
    for item in status.steps:
        stands = _standing_file(item)
        if stands is None or item.step.id in drawn_again:
            continue
        step = item.step
        said = (voice or {}).get(step.id) or (voice or {}).get(step.links.shot_id or "")
        filled = fills_cover_s(status, step, rows)
        gap = gap_of(step, *stands, rows, limits, voice_s=said, filled_s=filled)
        if gap is not None:
            found.append(gap)
    return found


def voice_over(text: str) -> tuple[str, float]:
    """`SHOT=SECONDS`: the seconds of the voice line heard over a shot, for the command line."""
    shot, equals, seconds = text.partition("=")
    try:
        length = float(seconds)
    except ValueError:
        length = 0.0
    if not equals or not shot or length <= 0:
        raise argparse.ArgumentTypeError(
            f"--voice-over takes SHOT=SECONDS, such as s03=4.1, got {text!r}"
        )
    return shot, length


def fills_for(
    gap: Gap,
    step: Step,
    estimator: Estimator,
    schemas: PlanSchemas,
    limits: TrimLimits | None = None,
) -> tuple[Fill, ...]:
    """In order: a shot that continues from the last kept frame, a cut-back to an earlier shot,
    a new take of the whole shot. The first two cover the missing seconds and a trim margin."""
    margin = (limits or shipped_limits()).fill_handle_s
    shot = _new_shot(gap, step, estimator, schemas, margin)
    return (
        _continue(gap, shot),
        _cutback(shot),
        _priced("take", "a new take of the whole shot", gap.planned_s, estimator, step.input, step),
    )


@dataclass(frozen=True)
class _NewShot:
    asked: int | None
    estimate: Estimate | None
    why: str = ""


def _new_shot(
    gap: Gap, step: Step, estimator: Estimator, schemas: PlanSchemas, margin: float
) -> _NewShot:
    """The size and price of a shot that covers the gap, or why none is offered."""
    spec = FillSpec("continue", step.id, gap.kept_to_s, gap.missing_s, _PRICED_ONLY)
    try:
        endpoint = fill_endpoint(step, estimator.models)
        asked = asked_seconds(step, spec, endpoint, schemas, margin)
        return _NewShot(
            asked, estimator.estimate(endpoint, fill_input(step, spec, asked, endpoint, schemas))
        )
    except (Refusal, UnpricedError) as error:
        LOG.warning("no fill is offered for %s: %s", step.id, error)
        return _NewShot(None, None, f"not offered: {error}")


def _continue(gap: Gap, shot: _NewShot) -> Fill:
    if shot.estimate is None or shot.asked is None:
        return Fill("continue", shot.why)
    how = (
        f"a new shot of {shot.asked} s that opens on the last kept frame ({gap.kept_to_s:.2f} s "
        f"of the take) and covers the missing {gap.missing_s:.2f} s: "
        f"falkit plan fill PLAN --after {gap.step_id} --seconds {gap.missing_s:.2f} --action TEXT"
    )
    return Fill("continue", how, float(shot.asked), shot.estimate)


def _cutback(shot: _NewShot) -> Fill:
    if shot.estimate is None or shot.asked is None:
        return Fill("cutback", shot.why)
    how = (
        f"a new shot of {shot.asked} s that opens on a frame of an earlier shot, so the film "
        "cuts back to the scene: falkit plan fill PLAN --after SHOT --cutback EARLIER_SHOT "
        "--at SECONDS --seconds N --action TEXT"
    )
    return Fill("cutback", how, float(shot.asked), shot.estimate)


def _priced(
    kind: FillKind,
    how: str,
    seconds: float,
    estimator: Estimator,
    payload: Mapping[str, object],
    step: Step,
) -> Fill:
    try:
        return Fill(kind, how, seconds, estimator.estimate(step.endpoint, payload))
    except UnpricedError as error:
        LOG.warning("no price for a %s fill of %s: %s", kind, step.id, error)
        return Fill(kind, f"not offered: it cannot be priced: {error}")


def _need(gap: Gap) -> str:
    if gap.voice_s is not None and gap.voice_s > gap.planned_s:
        return f"the voice line over it runs {gap.voice_s:.2f} s"
    return f"the shot plans {gap.planned_s:g} s"


def gap_text(gap: Gap, fills: Sequence[Fill]) -> str:
    """The gap and its fills in the order to ask; each priced where it can be."""
    already = f", {gap.filled_s:.2f} s of it filled already" if gap.filled_s else ""
    lines = [
        f"gap in {gap.step_id}: {gap.file} is kept from {gap.kept_from_s:.2f} to "
        f"{gap.kept_to_s:.2f} s ({gap.kept_s:.2f} s) and {_need(gap)}{already}, so "
        f"{gap.missing_s:.2f} s are missing and the cut waits for them:"
    ]
    for each in fills:
        if each.estimate is None:
            lines.append(f"  {each.kind}: {each.how}")
            continue
        lines.append(
            f"  {each.kind}: {each.how}; expected {usd(each.estimate.expected_usd)}, worst case "
            f"{usd(each.estimate.worst_case_usd)}"
        )
    lines.append(f"  {_NOTHING_RUNS}")
    return "\n".join(lines) + "\n"


def gap_document(gap: Gap, fills: Sequence[Fill]) -> dict[str, object]:
    return {
        "request": gap.step_id,
        "file": gap.file,
        "kept_from_s": gap.kept_from_s,
        "kept_to_s": gap.kept_to_s,
        "planned_s": gap.planned_s,
        "voice_s": gap.voice_s,
        "filled_s": gap.filled_s,
        "missing_s": round(gap.missing_s, 3),
        "fills": [_fill_document(each) for each in fills],
    }


def _fill_document(fill: Fill) -> dict[str, object]:
    found: dict[str, object] = {"kind": fill.kind, "how": fill.how}
    if fill.estimate is not None:
        found |= {
            "seconds": fill.seconds,
            "expected_usd": fill.estimate.expected_usd,
            "worst_case_usd": fill.estimate.worst_case_usd,
        }
    return found
