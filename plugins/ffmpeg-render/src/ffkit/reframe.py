"""`ffkit reframe`: finds the subject of a video with OpenCV and writes a crop path that keeps it in
a window of the wanted aspect. numpy and OpenCV are imported only here, and only when it runs:
rendering a finished path needs neither.

Pictures come from one ffmpeg that decodes at a low rate, already rotated as the render will see
them. Per shot: YuNet faces, else HOG people, else the motion centre against the shot's median
picture; the track chosen is smoothed by `reframe_track`."""

from __future__ import annotations

import itertools
import json
import logging
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType
from typing import Any, TypeAlias

from ffkit.errors import DependencyError, FfkitError, ProbeError
from ffkit.mediarun import ToolError, run_tool
from ffkit.reframe_path import CropShot, Reframe, path_document
from ffkit.reframe_track import (
    MIN_COVERAGE,
    Box,
    Detection,
    FitSettings,
    fit_shot,
    link_tracks,
    pick_track,
    seed_plan,
    series_of,
)
from ffkit.weights import WeightsCache, WeightsError, pinned_model, weights_dir

LOG = logging.getLogger(__name__)

# A height x width x 3 uint8 array; numpy is imported only when the command runs.
Frame: TypeAlias = Any
# An OpenCV object tracker.
Tracker: TypeAlias = Any

SAMPLE_FPS = 4.0
# Faces and people are looked for on a picture at most this long on its long side.
DETECT_SIDE = 1280
# HOG wants people of about 100 px or more, and is slow: it reads a smaller picture.
HOG_SIDE = 640
HOG_SCORE_MIN = 0.5
# The scene score ffmpeg's select filter needs to call a change a cut.
CUT_SCORE = 0.35
# A head is about this share of a standing person's box (HOG), and sits this far below its top.
BODY_HEAD_SHARE = 0.14
BODY_HEAD_DROP = 0.1
# The motion centre is read on pictures this wide, against the median picture of the shot.
MOTION_WIDTH = 160
MOTION_DELTA = 28
MOTION_AREA_MIN = 0.002
MOTION_AREA_MAX = 0.4
# A moving blob must cover this share of the small picture; the largest few per sample count.
BLOB_AREA_MIN = 0.0015
BLOBS_PER_SAMPLE = 4
# A head's energy is read in a box this many heads wide, from one head above to this many below.
HEAD_ENERGY_WIDTH = 3.0
HEAD_ENERGY_DROP = 5.0
YUNET_MODEL = "yunet-2023mar"
YUNET_SCORE_MIN = 0.8
FFPROBE_TIMEOUT_S = 60.0
PIP_NAMES = {"cv2": "opencv-contrib-python", "numpy": "numpy"}


def need(module: str, command: str) -> ModuleType:
    """Imports a package the named command needs, or stops it with the line that installs it."""
    import importlib

    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as error:
        if error.name != module:
            raise
        raise DependencyError(
            f"{module} is not installed, but ffkit {command} needs it; install it with: "
            f"{sys.executable} -m pip install {PIP_NAMES[module]} "
            "(a --user install is not seen: ffkit runs python3 -I)"
        ) from error


def yunet_model() -> Path | None:
    """The YuNet file when the cache holds the pinned one, else None; a wrong file is an error."""
    try:
        (look,) = WeightsCache(weights_dir()).look(pinned_model(YUNET_MODEL))
    except WeightsError as error:
        raise DependencyError(str(error)) from error
    if look.state == "absent":
        return None
    if look.state != "present":
        raise DependencyError(
            f"{look.path} is not the pinned YuNet file ({look.state}); remove it and fetch it again"
        )
    return look.path


@dataclass(frozen=True)
class VideoFacts:
    """The first video stream as shown: width and height after any rotation."""

    width: int
    height: int
    duration_s: float


