"""The frames of a pair sheet: the earlier take at its out point and half a second before it, the
later take at its in point and half a second after it, each drawn large on its own."""

from __future__ import annotations

import logging
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.judge_contact import LAST_WIDTH
from falkit.judge_take_scan import TakeScan
from falkit.text import clipped, quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

PAIR_GAP_S = 0.5
EARLIER_REF = "A"
LATER_REF = "B"
Side = Literal["earlier", "later"]
_HEAD = ("-nostdin", "-v", "error", "-protocol_whitelist", "file")
_ONE_FRAME = ("-frames:v", "1", "-update", "1", "-y")


class PairFramesError(FalError):
    """ffmpeg drew no frame of a pair, or left one out."""


@dataclass(frozen=True)
class PairFrame:
    """A frame of one side of a joint, cited by `ref`: A1, A2 before the joint, B1, B2 after."""

    ref: str
    side: Side
    frame: int
    seconds: float
    # The moment the plan asks for: the out or in point, or half a second off it.
    asked_s: float


@dataclass(frozen=True)
class PairFrames:
    """The frames of both sides, each side in time order."""

    earlier: tuple[PairFrame, ...]
    later: tuple[PairFrame, ...]

    @property
    def all(self) -> tuple[PairFrame, ...]:
        return (*self.earlier, *self.later)

    def locate(self, ref: object) -> PairFrame | None:
        """The frame a ref cites; None for a ref the sheet does not show."""
        return next((each for each in self.all if each.ref == ref), None)


def _nearest(times: Sequence[float], mark: float) -> int:
    """The index of the frame whose time is closest to `mark`; the earlier one on a tie."""
    index = bisect_left(times, mark)
    if index == 0:
        return 0
    if index == len(times):
        return len(times) - 1
    return index if times[index] - mark < mark - times[index - 1] else index - 1


def _side(
    scan: TakeScan, side: Side, point: float, off: float, prefix: str
) -> tuple[PairFrame, ...]:
    """The frame of the point and the one half a second off it, in time order, each once."""
    times = scan.times
    if point > times[-1] + PAIR_GAP_S:
        LOG.warning("the %s take's point at %.2f s lies past its end", side, point)
    picked = {_nearest(times, point): point}
    # Half a second off the point can fall on the point's own frame, or before the first one.
    picked.setdefault(_nearest(times, max(off, 0.0)), off)
    return tuple(
        PairFrame(f"{prefix}{place}", side, index + 1, times[index], mark)
        for place, (index, mark) in enumerate(sorted(picked.items()), start=1)
    )


def _checked(scan: object, point: object, name: str) -> TakeScan:
    if not isinstance(scan, TakeScan) or not scan.times:
        raise ValueError(f"{name} must be the scan of a take with frames, got {quoted(scan)}")
    if not is_number(point) or point < 0:
        raise ValueError(f"the {name} point must be seconds, 0 or more, got {quoted(point)}")
    return scan


def pair_frames(earlier: TakeScan, out_s: float, later: TakeScan, in_s: float) -> PairFrames:
    """The frames to draw: the earlier take ends at `out_s`, the later one starts at `in_s`."""
    _checked(earlier, out_s, "earlier")
    _checked(later, in_s, "later")
    return PairFrames(
        _side(earlier, "earlier", out_s, out_s - PAIR_GAP_S, EARLIER_REF),
        _side(later, "later", in_s, in_s + PAIR_GAP_S, LATER_REF),
    )


def frame_name(each: PairFrame) -> str:
    return f"pair-{each.ref}-f{each.frame:03d}.png"


def _command(video: Path, frames: Sequence[PairFrame], targets: Sequence[Path]) -> list[str]:
    """Selects each frame by its number, so a frame is never picked by its time."""
    split = f"[0:v]split={len(frames)}" + "".join(f"[b{place}]" for place in range(len(frames)))
    graph = [split] + [
        f"[b{place}]select=eq(n\\,{each.frame - 1}),scale=min({LAST_WIDTH}\\,iw):-2[o{place}]"
        for place, each in enumerate(frames)
    ]
    outputs: list[str] = []
    for place, target in enumerate(targets):
        outputs += ["-map", f"[o{place}]", *_ONE_FRAME, str(target)]
    return [
        FFMPEG,
        *_HEAD,
        *["-i", str(video), "-an", "-sn", "-dn"],
        *["-filter_complex", ";".join(graph)],
        *outputs,
    ]


def _draw(video: Path, frames: Sequence[PairFrame], folder: Path, runner: ProcessRunner) -> None:
    targets = [folder / frame_name(each) for each in frames]
    done = runner.run(_command(video, frames, targets), SCAN_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise PairFramesError(f"ffmpeg drew no frame of {quoted(video.name)}: {reason}")
    for path in targets:
        if not path.is_file() or path.stat().st_size == 0:
            raise PairFramesError(f"ffmpeg finished but left no picture at {path.name}")


def render_pair_frames(
    earlier: Path, later: Path, frames: PairFrames, folder: Path, runner: ProcessRunner
) -> tuple[Path, ...]:
    """Draws the frames of both takes into the existing folder, one ffmpeg pass for each take."""
    for name, video in (("earlier", earlier), ("later", later)):
        if not isinstance(video, Path) or not video.is_file():
            raise ValueError(f"the {name} take must be a file, got {quoted(video)}")
    if not isinstance(frames, PairFrames):
        raise ValueError(f"frames must be PairFrames, got {quoted(frames)}")
    if not folder.is_dir():
        raise ValueError(f"folder must be an existing folder, got {quoted(folder)}")
    _draw(earlier, frames.earlier, folder, runner)
    _draw(later, frames.later, folder, runner)
    LOG.info("%d frame(s) of the pair are in %s", len(frames.all), folder)
    return tuple(folder / frame_name(each) for each in frames.all)
