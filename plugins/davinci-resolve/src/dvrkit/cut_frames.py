"""The cuts of a master read back against the conform plan: each side of a cut is compared by PSNR
with the frame the plan put on top there and with the take's frames up to SLIP_REACH either side,
and is checked for a black or held picture. The lines below were read on one film's masters at
most, so every finding warns."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Iterator, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path, PurePath
from typing import Protocol

import numpy as np

from dvrkit.conform_apply import load_plan
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import Fit, MediaFile, ShotKey
from dvrkit.deliver import MediaFacts
from dvrkit.master_frames import FfmpegFrames, Rgb, Shape
from dvrkit.picture_metrics import luma
from dvrkit.probe_rules import QcFinding

LOG = logging.getLogger(__name__)

# Frames are compared at most this long on their long side; the take PSNRs below were read so.
ANALYSIS_SIDE = 960
# A take whose planned frame scores this much against a neighbour of its own moves too little for
# a one-frame slip to show; 5 of one film's 70 takes did (UNTESTED as a line).
STILL_DB = 46.0
# Two master frames this alike are one picture held (UNTESTED).
HELD_DB = 50.0
# A side darker than this in the master, where its planned frame is not, is black (0-255 luma).
BLACK_LUMA = 8.0
# A side that shows a frame of its take, ungraded, scores at least this against it: the conversion
# path alone gave 43 to 46 dB on one film, and one film's clean master 39.1 to 47.6 dB at every cut
# (2026-11-05); UNTESTED beyond them. A graded side scores less (25 to 31 dB under a CDL cast).
UNGRADED_DB = 35.0
# How many frames either side of the planned one a side is looked for; a slip of 5 frames on one
# film's master read +1 when only the neighbours were read.
SLIP_REACH = 12
RATE_TOLERANCE = 0.01
FULL_SCALE = 255.0


class FrameSource(Protocol):
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> AbstractContextManager[Iterator[tuple[int, Rgb]]]: ...


def psnr(one: Rgb, other: Rgb) -> float:
    """Peak signal-to-noise ratio of two pictures of one size in dB; infinite when equal."""
    if one.shape != other.shape:
        raise ValueError(f"cannot compare pictures of {one.shape} and {other.shape}")
    error = float(np.mean((one.astype(np.int32) - other.astype(np.int32)) ** 2))
    return math.inf if error == 0 else 10 * math.log10(FULL_SCALE**2 / error)


@dataclass(frozen=True)
class Layer:
    """A picture of the plan, on V1 or an insert above it, and where its file is read; `key` is
    the key shot the plan marks, None for any other and in a plan written before it."""

    shot_id: str
    track: int
    start_frame: int
    end_frame: int
    source_in: int
    media_key: str
    scene_id: str
    key: ShotKey | None = None

    @property
    def name(self) -> str:
        return (
            f"shot {self.shot_id}" if self.track == 1 else f"insert {self.shot_id} on V{self.track}"
        )


@dataclass(frozen=True)
class Side:
    """The master frame on one side of a cut, the layer the plan shows there, and the master
    frame next to it on the same side, which tells a held picture."""

    frame: int
    layer: Layer
    first: bool
    inner: int | None

    @property
    def planned(self) -> int:
        """The frame of the layer's file the plan shows on this side."""
        return self.layer.source_in + self.frame - self.layer.start_frame

    @property
    def name(self) -> str:
        return f"the {'first' if self.first else 'last'} frame of {self.layer.name}"


