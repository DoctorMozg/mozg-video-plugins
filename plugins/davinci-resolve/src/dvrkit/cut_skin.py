"""Skin colour across the cuts of a bound manifest, read in the takes before any conform: at each
cut inside a scene and each continuity_from joint, the skin hue angle and chroma of each face in
the last half second of the first shot's window against the first half second of the next.
Report only: the limits are measured on one film, UNTESTED beyond it."""

from __future__ import annotations

import argparse
import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path, PurePath
from typing import Literal, Protocol, TextIO, cast

import numpy as np

from dvrkit.cli import EXIT_FAILED, refuse
from dvrkit.cli_io import MAX_JSON_BYTES, json_text, read_bounded_text, write_new_text
from dvrkit.conform_manifest import Shot, read_manifest
from dvrkit.cut_frames import FrameSource, analysis_size
from dvrkit.errors import ResolveError
from dvrkit.faces import FaceBox, FaceDetector
from dvrkit.manifest import CheckReport, ManifestChecker
from dvrkit.manifest_checks import media_path
from dvrkit.master_frames import Rgb, Shape
from dvrkit.picture_metrics import lab
from dvrkit.probe import MediaFacts as FileFacts
from dvrkit.strict_json import loads_strict

LOG = logging.getLogger(__name__)

WINDOW_S = 0.5
# Frames read in each half second, spread over it; a starting value (UNTESTED).
SAMPLES = 5
# Faces are found on a picture at most this long on its long side.
DETECT_SIDE = 1280
# A turn of the skin hue angle beyond this between the two sides is reported. On one film
# (2026-11-05) every steady skin of a judged face turned 7.4 degrees or less.
HUE_LIMIT_DEG = 8.0
# Under this chroma the hue of a skin is noise: on that film four real changes were skin going grey
# or colouring up (24 to 5, 20 to 2, 0 to 22, 0 to 12), and every steady skin read 10 or more.
CHROMA_MIN = 8.0
# On a narrower face, in pixels of the picture read, the band is too small for its hue: on that
# film all five false turns were on faces of 49 px or less. Its chroma still counts: no narrow face
# there crossed CHROMA_MIN without a real change. All three limits UNTESTED beyond that film.
MIN_FACE_PX = 50.0
# The skin is read between the eyes and the mouth, in this share of the drop from one to the other.
BAND = (0.2, 0.8)

JointKind = Literal["cut", "continuity"]
Verdict = Literal["ok", "turn", "chroma", "cannot_tell"]


class Prober(Protocol):
    def probe(self, path: Path) -> FileFacts: ...


@dataclass(frozen=True)
class Skin:
    """The median skin colour of one face over a window: Lab a* and b*, hue angle and chroma; and
    the face's mean width in pixels of the picture read."""

    a: float
    b: float
    width_px: float

    @property
    def hue(self) -> float:
        return math.degrees(math.atan2(self.b, self.a)) % 360

    @property
    def chroma(self) -> float:
        return math.hypot(self.a, self.b)


def skin_of(picture: Rgb, face: FaceBox) -> tuple[float, float] | None:
    """The median a* and b* of the band between the eyes and the mouth corners; None when the
    band holds no pixel of the picture."""
    (right_eye, left_eye, _, right_mouth, left_mouth) = face.points
    eyes_y = (right_eye[1] + left_eye[1]) / 2
    drop = (right_mouth[1] + left_mouth[1]) / 2 - eyes_y
    left, right = sorted((right_eye[0], left_eye[0]))
    height, width = picture.shape[:2]
    top = max(0, round(eyes_y + BAND[0] * drop))
    bottom = min(height, round(eyes_y + BAND[1] * drop))
    x0, x1 = max(0, round(left)), min(width, round(right))
    if bottom <= top or x1 <= x0:
        return None
    values = lab(np.ascontiguousarray(picture[top:bottom, x0:x1]))
    return float(np.median(values[:, 1])), float(np.median(values[:, 2]))


