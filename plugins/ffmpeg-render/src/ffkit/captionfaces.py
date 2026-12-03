"""`ffkit verify` on a bound manifest: a burned caption that lies over a face in the render."""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ffkit.errors import DependencyError, FfkitError
from ffkit.manifestcaptions import CaptionBand
from ffkit.mediarun import ToolError, run_tool
from ffkit.reframe import Frame, SubjectFinder, analysis_size, need
from ffkit.reframe_track import Detection
from ffkit.verify import Finding, Level

LOG = logging.getLogger(__name__)

# Faces are looked for in a frame this many pixels on its long side, as reframe does.
DETECT_SIDE = 1280
GRAB_TIMEOUT_S = 60.0


class FaceFinder(Protocol):
    @property
    def has_faces(self) -> bool: ...

    def find_faces(self, picture: Frame, t: float, scale: float) -> list[Detection]: ...


# Takes the frame of a video at a time, scaled to a width and height, as a picture to search.
FrameGrab = Callable[[Path, float, tuple[int, int]], Frame]


@dataclass(frozen=True)
class FaceTools:
    finder: FaceFinder
    grab: FrameGrab


def faces_under(
    video: Path, size: tuple[int, int], bands: Sequence[CaptionBand], tools: FaceTools
) -> list[Finding]:
    """A warning for each caption that covers a face in the frame at its middle second."""
    if not tools.finder.has_faces:
        raise FfkitError("no face detector: the YuNet weights are not in the cache")
    picture_size = analysis_size(*size, DETECT_SIDE)
    found = []
    for band in bands:
        moment = (band.start_s + band.end_s) / 2
        picture = tools.grab(video, moment, picture_size)
        faces = [
            face for face in tools.finder.find_faces(picture, moment, 1.0) if face.kind == "face"
        ]
        for face in faces:
            top = (face.y - face.head_h / 2) / picture_size[1]
            bottom = (face.y + face.head_h / 2) / picture_size[1]
            if top < band.bottom and bottom > band.top:
                LOG.info("caption %s lies over a face at %.2f s", band.cue_id, moment)
                found.append(_over_face(band, moment))
                break
    return found


def _over_face(band: CaptionBand, moment: float) -> Finding:
    return Finding(
        Level.WARN,
        "caption_over_face",
        f"caption {band.cue_id} lies over a face at {moment:.2f} s in shot {band.shot_id}; "
        "move it with --caption-places (references/side-files.md)",
        {"cue_id": band.cue_id, "shot_id": band.shot_id, "at_s": round(moment, 2)},
    )


def _grab(video: Path, moment: float, size: tuple[int, int]) -> Frame:
    np = need("numpy", "verify")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FfkitError("ffmpeg is not on the PATH of this run")
    width, height = size
    command = [
        *(ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-ss", f"{moment:.3f}"),
        *("-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:{height}"),
        *("-f", "rawvideo", "-pix_fmt", "bgr24", "-"),
    ]
    try:
        data = run_tool(command, GRAB_TIMEOUT_S).stdout
    except ToolError as error:
        raise FfkitError(f"ffmpeg cannot take {video.name} at {moment:.2f} s: {error}") from error
    if len(data) != width * height * 3:
        raise FfkitError(f"{video.name} gave no picture at {moment:.2f} s")
    return np.frombuffer(data, np.uint8).reshape(height, width, 3)


def caption_face_findings(
    video: Path, size: tuple[int, int], bands: Sequence[CaptionBand]
) -> list[Finding]:
    """The real check, or one note saying why faces were not looked for."""
    if not bands:
        return []
    try:
        finder = SubjectFinder()
    except DependencyError as error:
        return [_not_checked(str(error))]
    if not finder.has_faces:
        return [_not_checked("the YuNet weights are not in the cache")]
    return faces_under(video, size, bands, FaceTools(finder, _grab))


def _not_checked(why: str) -> Finding:
    return Finding(
        Level.INFO,
        "caption_faces_unchecked",
        f"captions were not checked against faces: {why}; "
        "`ffkit doctor weights --fetch yunet-2023mar` fetches the face weights",
    )