class PlannedPictures:
    """What the plan shows on top at each frame: the highest insert over it, else its V1 shot;
    a gap shows nothing planned and a dissolve mixes two."""

    def __init__(self, plan: ConformPlan) -> None:
        self.length = plan.length
        self.shots = [
            Layer(
                s.shot_id,
                1,
                s.start_frame,
                s.end_frame,
                s.source_in,
                s.media_key,
                s.scene_id,
                s.key,
            )
            for s in plan.segments
            if s.kind == "shot" and s.source_in is not None and s.media_key is not None
        ]
        inserts = [
            Layer(
                i.shot_id,
                i.track,
                i.start_frame,
                i.end_frame,
                i.source_in,
                i.media_key,
                i.scene_id,
                i.key,
            )
            for i in plan.inserts
        ]
        self._inserts = sorted(inserts, key=lambda layer: layer.track, reverse=True)
        # Centred on the cut as the conform lays it: half before, the rest after.
        self._mixed = [
            (s.start_frame - s.dissolve_in // 2, s.start_frame - s.dissolve_in // 2 + s.dissolve_in)
            for s in plan.segments
            if s.dissolve_in is not None
        ]
        self._edges = sorted(
            {s.start_frame for s in plan.segments}
            | {edge for i in plan.inserts for edge in (i.start_frame, i.end_frame)}
        )

    def top(self, frame: int) -> Layer | None:
        for layer in (*self._inserts, *self.shots):
            if layer.start_frame <= frame < layer.end_frame:
                return layer
        return None

    def mixes(self, frame: int, layer: Layer) -> bool:
        return layer.track == 1 and any(low <= frame < high for low, high in self._mixed)

    def _side(self, frame: int, layer: Layer, first: bool) -> Side:
        inner = frame + 1 if first else frame - 1
        alone = not 0 <= inner < self.length or self.top(inner) != layer or self.mixes(inner, layer)
        return Side(frame, layer, first, None if alone else inner)

    def cuts(self) -> tuple[list[tuple[Side, Side]], int]:
        """The two sides of each cut between planned pictures, and how many a dissolve hides."""
        found: list[tuple[Side, Side]] = []
        dissolved = 0
        for cut in (edge for edge in self._edges if 0 < edge < self.length):
            before, after = self.top(cut - 1), self.top(cut)
            if before is None or after is None or before == after:
                continue
            if self.mixes(cut - 1, before) or self.mixes(cut, after):
                dissolved += 1
                continue
            found.append((self._side(cut - 1, before, False), self._side(cut, after, True)))
        return found, dissolved


def analysis_size(width: int, height: int, longest: int = ANALYSIS_SIDE) -> tuple[int, int]:
    scale = min(1.0, longest / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def take_shape(
    media: MediaFile, master: tuple[int, int], fit: Fit | None, longest: int = ANALYSIS_SIDE
) -> Shape | str:
    """How a take is laid on the master and brought to the analysis size, after the plan's fit;
    a text says why it cannot be told."""
    width, height = analysis_size(*master, longest)
    area = f"scale={width}:{height}:flags=area"
    if media.width is None or media.height is None:
        return "the plan does not give the size of its file"
    if (media.width, media.height) == master:
        return Shape(width, height, area)
    if fit is None:
        return "the plan does not say how a take of another size is fitted"
    if fit == "fill":
        filters = f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=area,"
        return Shape(width, height, filters + f"crop={width}:{height}")
    if fit == "fit":
        filters = f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=area,"
        return Shape(width, height, filters + f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black")
    # A centre crop keeps the take's own pixels and pads what the master has more of.
    kept = (min(media.width, master[0]), min(media.height, master[1]))
    at = ((master[0] - kept[0]) // 2, (master[1] - kept[1]) // 2)
    padded = f"crop={kept[0]}:{kept[1]},pad={master[0]}:{master[1]}:{at[0]}:{at[1]}:black"
    return Shape(width, height, f"{padded},{area}")


def rate_problem(media: MediaFile, timeline_fps: int) -> str | None:
    if media.fps is None:
        return "the plan does not give the rate of its file"
    if Fraction(media.fps) != timeline_fps:
        # Resolve retimes such a take, so which of its frames lands where is Resolve's choice.
        return f"its file runs at {media.fps} fps on a {timeline_fps} fps timeline"
    return None


def read_pictures(
    frames: Iterator[tuple[int, Rgb]], keep: set[int], pairs: set[tuple[int, int]]
) -> tuple[dict[int, Rgb], dict[tuple[int, int], float]]:
    """Keeps the pictures asked for, and scores each pair of adjacent frames as it passes, so a
    frame wanted only for its pair is not held."""
    kept: dict[int, Rgb] = {}
    scored: dict[tuple[int, int], float] = {}
    last: tuple[int, Rgb] | None = None
    for number, picture in frames:
        if last is not None and (last[0], number) in pairs:
            scored[(last[0], number)] = psnr(last[1], picture)
        if number in keep:
            kept[number] = picture
        last = (number, picture)
    return kept, scored


def score_sides(
    frames: Iterator[tuple[int, Rgb]], sides: list[tuple[int, Rgb]], keep: set[int]
) -> tuple[list[dict[int, float]], dict[int, Rgb]]:
    """Scores each side's master picture against every take frame within SLIP_REACH of its
    planned frame as the frames pass, by offset; only the frames in `keep` are held."""
    scores: list[dict[int, float]] = [{} for _ in sides]
    kept: dict[int, Rgb] = {}
    for number, picture in frames:
        for scored, (planned, master) in zip(scores, sides, strict=True):
            if abs(number - planned) <= SLIP_REACH:
                scored[number - planned] = psnr(master, picture)
        if number in keep:
            kept[number] = picture
    return scores, kept


def _pair(one: int, other: int) -> tuple[int, int]:
    return (min(one, other), max(one, other))


@dataclass(frozen=True)
class Measure:
    """What was read for one side: the master frame against the planned frame and its
    neighbours by offset, and the likeness of the frames next to each other."""

    scores: Mapping[int, float]
    master_luma: float
    planned_luma: float
    # The planned frame against its closest neighbour in the take; None when it has none.
    own: float | None
    # The master frame against the one next to it on the same side; None when there is none.
    held: float | None


def judge_side(side: Side, measure: Measure, file: str, no_grade: bool) -> list[QcFinding]:
    """The findings of one side; a still take is noted as one that cannot be told."""
    where = f"{side.name} (master frame {side.frame})"
    planned = side.planned
    if measure.master_luma < BLACK_LUMA <= measure.planned_luma:
        return [
            _warn(
                "cut_black",
                f"{where} is black in the master (luma {measure.master_luma:.1f} of 255) where "
                f"frame {planned} of {file} is not ({measure.planned_luma:.1f})",
            )
        ]
    found: list[QcFinding] = []
    best = max(measure.scores, key=lambda offset: (measure.scores[offset], offset == 0))
    if no_grade and measure.scores[best] < UNGRADED_DB:
        found.append(
            _warn(
                "cut_colour_changed",
                f"{where} scores {measure.scores[best]:.1f} dB against {file}, under "
                f"{UNGRADED_DB:g} dB, though no grade is intended",
            )
        )
    if measure.own is None or measure.own >= STILL_DB:
        why = (
            "the take has no frame next to the planned one"
            if measure.own is None
            else f"the take moves too little: its frame {planned} scores {measure.own:.1f} dB "
            f"against a neighbour, at or above {STILL_DB:g} dB"
        )
        return [*found, _warn("cut_not_judged", f"{where}: cannot tell a slip or a hold: {why}")]
    if best != 0 and measure.scores[best] < UNGRADED_DB:
        # A grade, another picture or a slip past the reach: the best of poor scores is no offset.
        reach = f"±{SLIP_REACH}"
        found.append(
            _warn(
                "cut_not_judged",
                f"{where}: cannot tell a slip: no frame within {reach} of frame {planned} of "
                f"{file} scores the {UNGRADED_DB:g} dB of a match (best frame {planned + best}, "
                f"{measure.scores[best]:.1f} dB; frame {planned} {measure.scores[0]:.1f} dB)",
            )
        )
    elif best != 0:
        frames = "frame" if abs(best) == 1 else "frames"
        found.append(
            _warn(
                "cut_off_by_frames",
                f"{where} shows frame {planned + best} of {file} where the plan has {planned} "
                f"({measure.scores[best]:.1f} dB against {measure.scores[0]:.1f}): it is "
                f"{best:+d} {frames} off",
            )
        )
    if measure.held is not None and measure.held >= HELD_DB:
        found.append(
            _warn(
                "cut_frozen",
                f"{where} holds still in the master ({measure.held:.1f} dB to the frame next to "
                f"it) where frames of {file} move ({measure.own:.1f} dB)",
            )
        )
    return found


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("cut frames: %s: %s", code, message)
    return QcFinding("warn", code, message)


def _cannot_tell(side: Side, why: str) -> QcFinding:
    return _warn("cut_not_judged", f"{side.name} (master frame {side.frame}): cannot tell: {why}")


class CutFrames:
    """Judges the cuts of a master against the conform plan the timeline was built from."""

    def __init__(self, plan: ConformPlan, reader: FrameSource, no_grade: bool = False) -> None:
        if not isinstance(plan, ConformPlan):
            raise ValueError(f"the plan must be a ConformPlan, got {plan!r}")
        if not callable(getattr(reader, "frames", None)):
            raise ValueError(f"the reader must have frames, got {reader!r}")
        self._plan = plan
        self._reader = reader
        if not isinstance(no_grade, bool):
            raise ValueError(f"no_grade must be true or false, got {no_grade!r}")
        self._no_grade = no_grade
        self._media = {media.key: media for media in plan.media}

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]:
        rate = self._plan.project.timeline_fps
        if abs(facts.fps - rate) > RATE_TOLERANCE:
            note = (
                f"the master runs at {facts.fps:g} fps and the plan at {rate}, so no cut is judged"
            )
            return [_warn("cut_not_judged", note)]
        cuts, dissolved = PlannedPictures(self._plan).cuts()
        LOG.info("%d cut(s) to judge, %d left to a dissolve", len(cuts), dissolved)
        sides = [side for cut in cuts for side in cut]
        if not sides:
            return []
        master = (facts.width, facts.height)
        pictures, held = self._read_master(path, master, sides)
        found: list[QcFinding] = []
        for key in sorted({side.layer.media_key for side in sides}):
            mine = [side for side in sides if side.layer.media_key == key]
            found += self._judge_take(self._media[key], master, mine, pictures, held)
        return found

    def _read_master(
        self, path: Path, master: tuple[int, int], sides: list[Side]
    ) -> tuple[dict[int, Rgb], dict[tuple[int, int], float]]:
        width, height = analysis_size(*master)
        shape = Shape(width, height, f"scale={width}:{height}:flags=area")
        keep = {side.frame for side in sides}
        pairs = {_pair(side.frame, side.inner) for side in sides if side.inner is not None}
        wanted = keep | {number for pair in pairs for number in pair}
        with self._reader.frames(path, shape, wanted) as frames:
            return read_pictures(frames, keep, pairs)

    def _judge_take(
        self,
        media: MediaFile,
        master: tuple[int, int],
        sides: list[Side],
        pictures: dict[int, Rgb],
        held: dict[tuple[int, int], float],
    ) -> list[QcFinding]:
        file = PurePath(media.path).name
        rate = self._plan.project.timeline_fps
        shape = rate_problem(media, rate) or take_shape(media, master, self._plan.project.fit)
        if isinstance(shape, str):
            return [_cannot_tell(side, shape) for side in sides]
        # A frame the file does not hold is not asked for, so a neighbour past its end is not read.
        last = (media.frames or 0) - 1
        reach = range(-SLIP_REACH, SLIP_REACH + 1)
        wanted = {
            side.planned + offset
            for side in sides
            for offset in reach
            if 0 <= side.planned + offset <= last
        }
        if not wanted:
            return [_cannot_tell(side, f"{file} holds no frame it plans") for side in sides]
        near = {side.planned + offset for side in sides for offset in (-1, 0, 1)} & wanted
        masters = [(side.planned, pictures[side.frame]) for side in sides]
        with self._reader.frames(Path(media.path), shape, wanted) as frames:
            scores, takes = score_sides(frames, masters, near)
        found: list[QcFinding] = []
        for side, scored in zip(sides, scores, strict=True):
            if side.planned not in takes:
                found.append(_cannot_tell(side, f"{file} ends before frame {side.planned}"))
                continue
            measure = self._measure(side, pictures[side.frame], scored, takes, held)
            found += judge_side(side, measure, file, self._no_grade)
        return found

    @staticmethod
    def _measure(
        side: Side,
        master: Rgb,
        scores: dict[int, float],
        takes: dict[int, Rgb],
        held: dict[tuple[int, int], float],
    ) -> Measure:
        planned = side.planned
        neighbours = [
            psnr(takes[planned], takes[n]) for n in (planned - 1, planned + 1) if n in takes
        ]
        pair = None if side.inner is None else held.get(_pair(side.frame, side.inner))
        return Measure(
            scores=scores,
            master_luma=float(luma(master).mean()),
            planned_luma=float(luma(takes[planned]).mean()),
            own=max(neighbours) if neighbours else None,
            held=pair,
        )


def load_cut_frames(plan: Path, no_grade: bool) -> CutFrames:
    """The cut check of a run; the plan is read now, before anything renders."""
    return CutFrames(load_plan(plan).plan, FfmpegFrames(), no_grade)