def window_skin(pictures: Iterable[Rgb], detector: FaceDetector) -> tuple[list[Skin], str | None]:
    """The skin of each face, left to right, over the frames that show the most common number of
    faces; a text says why none can be read."""
    seen: list[list[tuple[float, float, float]]] = []
    for picture in pictures:
        # The detector reads OpenCV's BGR; the frames come as RGB.
        found = sorted(detector.detect(np.ascontiguousarray(picture[:, :, ::-1])), key=_centre)
        skins = [(skin_of(picture, face), face.width) for face in found]
        seen.append([(*skin, width) for skin, width in skins if skin is not None])
    counts = Counter(len(skins) for skins in seen)
    # Ties go to more faces: a face lost in one frame is likelier than one that appears.
    faces = max(counts, key=lambda many: (counts[many], many), default=0)
    if faces == 0:
        return [], "no face"
    kept = [skins for skins in seen if len(skins) == faces]
    return [
        Skin(*(float(np.mean([skins[index][part] for skins in kept])) for part in range(3)))
        for index in range(faces)
    ], None


def _centre(face: FaceBox) -> float:
    return face.x + face.width / 2


def hue_turn(before: Skin, after: Skin) -> float:
    """The signed turn of the hue angle from one side to the other, -180 to 180 degrees."""
    return (after.hue - before.hue + 180) % 360 - 180


@dataclass(frozen=True)
class FaceRow:
    face: int
    before: Skin
    after: Skin

    @property
    def turn(self) -> float:
        return hue_turn(self.before, self.after)

    @property
    def width_px(self) -> float:
        return min(self.before.width_px, self.after.width_px)

    @property
    def hue_judged(self) -> bool:
        chroma = min(self.before.chroma, self.after.chroma)
        return chroma >= CHROMA_MIN and self.width_px >= MIN_FACE_PX

    @property
    def verdict(self) -> Verdict:
        """A skin that goes grey or colours up is a chroma change and two grey sides are ok, at any
        width; the hue of a face too narrow cannot tell."""
        grey = (self.before.chroma < CHROMA_MIN, self.after.chroma < CHROMA_MIN)
        if any(grey):
            return "ok" if all(grey) else "chroma"
        if self.width_px < MIN_FACE_PX:
            return "cannot_tell"
        return "turn" if abs(self.turn) > HUE_LIMIT_DEG else "ok"


@dataclass(frozen=True)
class SkinRow:
    """One cut or joint: its verdict, the faces it paired, or why it cannot tell."""

    kind: JointKind
    before: str
    after: str
    verdict: Verdict
    faces: tuple[FaceRow, ...] = ()
    reason: str | None = None

    @property
    def name(self) -> str:
        if self.kind == "continuity":
            return f"joint {self.after} continues from {self.before}"
        return f"cut {self.before} to {self.after}"


def judge(
    kind: JointKind, before: Shot, after: Shot, sides: tuple[list[Skin], list[Skin]]
) -> SkinRow:
    """Pairs the faces left to right; a different count cannot be paired."""
    first, second = sides
    if len(first) != len(second):
        why = (
            f"the end of {before.shot_id} shows {len(first)} face(s) and the start of "
            f"{after.shot_id} {len(second)}"
        )
        return SkinRow(kind, before.shot_id, after.shot_id, "cannot_tell", reason=why)
    rows = tuple(
        FaceRow(n + 1, one, other) for n, (one, other) in enumerate(zip(first, second, strict=True))
    )
    found = {row.verdict for row in rows}
    for verdict in ("turn", "chroma"):
        if verdict in found:
            return SkinRow(kind, before.shot_id, after.shot_id, verdict, rows)
    narrow = next((row for row in rows if row.verdict == "cannot_tell"), None)
    if narrow is None:
        return SkinRow(kind, before.shot_id, after.shot_id, "ok", rows)
    end, shot = (
        ("end", before) if narrow.before.width_px <= narrow.after.width_px else ("start", after)
    )
    why = (
        f"face {narrow.face} at the {end} of {shot.shot_id} is {narrow.width_px:.1f} px wide, "
        f"under {MIN_FACE_PX:g} px: its hue is not judged"
    )
    return SkinRow(kind, before.shot_id, after.shot_id, "cannot_tell", rows, why)


def _rate(facts: FileFacts) -> float | None:
    video = facts.video
    rate = None if video is None else (video.avg_frame_rate or video.r_frame_rate)
    return None if rate is None else rate.value