def probe_video(path: Path) -> VideoFacts:
    if not path.is_file():
        raise ProbeError(f"the file is not there: {path}")
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-print_format", "json"]
    command += ["-show_streams", "-show_format", "-i", str(path)]
    try:
        done = run_tool(command, FFPROBE_TIMEOUT_S)
    except ToolError as error:
        raise ProbeError(f"ffprobe cannot read {path}: {error}") from error
    document = json.loads(done.stdout_text)
    streams = document.get("streams") or []
    if not streams:
        raise ProbeError(f"{path} holds no picture")
    stream = streams[0]
    width, height = int(stream["width"]), int(stream["height"])
    for side in stream.get("side_data_list") or []:
        if "rotation" in side and abs(int(float(side["rotation"]))) % 180 == 90:
            width, height = height, width
    rotate = (stream.get("tags") or {}).get("rotate")
    if rotate is not None and int(rotate) % 180 == 90 and not stream.get("side_data_list"):
        width, height = height, width
    duration = float(document.get("format", {}).get("duration") or stream.get("duration") or 0)
    return VideoFacts(width, height, duration)


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def analysis_size(width: int, height: int, side: int) -> tuple[int, int]:
    scale = min(1.0, side / max(width, height))
    return _even(width * scale), _even(height * scale)


class FrameReader:
    """Pictures at `fps` from `start` for `length` seconds, as BGR arrays of `size`, with their
    times in source seconds. One ffmpeg decodes them all; with `find_cuts` the same pass scores
    every frame for a scene change, and `cuts` holds the times once the pictures are read."""

    def __init__(
        self,
        path: Path,
        start: float,
        length: float,
        fps: float,
        size: tuple[int, int],
        find_cuts: bool = False,
    ) -> None:
        self._path, self._start, self._length, self._fps, self._size = (
            path,
            start,
            length,
            fps,
            size,
        )
        self._find_cuts = find_cuts
        self.cuts: list[float] = []

    def _command(self, ffmpeg: str) -> list[str]:
        width, height = self._size
        command = [ffmpeg, "-nostdin", "-hide_banner", "-v", "info" if self._find_cuts else "error"]
        command += ["-ss", f"{self._start:.3f}", "-t", f"{self._length:.3f}"]
        command += ["-i", str(self._path), "-an", "-sn"]
        sample = f"fps={self._fps:g},scale={width}:{height}:flags=area"
        if self._find_cuts:
            scene = f"scale=320:-2:flags=area,select='gt(scene,{CUT_SCORE})',showinfo"
            graph = f"[0:v]split=2[a][b];[a]{sample}[s];[b]{scene}[c]"
            command += ["-filter_complex", graph, "-map", "[s]", "-f", "rawvideo"]
            command += ["-pix_fmt", "bgr24", "-", "-map", "[c]", "-f", "null", "-"]
        else:
            command += ["-vf", sample, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        return command

    def frames(self) -> Iterator[tuple[float, Frame]]:
        np = need("numpy", "reframe")
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise FfkitError("ffmpeg is not on the PATH of this run")
        command = self._command(ffmpeg)
        LOG.debug("sampling: %s", " ".join(command))
        width, height = self._size
        size = width * height * 3
        # A file rather than a pipe: showinfo's lines would otherwise fill the pipe while the
        # pictures are being read.
        with tempfile.TemporaryFile() as log:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log) as proc:
                assert proc.stdout is not None
                index = 0
                while True:
                    data = proc.stdout.read(size)
                    if len(data) < size:
                        break
                    yield (
                        self._start + index / self._fps,
                        np.frombuffer(data, np.uint8).reshape(height, width, 3),
                    )
                    index += 1
                proc.stdout.close()
            log.seek(0)
            text = log.read().decode(errors="replace")
        if proc.returncode != 0:
            raise FfkitError(f"ffmpeg could not decode {self._path}: {text.strip()[-400:]}")
        if index == 0:
            raise FfkitError(f"no picture could be read from {self._path} at {self._start:.3f} s")
        if self._find_cuts:
            self.cuts = [self._start + float(m) for m in re.findall(r"pts_time:([0-9.]+)", text)]
            LOG.info("cuts: %d found by scene score %.2f", len(self.cuts), CUT_SCORE)


