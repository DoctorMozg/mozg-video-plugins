"""How a scan is told: one line for each event, in words that a judge and a person both read."""

from __future__ import annotations

from pathlib import Path
from typing import assert_never

from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan


def frames_text(event: ScanEvent) -> str:
    if event.from_frame == event.to_frame:
        return f"frame {event.from_frame}"
    return f"frames {event.from_frame} to {event.to_frame}"


def times_text(event: ScanEvent) -> str:
    if event.from_s == event.to_s:
        return f"{event.from_s:.2f} s"
    return f"{event.from_s:.2f} s to {event.to_s:.2f} s"


def span_text(event: ScanEvent) -> str:
    """The frames of an event with their times: `frames 1 to 8 (0.00 s to 0.29 s)`."""
    return f"{frames_text(event)} ({times_text(event)})"


def describe_event(event: ScanEvent) -> str:
    """What the scan measured, with the frames and the times, for a line or for evidence."""
    where = span_text(event)
    match event.kind:
        case "cut":
            return (
                f"cut between frames {event.from_frame} and {event.to_frame} "
                f"({times_text(event)}), a jump of {event.score:.1f} grey levels"
            )
        case "flash":
            return f"flash at {where}, {event.score:.1f} grey levels away from the frames around it"
        case "black":
            return f"black frames at {where}, the darkest at mean grey {event.score:.1f}"
        case "freeze":
            return f"freeze: the same picture over {where}, held for {event.score:.2f} s"
        case "bad_start":
            return (
                f"bad start: {where} are unlike the shot that follows and settle into it, "
                f"{event.score:.1f} grey levels away"
            )
        case "impact":
            return (
                f"impact onset at {where}: a few cells of the finer picture jump by up to "
                f"{event.score:.1f} grey levels while the rest stays, as a local break does"
            )
        case _:
            assert_never(event.kind)


def scan_lines(subject: str, scan: TakeScan) -> list[str]:
    """The header and one line for each event of a scan, as `scan of <subject>: ...`."""
    rate = "unknown rate" if scan.fps is None else f"{scan.fps:.3f} fps"
    lines = [f"scan of {subject}: {scan.frames} frames, {rate}, {scan.duration_s:.2f} s"]
    if scan.events:
        lines += [f"  {describe_event(event)}" for event in scan.events]
    elif scan.impact_looked_for:
        lines.append(
            "  no event: no cut, flash, black frames, freeze or bad start, no impact onset"
        )
    else:
        # A scan kept by an older version never looked for onsets, so their lack proves nothing.
        lines.append(
            "  no event: no cut, flash, black frames, freeze or bad start "
            "(impact onsets were not looked for)"
        )
    return lines


def scan_text(video: Path, scan: TakeScan) -> str:
    lines = scan_lines(video.name, scan)
    lines.append(f"thresholds: {scan.thresholds_version} (data/motion_scan.json)")
    return "\n".join(lines) + "\n"


def scan_document(video: Path, scan: TakeScan) -> dict[str, object]:
    return {"file": str(video), **scan.as_document(with_times=False)}