class SkinCheck:
    """Reads the skin at the cuts and joints of one checked manifest, in the bound takes."""

    def __init__(
        self,
        document: Mapping[str, object],
        base: Path,
        prober: Prober,
        reader: FrameSource,
        detector: FaceDetector,
    ) -> None:
        self._document = document
        self._base = base
        self._prober = prober
        self._reader = reader
        self._detector = detector
        self._view = read_manifest(document)
        self._shots = {shot.shot_id: shot for shot in self._view.shots}

    def rows(self) -> list[SkinRow]:
        return [self._row(kind, before, after) for kind, before, after in self._joints()]

    def _joints(self) -> list[tuple[JointKind, Shot, Shot]]:
        line = self._view.main_line
        pairs: list[tuple[JointKind, Shot, Shot]] = [
            ("cut", before, after)
            for before, after in pairwise(line)
            if before.scene_id == after.scene_id
        ]
        entries = cast("list[Mapping[str, object]]", self._document.get("shots", []))
        for shot in self._view.shots:
            source = entries[shot.index].get("continuity_from")
            # The checks refuse a reference to no shot or to an insert, so this one exists.
            if isinstance(source, str) and not any(
                p[1].shot_id == source and p[2] is shot for p in pairs
            ):
                pairs.append(("continuity", self._shots[source], shot))
        return pairs

    def _row(self, kind: JointKind, before: Shot, after: Shot) -> SkinRow:
        sides: list[list[Skin]] = []
        for shot, tail in ((before, True), (after, False)):
            try:
                skins = self._side(shot, tail)
            except (ResolveError, OSError) as error:
                # One take that cannot be read leaves the other joints to be read.
                LOG.warning("skin of %s not read: %s", shot.shot_id, error)
                skins = str(error) or type(error).__name__
            if isinstance(skins, str):
                end = "end" if tail else "start"
                why = f"the {end} of {shot.shot_id}: {skins}"
                return SkinRow(kind, before.shot_id, after.shot_id, "cannot_tell", reason=why)
            sides.append(skins)
        return judge(kind, before, after, (sides[0], sides[1]))

    def _file(self, shot: Shot) -> str | None:
        if shot.file is not None:
            return shot.file
        source = self._shots.get(shot.take_from or "")
        return None if source is None else source.file

    def _side(self, shot: Shot, tail: bool) -> list[Skin] | str:
        """The skins of one side, or why there are none."""
        file = self._file(shot)
        if shot.status != "ok" or file is None:
            return "it has no bound take"
        path = media_path(self._document, self._base, file)
        facts = self._prober.probe(path)
        rate = _rate(facts)
        video = facts.video
        if rate is None or video is None or not video.width or not video.height:
            return f"{PurePath(file).name} states no picture rate or size"
        numbers = _window_frames(shot, rate, tail)
        if not numbers:
            return "its window holds no frame"
        width, height = analysis_size(video.width, video.height, DETECT_SIDE)
        shape = Shape(width, height, f"scale={width}:{height}:flags=area")
        with self._reader.frames(path, shape, numbers) as frames:
            skins, why = window_skin((picture for _, picture in frames), self._detector)
        return skins if why is None else why


def _window_frames(shot: Shot, rate: float, tail: bool) -> list[int]:
    """Up to SAMPLES frames spread over the half second at the end or start of the window."""
    if shot.source_frames is not None:
        start, end = shot.source_frames
    else:
        seconds = shot.source_seconds or (0.0, shot.planned_s)
        start, end = round(seconds[0] * rate), round(seconds[1] * rate)
    span = max(1, round(WINDOW_S * rate))
    low, high = (max(start, end - span), end) if tail else (start, min(end, start + span))
    if high <= low:
        return []
    step = (high - low) / SAMPLES
    return sorted({low + int(step * n) for n in range(SAMPLES)} & set(range(low, high)))


def _face_text(face: FaceRow) -> str:
    chroma = f"chroma {face.before.chroma:.1f} to {face.after.chroma:.1f}"
    if min(face.before.chroma, face.after.chroma) < CHROMA_MIN:
        return f"face {face.face} {chroma}, hue not judged under chroma {CHROMA_MIN:g}"
    if not face.hue_judged:
        narrow = f"{face.width_px:.1f} px wide, under {MIN_FACE_PX:g} px"
        return f"face {face.face} {chroma}, hue not judged: {narrow}"
    hue = f"hue {face.before.hue:.1f} to {face.after.hue:.1f} ({face.turn:+.1f}°)"
    return f"face {face.face} {hue}, {chroma}"