def read_scan_cuts(path: Path) -> list[float]:
    """The `cuts` of an `ffkit-scan/1` file."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FfkitError(f"scan file {path} cannot be read: {error}") from error
    cuts = document.get("cuts") if isinstance(document, dict) else None
    if (
        not isinstance(document, dict)
        or document.get("schema") != "ffkit-scan/1"
        or not isinstance(cuts, list)
        or not all(isinstance(each, int | float) and not isinstance(each, bool) for each in cuts)
    ):
        raise FfkitError(f"{path} is not an ffkit-scan/1 file with a list of cuts")
    return [float(each) for each in cuts]


class SubjectFinder:
    """Faces and people in one picture. YuNet needs its weights in the cache; without them the
    people detector and the motion centre carry on, and the run says so."""

    def __init__(self) -> None:
        self._cv2 = need("cv2", "reframe")
        cv2 = self._cv2
        model = yunet_model()
        self._yunet = None
        if model is None:
            LOG.warning(
                "YuNet weights are not in %s: faces are not looked for; "
                "`ffkit doctor weights --fetch yunet-2023mar` fetches them",
                weights_dir(),
            )
        else:
            self._yunet = cv2.FaceDetectorYN.create(
                str(model), "", (1, 1), YUNET_SCORE_MIN, 0.3, 500
            )
        self._hog = cv2.HOGDescriptor()
        self._hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self.counts = {"face": 0, "body": 0}

    @property
    def has_faces(self) -> bool:
        return self._yunet is not None

    def find_faces(self, picture: Frame, t: float, scale: float) -> list[Detection]:
        """Look for faces without guessing from standing people."""
        if self._yunet is None:
            return []
        height, width = picture.shape[:2]
        self._yunet.setInputSize((width, height))
        _, rows = self._yunet.detect(picture)
        found = []
        for row in rows if rows is not None else []:
            x, y, w, h = (float(v) for v in row[:4])
            found.append(Detection(t, (x + w / 2) * scale, (y + h / 2) * scale, h * scale, "face"))
        return found

    def find(self, picture: Frame, t: float, scale: float) -> list[Detection]:
        """Heads in `picture` at time `t`; `scale` maps its pixels to source pixels."""
        cv2 = self._cv2
        height, width = picture.shape[:2]
        found = self.find_faces(picture, t, scale)
        if not found:
            shrink = min(1.0, HOG_SIDE / max(width, height))
            small = cv2.resize(picture, None, fx=shrink, fy=shrink) if shrink < 1 else picture
            boxes, weights = self._hog.detectMultiScale(
                small, winStride=(8, 8), padding=(8, 8), scale=1.05
            )
            factor = scale / shrink
            for (x, y, w, h), weight in zip(boxes, weights, strict=False):
                if float(weight) >= HOG_SCORE_MIN:
                    found.append(
                        Detection(
                            t,
                            (x + w / 2) * factor,
                            (y + BODY_HEAD_DROP * h) * factor,
                            BODY_HEAD_SHARE * h * factor,
                            "body",
                        )
                    )
        for each in found:
            self.counts[each.kind] += 1
        return found


class ShotMotion:
    """Where the pictures of one shot move, read on small grey copies of them. For a still camera:
    a sample's difference from both neighbours is the subject where it is now, and the median
    picture stands in when a slow one overlaps its neighbours. Where most of the picture changes
    (the camera moved, or the light) nothing is reported."""

    def __init__(self, pictures: Sequence[Frame], times: Sequence[float], scale: float) -> None:
        cv2, np = need("cv2", "reframe"), need("numpy", "reframe")
        self._cv2, self._np = cv2, np
        self._times = list(times)
        height, width = pictures[0].shape[:2]
        self._small = (MOTION_WIDTH, max(2, round(MOTION_WIDTH * height / width)))
        self._factor = width / self._small[0] * scale
        self._grey = np.stack(
            [
                cv2.GaussianBlur(
                    cv2.resize(
                        cv2.cvtColor(p, cv2.COLOR_BGR2GRAY),
                        self._small,
                        interpolation=cv2.INTER_AREA,
                    ),
                    (5, 5),
                    0,
                )
                for p in pictures
            ]
        ).astype(np.int16)
        self._background = np.median(self._grey, axis=0).astype(np.int16)
        self._masks = [self._mask(index) for index in range(len(pictures))]

    def _mask(self, index: int) -> Frame:
        """The mask of the subject at a sample, or None when nothing or too much moved."""
        np, grey = self._np, self._grey
        picture = grey[index]
        mask = np.abs(picture - self._background) > MOTION_DELTA
        near = [grey[other] for other in (index - 1, index + 1) if 0 <= other < len(grey)]
        if near:
            moved = np.logical_and.reduce([np.abs(picture - each) > MOTION_DELTA for each in near])
            if float(moved.mean()) >= MOTION_AREA_MIN:
                mask = moved
        share = float(mask.mean())
        return mask if MOTION_AREA_MIN <= share <= MOTION_AREA_MAX else None

    def _changed(self, index: int) -> Frame:
        """What changed since the sample before (or after, for the first): the energy of a move."""
        other = index - 1 if index > 0 else min(1, len(self._grey) - 1)
        return self._np.abs(self._grey[index] - self._grey[other]) > MOTION_DELTA

    def centres(self) -> list[Detection | None]:
        """One centre of motion per sample, None where there is none."""
        found: list[Detection | None] = []
        for index, mask in enumerate(self._masks):
            if mask is None:
                found.append(None)
                continue
            ys, xs = self._np.nonzero(mask)
            tall = float(ys.max() - ys.min() + 1)
            found.append(
                Detection(
                    self._times[index],
                    float(xs.mean()) * self._factor,
                    float(ys.mean()) * self._factor,
                    0.2 * tall * self._factor,
                    "motion",
                )
            )
        return found

    def blobs(self, index: int) -> list[Detection]:
        """The moving blobs of a sample, the largest few, each with the change inside its box."""
        mask = self._masks[index]
        if mask is None:
            return []
        cv2, np = self._cv2, self._np
        grown = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8))
        count, _, stats, centroids = cv2.connectedComponentsWithStats(grown)
        area_min = BLOB_AREA_MIN * grown.size
        order = sorted(range(1, count), key=lambda n: -int(stats[n, cv2.CC_STAT_AREA]))
        changed = self._changed(index)
        found = []
        for number in order[:BLOBS_PER_SAMPLE]:
            x, y, w, h, area = (int(stats[number, k]) for k in range(5))
            if area < area_min:
                break
            found.append(
                Detection(
                    self._times[index],
                    float(centroids[number][0]) * self._factor,
                    float(centroids[number][1]) * self._factor,
                    0.2 * h * self._factor,
                    "blob",
                    float(changed[y : y + h, x : x + w].sum()),
                )
            )
        return found

    def energy_around(self, index: int, head: Detection) -> float:
        """The change in the torso-sized box under and round a head."""
        wide = HEAD_ENERGY_WIDTH * head.head_h / self._factor / 2
        left, right = head.x / self._factor - wide, head.x / self._factor + wide
        top = (head.y - head.head_h) / self._factor
        bottom = (head.y + HEAD_ENERGY_DROP * head.head_h) / self._factor
        height, width = self._grey.shape[1:]
        x0, x1 = max(0, round(left)), min(width, round(right))
        y0, y1 = max(0, round(top)), min(height, round(bottom))
        if x1 <= x0 or y1 <= y0:
            return 0.0
        return float(self._changed(index)[y0:y1, x0:x1].sum())


def make_tracker(cv2: ModuleType) -> Tracker:
    """A CSRT tracker, or KCF where this OpenCV has no CSRT."""
    for name in ("TrackerCSRT_create", "TrackerKCF_create"):
        if hasattr(cv2, name):
            LOG.debug("object tracker: %s", name)
            return getattr(cv2, name)()
    raise DependencyError(
        "this OpenCV has neither TrackerCSRT nor TrackerKCF, which --box needs; install "
        f"{sys.executable} -m pip install opencv-contrib-python"
    )


class BoxFollower:
    """Follows boxes drawn by hand: from each, forward to the next box or the end of the shot, and
    the first one also backward to its start. A head or blob found inside the tracked box pulls the
    point halfway toward it; a lost tracker is logged and the last good box stands, and is tried
    again on the next picture."""

    # Tried again on the last good box, the tracker locks onto the background there and reports
    # success: an 80 px patch at 150 px a sample was never found again (2026-11-19).
    STUCK_SHARE = 0.25

    def __init__(self, scale: float) -> None:
        self._cv2 = need("cv2", "reframe")
        self._scale = scale

    def follow(self, samples: Sequence[_Sample], boxes: Sequence[Box]) -> list[Detection]:
        times = [s.t for s in samples]
        plan = seed_plan(times, [b.t for b in boxes])
        out: dict[int, Detection] = {}
        for number in sorted({seed for seed, _ in plan}):
            sat = next(sample for seed, sample in plan if seed == number)
            mine = [i for i, (seed, _) in enumerate(plan) if seed == number]
            forward = [i for i in mine if i >= sat]
            backward = [i for i in reversed(mine) if i < sat]
            out.update(self._run(samples, boxes[number], sat, forward))
            out.update(self._run(samples, boxes[number], sat, backward))
        return [out[i] for i in sorted(out)]

    def _run(
        self, samples: Sequence[_Sample], box: Box, sat: int, indices: Sequence[int]
    ) -> dict[int, Detection]:
        if not indices:
            return {}
        mine = [box.x / self._scale, box.y / self._scale, box.w / self._scale, box.h / self._scale]
        good = tuple(round(v) for v in mine)
        tracker = make_tracker(self._cv2)
        tracker.init(samples[sat].picture, good)
        out: dict[int, Detection] = {}
        lost: tuple[int, tuple[int, ...]] | None = None
        for index in indices:
            if index == sat:
                found = good
            else:
                ok, rect = tracker.update(samples[index].picture)
                if ok:
                    found = tuple(round(v) for v in rect)
                    good = found
                else:
                    LOG.warning(
                        "tracker lost the box at %.2f s: the last good one stands", samples[index].t
                    )
                    found = good
                    tracker = make_tracker(self._cv2)
                    tracker.init(samples[index].picture, good)
                    lost = lost or (index, good)
                if lost is not None and self._moved_off(lost[1], found):
                    lost = None
            out[index] = self._detection(samples[index], found)
        if lost is not None and lost[0] != indices[-1]:
            LOG.warning(
                "the box was not found again after it was lost at %.2f s: it stays where it was "
                "up to %.2f s, so the window holds still; draw another box after the loss or "
                "raise --fps",
                samples[lost[0]].t,
                samples[indices[-1]].t,
            )
        return out

    def _moved_off(self, where: tuple[int, ...], rect: tuple[int, ...]) -> bool:
        """Whether a box left the place the tracker lost it by more than a quarter of its width."""
        return math.hypot(rect[0] - where[0], rect[1] - where[1]) > self.STUCK_SHARE * where[2]

    def _detection(self, sample: _Sample, rect: tuple[int, ...]) -> Detection:
        x, y, w, h = (v * self._scale for v in rect)
        centre = (x + w / 2, y + h / 2)
        near = [
            d
            for d in sample.heads
            if abs(d.x - centre[0]) <= 0.75 * w and abs(d.y - centre[1]) <= 0.75 * h
        ]
        if near:
            pull = min(near, key=lambda d: math.hypot(d.x - centre[0], d.y - centre[1]))
            centre = ((centre[0] + pull.x) / 2, (centre[1] + pull.y) / 2)
        return Detection(sample.t, centre[0], centre[1], 0.2 * h, "box")


@dataclass(frozen=True)
class RunStats:
    """What an analysis did: pictures read, shots found, heads seen, and the wall time."""

    samples: int
    shots: int
    faces: int
    bodies: int
    yunet: bool
    seconds: float

    @property
    def per_second(self) -> float:
        return self.samples / max(self.seconds, 1e-9)


@dataclass
class _Sample:
    t: float
    picture: Frame
    heads: list[Detection]


class Reframer:
    """Analyses one video and builds its crop path."""

    def __init__(
        self,
        settings: FitSettings,
        subject: str = "auto",
        fps: float = SAMPLE_FPS,
        boxes: Sequence[Box] = (),
    ) -> None:
        if fps <= 0:
            raise ValueError(f"the sampling rate must be positive, got {fps}")
        self._settings = settings
        self._subject = subject
        self._fps = fps
        self._boxes = sorted(boxes, key=lambda b: b.t)

    def analyse(
        self,
        video: Path,
        start: float,
        end: float | None,
        cuts: Sequence[float] | None = None,
    ) -> tuple[dict[str, object], RunStats]:
        """The crop path document and a few facts about the run (samples, detectors, seconds)."""
        began = time.monotonic()
        facts = probe_video(video)
        stop = facts.duration_s if end is None else min(end, facts.duration_s)
        if not 0 <= start < stop:
            raise FfkitError(f"the range {start:g} to {stop:g} s lies outside {video.name}")
        source = (facts.width, facts.height)
        size = analysis_size(*source, DETECT_SIDE)
        scale = facts.width / size[0]
        finder = SubjectFinder()
        reader = FrameReader(video, start, stop - start, self._fps, size, find_cuts=cuts is None)
        samples = [
            _Sample(t, picture, finder.find(picture, t, scale)) for t, picture in reader.frames()
        ]
        if cuts is None:
            cuts = reader.cuts
        inside = sorted({c for c in cuts if start + 1 / self._fps < c < stop - 1 / self._fps})
        bounds = [start, *inside, stop]
        shots = []
        shot_facts = []
        for low, high in itertools.pairwise(bounds):
            in_shot = [s for s in samples if low <= s.t < high] or [
                min(samples, key=lambda s: abs(s.t - (low + high) / 2))
            ]
            crop, used = self._shot(source, scale, in_shot, (low, high))
            LOG.info("shot %.2f-%.2f s tracked by %s", low, high, used)
            shots.append(crop)
            shot_facts.append(used)
        reframe = Reframe(tuple(shots), source)
        aspect = f"{self._settings.aspect[0]}:{self._settings.aspect[1]}"
        document = path_document(
            reframe,
            video.name,
            aspect,
            {
                "range": [round(start, 3), round(stop, 3)],
                "subject": self._subject,
                "tracked_by": shot_facts,
            },
        )
        stats = RunStats(
            len(samples),
            len(shots),
            finder.counts["face"],
            finder.counts["body"],
            finder.has_faces,
            time.monotonic() - began,
        )
        LOG.info("reframe: %s", stats)
        return document, stats

    def _shot(
        self,
        source: tuple[int, int],
        scale: float,
        samples: list[_Sample],
        span: tuple[float, float],
    ) -> tuple[CropShot, str]:
        """The path of one shot and what tracked it: boxes, action, heads, motion or nothing."""
        mine = [b for b in self._boxes if span[0] <= b.t < span[1]]
        if mine:
            track = BoxFollower(scale).follow(samples, mine)
            return self._fit(source, track, None, span, 0.5), "box"
        heads = pick_track(
            link_tracks([s.heads for s in samples], 0.25 * min(source)),
            "auto" if self._subject == "action" else self._subject,
        )
        covered = heads is not None and len(heads) >= MIN_COVERAGE * len(samples)
        motion = None
        if self._subject == "action" or not covered:
            motion = ShotMotion([s.picture for s in samples], [s.t for s in samples], scale)
        if self._subject == "action":
            assert motion is not None
            found = self._busiest(source, samples, motion)
            if found is not None:
                anchor = 0.5 if found[0].kind == "blob" else 1 / 3
                return self._fit(source, found, None, span, anchor), "action"
        if heads is not None and covered:
            return self._fit(source, heads, _head_height(heads), span, 1 / 3), "heads"
        assert motion is not None
        moves = [m for m in motion.centres() if m]
        if moves:
            return self._fit(source, moves, None, span, 0.5), "motion"
        if heads is not None:
            return self._fit(source, heads, _head_height(heads), span, 1 / 3), "heads, sparse"
        return self._fit(source, [], None, span, 1 / 3), "none"

    @staticmethod
    def _busiest(
        source: tuple[int, int], samples: list[_Sample], motion: ShotMotion
    ) -> list[Detection] | None:
        """The track of heads or moving blobs with the most change around it over the shot."""
        gate = 0.25 * min(source)
        heads = [
            [replace(head, energy=motion.energy_around(index, head)) for head in sample.heads]
            for index, sample in enumerate(samples)
        ]
        blobs = [motion.blobs(index) for index in range(len(samples))]
        candidates = link_tracks(heads, gate) + link_tracks(blobs, gate)
        track = pick_track(candidates, "action")
        if track is None or sum(each.energy for each in track) <= 0:
            return None
        LOG.info(
            "action: %d candidate track(s), the busiest of %s with energy %.0f",
            len(candidates),
            track[0].kind,
            sum(each.energy for each in track),
        )
        return list(track)

    def _fit(
        self,
        source: tuple[int, int],
        track: Sequence[Detection],
        head_h: float | None,
        span: tuple[float, float],
        anchor_y: float,
    ) -> CropShot:
        return fit_shot(source, series_of(track), head_h, span, self._settings, anchor_y)


def _head_height(track: Sequence[Detection]) -> float:
    return float(sorted(each.head_h for each in track)[len(track) // 2])


def write_new(path: Path, document: dict[str, object]) -> None:
    """Writes the JSON to a path that does not exist yet; an existing file is never replaced."""
    try:
        with open(path, "x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=1)
            handle.write("\n")
    except FileExistsError:
        raise FfkitError(f"{path} exists; ffkit never overwrites a file") from None
