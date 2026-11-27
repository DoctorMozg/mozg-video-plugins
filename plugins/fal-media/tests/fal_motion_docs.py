"""Scans, layouts and take sheets of invented content, for the tests of the motion judge."""

from __future__ import annotations

from fal_judge_docs import a_clip_request, shows, toy_plan
from fal_plan_docs import IMAGE_TO_VIDEO, Json, parsed, plate
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_scan import EventKind, ScanEvent
from falkit.judge_sheet import Sheet, build_sheet
from falkit.judge_take_scan import TakeScan

RATE = 24.0


def event(kind: EventKind, first: int, last: int | None = None, rate: float = RATE) -> ScanEvent:
    """An event over frames `first` to `last` (counted from 1) of a take at an even rate."""
    end = first if last is None else last
    return ScanEvent(kind, first, end, (first - 1) / rate, (end - 1) / rate, 50.0)


def scan_of(frames: int = 48, *events: ScanEvent, rate: float = RATE) -> TakeScan:
    """The scan of a take of this many frames at an even rate, with the events given."""
    times = tuple(round(place / rate, 6) for place in range(frames))
    return TakeScan(frames, rate, frames / rate, times, events, "start-1", "tested on nothing")


def scan_at(times: tuple[float, ...], *events: ScanEvent) -> TakeScan:
    """The scan of a take whose frames lie at the given times, as a take of uneven rate does."""
    length = times[-1] if times else 0.0
    return TakeScan(len(times), None, length, times, events, "start-1", "tested on nothing")


def facts_of(scan: TakeScan) -> TakeFacts:
    return TakeFacts(scan, plan_layout(scan))


def motion(**parts: object) -> Json:
    """A `shows.motion` of the given parts."""
    return dict(parts)


def clip_showing(step_id: str = "shot", **parts: object) -> Json:
    """A take request whose `shows` holds the given parts, such as `motion=` or `people=`."""
    return a_clip_request(step_id, shows=shows(**parts))


def sheet_for(*requests: Json, scan: TakeScan | None = None, step: str | None = None) -> Sheet:
    """The sheet of the last request (or the one named) of a plan, with a scan for a take."""
    document = toy_plan(*requests)
    plan = parsed(document)
    found = plan.step(step or str(requests[-1]["id"]))
    assert found is not None, "the plan has no such request"
    return build_sheet(plan, found, take=None if scan is None else facts_of(scan))


def framed_clip(first: str | None = None, last: str | None = None, **parts: object) -> Json:
    """An image-to-video request sent the pictures of two requests to start and end on."""
    sent: Json = {"prompt": "she turns"}
    depends: list[str] = []
    if first is not None:
        sent["image_url"] = f"@ref:{first}"
        depends.append(first)
    if last is not None:
        sent["end_image_url"] = f"@ref:{last}"
        depends.append(last)
    body: Json = {
        "id": "shot",
        "kind": "video",
        "endpoint": IMAGE_TO_VIDEO,
        "input": sent,
        "depends_on": depends,
    }
    return body | ({"shows": shows(**parts)} if parts else {})


def start_and_end() -> tuple[Json, Json]:
    """The two plates a take can start and end on; their prompts differ so calls tell them apart."""
    return (
        plate(id="from", input={"prompt": "a pier at dawn, her back to us"}),
        plate(id="to", input={"prompt": "a pier at dawn, facing the door"}),
    )