def row_line(row: SkinRow) -> str:
    if row.verdict == "cannot_tell":
        return f"{row.name}: cannot tell: {row.reason}"
    faces = "; ".join(_face_text(face) for face in row.faces)
    found = {face.verdict for face in row.faces}
    marks = [
        mark
        for code, mark in (
            ("turn", f"skin hue turns over {HUE_LIMIT_DEG:g}°"),
            ("chroma", f"skin chroma crosses {CHROMA_MIN:g}"),
        )
        if code in found
    ]
    return f"{row.name}: {faces}: {' and '.join(marks) or 'ok'}"


def rows_document(manifest_id: str, rows: Sequence[SkinRow]) -> dict[str, object]:
    def face(row: FaceRow) -> dict[str, object]:
        sides = {
            name: {"hue_deg": skin.hue, "chroma": skin.chroma, **asdict(skin)}
            for name, skin in (("before", row.before), ("after", row.after))
        }
        return {"face": row.face, **sides, "hue_turn_deg": row.turn, "verdict": row.verdict}

    return {
        "manifest_id": manifest_id,
        "hue_limit_deg": HUE_LIMIT_DEG,
        "chroma_min": CHROMA_MIN,
        "min_face_px": MIN_FACE_PX,
        "untested": "the three limits are measured on one film; the skin band and the samples "
        "are starting values",
        "joints": [
            {
                "kind": row.kind,
                "before": row.before,
                "after": row.after,
                "verdict": row.verdict,
                "reason": row.reason,
                "faces": [face(one) for one in row.faces],
            }
            for row in rows
        ],
    }


def _first_failure(report: CheckReport) -> str:
    failure = next(finding for finding in report.findings if finding.level == "fail")
    return f"{failure.code} at {failure.path or '/'}: {failure.message}"


Parts = Callable[[], tuple[Prober, FrameSource, FaceDetector]]


def system_parts() -> tuple[Prober, FrameSource, FaceDetector]:
    """ffprobe, the ffmpeg frame reader and YuNet from the weights cache."""
    # Imported here, so that the other commands run without numpy and OpenCV.
    from dvrkit.faces import YuNetDetector
    from dvrkit.master_frames import FfmpegFrames
    from dvrkit.probe import MediaProber

    return MediaProber(), FfmpegFrames(), YuNetDetector.cached()


def execute_skin(
    args: argparse.Namespace, out: TextIO, err: TextIO, prog: str, parts: Parts = system_parts
) -> int:
    """Reads the rows and prints one line each; `err` gets the reason when it could not run."""
    try:
        checker = ManifestChecker.bundled()
        text = read_bounded_text(args.bound, "the manifest", MAX_JSON_BYTES)
        report = checker.check_text(text)
        if report.failed:
            raise ValueError(
                f"the manifest {args.bound} fails its checks, so its skin is not read: "
                f"{_first_failure(report)}"
            )
        document = checker.lifted(cast("Mapping[str, object]", loads_strict(text)))
        prober, reader, detector = parts()
        rows = SkinCheck(document, args.bound.parent, prober, reader, detector).rows()
    except (ResolveError, ValueError, OSError) as error:
        return refuse(prog, err, error)
    turned = sum(row.verdict == "turn" for row in rows)
    greyed = sum(row.verdict == "chroma" for row in rows)
    unread = sum(row.verdict == "cannot_tell" for row in rows)
    summary = f"{len(rows)} joint(s): {turned} turn, {greyed} chroma, {unread} cannot tell"
    LOG.info(summary)
    out.write("\n".join([*(row_line(row) for row in rows), summary]) + "\n")
    if args.out is None:
        return 0
    try:
        write_new_text(args.out, json_text(rows_document(str(document["manifest_id"]), rows)))
    except (ResolveError, OSError) as error:
        err.write(f"{prog}: {args.out} was not written: {error}\n")
        return EXIT_FAILED
    return 0
