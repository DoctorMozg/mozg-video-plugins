"""The cuts that were delivered, and which upload targets they call for."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pubkit.contract_schema import bundled_contract, pinned_version, version_problem
from pubkit.errors import PubError
from pubkit.listing_model import Target
from pubkit.media_probe import ProbeUnavailable, UnreadableMedia
from pubkit.strict_json import StrictJsonError, read_json_file
from pubkit.video_probe import ffprobe_video

LOG = logging.getLogger(__name__)

# UNTESTED: YouTube's published length of a Short at the time of writing (vendor documentation).
SHORT_LIMIT_S: Final = 180.0
DELIVERY_FOLDER: Final = "delivery"
VIDEO_SUFFIX: Final = ".mp4"
MANIFEST_CONTRACT: Final = "assembly-manifest"
# A shot with one of these has a take on the timeline; any other leaves a gap or is skipped.
_PLACED: Final = frozenset({"ok", "stale"})
_SHOWN_BREAKS: Final = 3


class CutError(PubError):
    """A delivered cut cannot be measured; the message names the file."""


@dataclass(frozen=True)
class SceneStart:
    scene_id: str
    start_s: float


@dataclass(frozen=True)
class CutShape:
    """One delivered cut: its picture size, its length and, when a bound manifest gave it, where
    each scene starts."""

    name: str
    width: int
    height: int
    duration_s: float
    scenes: tuple[SceneStart, ...] = ()

    @property
    def vertical(self) -> bool:
        return self.height > self.width

    @property
    def landscape(self) -> bool:
        return self.width > self.height

    @property
    def longer_than_a_short(self) -> bool:
        return self.duration_s > SHORT_LIMIT_S


def calling_cuts(target: Target, cuts: Sequence[CutShape]) -> tuple[CutShape, ...]:
    """The cuts that call for text for `target`: a landscape cut or one over the length of a Short
    gives the long video, a vertical cut within it a Short, and any vertical cut a Reel and a
    TikTok."""
    for cut in cuts:
        if not isinstance(cut, CutShape):
            raise ValueError(f"cuts must be CutShape objects, got {cut!r}")
    wanted: Callable[[CutShape], bool] = {
        Target.YOUTUBE_VIDEO: lambda cut: cut.landscape or cut.longer_than_a_short,
        Target.YOUTUBE_SHORT: lambda cut: cut.vertical and not cut.longer_than_a_short,
        Target.INSTAGRAM_REEL: lambda cut: cut.vertical,
        Target.TIKTOK: lambda cut: cut.vertical,
    }[target]
    return tuple(cut for cut in cuts if wanted(cut))


def targets_for(cuts: Sequence[CutShape]) -> tuple[Target, ...]:
    """The targets the delivered cuts call for, in the order of the contract. A target no cut
    calls for gets no text."""
    return tuple(target for target in Target if calling_cuts(target, cuts))


def cut_of_manifest(path: Path) -> CutShape:
    """The shape of the cut a bound assembly manifest holds, with the start of each scene."""
    try:
        document = read_json_file(path, "the bound manifest")
    except (StrictJsonError, OSError) as error:
        raise CutError(str(error)) from error
    if not isinstance(document, dict):
        raise CutError(f"{path} holds no assembly manifest: its JSON is not an object")
    # A minor only adds fields, so an older document is held to the pinned schema as it stands.
    problem = version_problem(document.get("contract_version"), MANIFEST_CONTRACT)
    if problem:
        raise CutError(f"{path} breaks the {MANIFEST_CONTRACT} contract: {problem}")
    breaks = bundled_contract(MANIFEST_CONTRACT).validate(
        {**document, "contract_version": pinned_version(MANIFEST_CONTRACT)}
    )
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        raise CutError(
            f"the bound manifest {path} breaks the {MANIFEST_CONTRACT} contract: {shown}"
        )
    shots = sorted(document["shots"], key=lambda each: each["order"])
    if not any(_placed(each) for each in shots):
        raise CutError(f"{path} has no shot with a bound take, so it holds no cut yet")
    fps = document["project"]["timeline_fps"]
    clock = 0.0
    scenes: dict[str, float] = {}
    for shot in shots:
        if "insert_over" in shot and shot["insert_over"] is not None:
            continue
        if _skipped(shot):
            continue
        scenes.setdefault(shot["scene_id"], clock)
        clock += _bound_s(shot, fps)
    project = document["project"]
    return CutShape(
        path.name,
        project["width"],
        project["height"],
        clock,
        tuple(SceneStart(scene, start) for scene, start in scenes.items()),
    )


def _placed(shot: dict[str, object]) -> bool:
    return shot["status"] in _PLACED and isinstance(shot.get("file"), str)


def _skipped(shot: dict[str, object]) -> bool:
    return shot["status"] not in _PLACED and shot.get("fallback") == "skip"


def _bound_s(shot: dict[str, object], fps: float) -> float:
    """How long a shot plays in the cut: its window, or the plan for a gap."""
    if not _placed(shot):
        return float(shot["planned_s"])  # type: ignore[arg-type]
    if "in_s" in shot:
        return float(shot["out_s"]) - float(shot["in_s"])  # type: ignore[arg-type]
    if "source_in_frame" in shot:
        return (float(shot["source_out_frame"]) - float(shot["source_in_frame"])) / fps  # type: ignore[arg-type]
    return float(shot["planned_s"])  # type: ignore[arg-type]


def cut_of_video(path: Path) -> CutShape:
    """The shape of a delivered video file, as ffprobe measures it."""
    try:
        facts = ffprobe_video(path)
    except (UnreadableMedia, ProbeUnavailable) as error:
        raise CutError(
            f"{path} {error}" if isinstance(error, UnreadableMedia) else str(error)
        ) from error
    return CutShape(path.name, facts.width, facts.height, facts.duration_s)


def delivered_videos(film: Path) -> tuple[Path, ...]:
    """The .mp4 files in the delivery folder of a film, in name order."""
    folder = film / DELIVERY_FOLDER
    if not folder.is_dir():
        raise CutError(f"{film} has no {DELIVERY_FOLDER} folder, so no cut was delivered")
    found = sorted(
        each for each in folder.iterdir() if each.is_file() and each.suffix == VIDEO_SUFFIX
    )
    if not found:
        raise CutError(f"{folder} holds no {VIDEO_SUFFIX} file, so no cut was delivered")
    return tuple(found)
