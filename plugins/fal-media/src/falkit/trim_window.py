"""Where a take is padded or drifts, and its clean window: `falkit measure window`."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from operator import sub
from pathlib import Path

from falkit.config import TRIM_WINDOW_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.expect import Window
from falkit.fetch_process import ProcessRunner
from falkit.journal_rows import Row
from falkit.judge_files import JudgedFile
from falkit.judge_raster import Frame, decode_raster
from falkit.judge_take_scan import TakeScan, scan_take
from falkit.metrics_file import Method, MetricsFileError, read_metrics, record_metrics
from falkit.motion_thresholds import shipped_thresholds
from falkit.plan_model import Step
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.usable_spans import chosen_spans, scan_spans
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
_DIGITS = 3
# Speech this close to the first frame counts as speech from the first frame.
_SPEAKS_AT_START_S = 0.05
# Name -> (lowest, highest): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float]] = {
    "still_diff": (0.01, 20),
    "min_hold_s": (0.05, 5),
    "drift_diff": (1, 255),
    "drift_hold_s": (0.05, 5),
    "min_window_s": (0.1, 10),
    "gap_tolerance_s": (0.05, 5),
    "fill_handle_s": (0, 5),
}


class TrimLimitsError(FalError):
    """The trim limits data file breaks a rule of its own format."""


@dataclass(frozen=True)
class TrimLimits:
    """What the window measure compares each difference and each stretch with."""

    version: str
    source: str
    still_diff: float
    min_hold_s: float
    drift_diff: float
    drift_hold_s: float
    min_window_s: float
    gap_tolerance_s: float
    fill_handle_s: float

    @classmethod
    def load(cls, path: Path = TRIM_WINDOW_PATH) -> TrimLimits:
        try:
            document = read_json_file(path, "trim window data")
        except (StrictJsonError, OSError) as error:
            raise TrimLimitsError(str(error)) from error
        return _Reader(str(path)).limits(document)


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, TrimLimitsError)

    def limits(self, document: object) -> TrimLimits:
        top = self.as_object(document, "the file")
        self.require_keys(
            top, "the file", ("schema_version", "version", "source", "what", "thresholds")
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        body = self.as_object(top["thresholds"], "thresholds")
        self.require_keys(body, "thresholds", tuple(_BOUNDS))
        values: dict[str, float] = {}
        for name, (low, high) in _BOUNDS.items():
            where = f"thresholds/{name}"
            entry = self.as_object(body[name], where)
            self.require_keys(entry, where, ("value", "unit", "means"))
            value = entry["value"]
            if not is_number(value) or not low <= value <= high:
                raise self.failure(
                    f"{where}/value",
                    f"must be a number from {low:g} to {high:g}, got {quoted(value)}",
                )
            values[name] = float(value)
        return TrimLimits(
            version=self.require_text(top, "version", "the file"),
            source=self.require_text(top, "source", "the file"),
            **values,
        )


@lru_cache(maxsize=1)
def shipped_limits() -> TrimLimits:
    return TrimLimits.load()


@dataclass(frozen=True)
class WindowReading:
    """What the frames showed, and the window proposed; a key left None says nothing was found."""

    held_head_until_s: float | None
    idle_tail_from_s: float | None
    drift_from_s: float | None
    window: Window | None
    limits_version: str
    # Where the take's first speech starts, when the planned start lies after it.
    planned_start_cuts_speech_s: float | None = None

    def as_document(self) -> dict[str, object]:
        """The `window` measure of the metrics file: only what was found."""
        found: dict[str, object] = {}
        for key in ("held_head_until_s", "idle_tail_from_s", "drift_from_s"):
            value = getattr(self, key)
            if value is not None:
                found[key] = round(value, _DIGITS)
        if self.window is not None:
            found["window"] = {
                "from_s": round(self.window.in_s, _DIGITS),
                "to_s": round(self.window.out_s, _DIGITS),
            }
        return found


def _diff(first: Frame, second: Frame) -> float:
    return float(sum(map(abs, map(sub, first.pixels, second.pixels)))) / len(first.pixels)


def _held_head(frames: Sequence[Frame], limits: TrimLimits) -> float | None:
    """The second the picture first leaves the first frame, if it held at least `min_hold_s`."""
    for frame in frames[1:]:
        if _diff(frames[0], frame) > limits.still_diff:
            return frame.seconds if frame.seconds >= limits.min_hold_s else None
    # A take that never moves is a freeze, which the scan names; there is no head to cut off.
    return None


def _idle_tail(frames: Sequence[Frame], duration_s: float, limits: TrimLimits) -> float | None:
    """The second the last picture starts to hold, if it holds at least `min_hold_s`."""
    for frame in reversed(frames[:-1]):
        if _diff(frames[-1], frame) > limits.still_diff:
            later = frames[frame.number]
            return later.seconds if duration_s - later.seconds >= limits.min_hold_s else None
    return None


def _drift(frames: Sequence[Frame], duration_s: float, limits: TrimLimits) -> float | None:
    """The first second from which the picture stays far from the first frame for `drift_hold_s`."""
    far = [_diff(frames[0], frame) >= limits.drift_diff for frame in frames]
    for index, frame in enumerate(frames):
        if not far[index]:
            continue
        end = frame.seconds + limits.drift_hold_s
        held = all(far[later] for later in range(index, len(frames)) if frames[later].seconds < end)
        if held and duration_s - frame.seconds >= limits.drift_hold_s:
            return frame.seconds
    return None


def speech_onset(metrics: Mapping[str, object] | None) -> float | None:
    """The first second of recorded talk in the take's measures; None where none was recorded."""
    found = None if metrics is None else metrics.get("speech")
    windows = found.get("windows") if isinstance(found, Mapping) else None
    if not isinstance(windows, list):
        return None
    starts = [
        float(each["from_s"])
        for each in windows
        if isinstance(each, Mapping) and is_number(each.get("from_s"))
    ]
    return min(starts) if starts else None


def speaks_from_start(speech_from_s: float | None) -> bool:
    """A take that speaks at its first frame: its settling frames carry the first word."""
    return speech_from_s is not None and speech_from_s < _SPEAKS_AT_START_S


def start_by_speech(start: float, speech_from_s: float | None) -> float:
    """A window start never lies after the first speech of the take, nor before 0."""
    if speech_from_s is None:
        return start
    return min(start, max(speech_from_s, 0.0))


def _clean(
    scan: TakeScan,
    head: float | None,
    tail: float | None,
    limits: TrimLimits,
    speech_from_s: float | None,
) -> list[tuple[float, float]]:
    end = scan.duration_s if tail is None else tail
    start = 0.0 if head is None else start_by_speech(head, speech_from_s)
    if end - start < limits.min_window_s:
        # A head that leaves too little before the tail is not cut; the take keeps its start.
        start = 0.0
    found = []
    for span in scan_spans(scan, speaks_from_start(speech_from_s)):
        low, high = max(span.from_s, start), min(span.to_s, end)
        if high - low >= limits.min_window_s:
            found.append((low, high))
    return found


def _nearest(spans: Sequence[tuple[float, float]], planned: Window | None) -> tuple[float, float]:
    if planned is None:
        return max(spans, key=lambda each: each[1] - each[0])

    def apart(each: tuple[float, float]) -> tuple[float, float]:
        overlap = min(each[1], planned.out_s) - max(each[0], planned.in_s)
        centre = abs((each[0] + each[1]) / 2 - (planned.in_s + planned.out_s) / 2)
        return (-overlap, centre)

    return min(spans, key=apart)


def _placed(span: tuple[float, float], planned: Window | None) -> Window:
    """The planned length as near the planned start as the span allows; the whole span if short."""
    low, high = span
    if planned is None or high - low <= planned.length_s:
        return Window(low, high)
    start = min(max(planned.in_s, low), high - planned.length_s)
    return Window(start, start + planned.length_s)


def measure_window(
    frames: Sequence[Frame],
    scan: TakeScan,
    limits: TrimLimits,
    planned: Window | None = None,
    *,
    locked: bool = False,
    speech_from_s: float | None = None,
) -> WindowReading:
    """The padding and the drift of a take, and the window nearest `planned` clear of the padding
    and of what the scan found. A held head never cuts the take's first speech (`speech_from_s`):
    a face can hold still while it talks. `locked` is a shot planned with a still camera, where
    drift is measured; it never cuts the window, since a whole-frame difference cannot tell a
    camera move from a subject's."""
    if len(frames) < 2:
        raise ValueError(f"a window needs at least 2 frames, got {len(frames)}")
    head = _held_head(frames, limits)
    tail = _idle_tail(frames, scan.duration_s, limits)
    drift = _drift(frames, scan.duration_s, limits) if locked else None
    spans = _clean(scan, head, tail, limits, speech_from_s)
    window = _placed(_nearest(spans, planned), planned) if spans else None
    # The package author chose the start, so it stands; the text names what it costs.
    cut = None
    if (
        window is not None
        and planned is not None
        and speech_from_s is not None
        and window.in_s > speech_from_s
        and planned.in_s > speech_from_s
    ):
        cut = speech_from_s
    LOG.info(
        "window: head %s, tail %s, drift %s, proposed %s",
        head,
        tail,
        drift,
        None if window is None else f"{window.in_s:.2f}-{window.out_s:.2f}",
    )
    return WindowReading(head, tail, drift, window, limits.version, cut)


def measure_take_window(
    video: Path,
    runner: ProcessRunner,
    scan: TakeScan,
    planned: Window | None,
    *,
    locked: bool,
    limits: TrimLimits | None = None,
    speech_from_s: float | None = None,
) -> WindowReading:
    """Decodes the take once more at the scan's size and measures its window against the scan."""
    use = shipped_limits() if limits is None else limits
    raster = decode_raster(
        video, runner, shipped_thresholds().raster_width, shipped_thresholds().raster_height
    )
    return measure_window(
        raster.frames, scan, use, planned, locked=locked, speech_from_s=speech_from_s
    )


def measured_window(
    step: Step, judged: JudgedFile, runner: ProcessRunner, scan: TakeScan | None = None
) -> WindowReading:
    """Measures the judged take against its scan (made here if not given), and keeps what was
    found beside it."""
    if scan is None:
        scan = scan_take(judged.path, runner, shipped_thresholds())
    motion = None if step.shows is None else step.shows.motion
    reading = measure_take_window(
        judged.path,
        runner,
        scan,
        step.expect.window,
        locked=motion is not None and bool(motion.static),
        speech_from_s=speech_onset(read_metrics(judged.path, judged.sha256)),
    )
    record_metrics(
        judged.path,
        judged.sha256,
        {"window": reading.as_document()},
        [Method("falkit-window", reading.limits_version)],
    )
    return reading


def window_text(name: str, reading: WindowReading) -> str:
    lines = [f"window of {name} (limits {reading.limits_version}, UNTESTED):"]
    found = (
        ("held head", "the picture holds the first frame until", reading.held_head_until_s),
        ("idle tail", "the picture holds the last frame from", reading.idle_tail_from_s),
        ("drift", "the picture leaves the first frame for good from", reading.drift_from_s),
    )
    for name_of, what, at in found:
        lines.append(f"  {name_of}: " + ("none" if at is None else f"{what} {at:.2f} s"))
    if reading.drift_from_s is not None:
        lines.append(
            f"  the stretch before the drift is 0.00 to {reading.drift_from_s:.2f} s: keep it with "
            "`falkit review --use` if the camera moved; the drift reading cannot tell a camera "
            "move from a subject's move, so it does not cut the window"
        )
    if reading.planned_start_cuts_speech_s is not None:
        lines.append(
            f"  warning: the planned start cuts speech that starts at "
            f"{reading.planned_start_cuts_speech_s:.2f} s; set the shot's in_s to 0 to keep it"
        )
    if reading.window is None:
        lines.append("  window: no clean stretch is left, so none is proposed")
    else:
        lines.append(
            f"  window: {reading.window.in_s:.2f} to {reading.window.out_s:.2f} s "
            f"({reading.window.length_s:.2f} s); keep it with `falkit review --use`"
        )
    return "\n".join(lines) + "\n"


def kept_window(file: Path, sha256: str) -> tuple[float, float] | None:
    """The window `measure window` proposed for these bytes; None where it ran and found no clean
    stretch, or has not run."""
    metrics = read_metrics(file, sha256)
    found = None if metrics is None else metrics.get("window")
    span = found.get("window") if isinstance(found, Mapping) else None
    if not isinstance(span, Mapping):
        return None
    start, end = span.get("from_s"), span.get("to_s")
    if not (is_number(start) and is_number(end)) or end <= start:
        return None
    return float(start), float(end)


def kept_extent(rows: Sequence[Row], file: Path, sha256: str) -> tuple[float, float] | None:
    """What the cut keeps of a take, in seconds of the file: from the first to the last second of
    the user's stretches (else the agent's), else the measured window; None where the whole take
    stands."""
    chosen = chosen_spans(rows, sha256)
    if chosen:
        return min(each.from_s for each in chosen), max(each.to_s for each in chosen)
    try:
        return kept_window(file, sha256)
    except MetricsFileError as error:
        LOG.warning("the window of %s cannot be read: %s", file.name, error)
        return None


def proposed_line(file: Path, sha256: str) -> str | None:
    """One line for a sheet or a review: the window to keep, in seconds of the file."""
    window = kept_window(file, sha256)
    if window is None:
        return None
    return (
        f"window proposed by the measure: {window[0]:.2f} to {window[1]:.2f} s of the file; "
        f"`falkit review --by user --verdict pass` keeps it unless --use gives another"
    )
