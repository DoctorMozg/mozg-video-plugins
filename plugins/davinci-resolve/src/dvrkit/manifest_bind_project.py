"""dvr-manifest bind, the project block: what the skeleton, the options and the clips settle."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.manifest_bind_inputs import Skeleton
from dvrkit.manifest_bind_io import (
    ID_RULE,
    BindInputError,
    BindRefused,
    PathBook,
    is_valid_id,
    safe_resolve,
)
from dvrkit.manifest_bind_judge import Timeline, Verdict
from dvrkit.probe import Rate
from dvrkit.probe_rules import Origin
from dvrkit.report import capped, quoted
from dvrkit.validate import is_number, require_positive, require_size, require_text

LOG = logging.getLogger(__name__)

DEFAULT_SCENE = "main"
# The origins a shot made from a file can have; a title is text and has no file to find.
FILE_ORIGINS = ("generated", "footage", "still")
# A rate such as 30000/1001 is written to three places, which the checker then calls fractional.
FPS_PLACES = 3
# 23.976 typed by a person and 24000/1001 are 0.00002 apart, and they are one rate.
FPS_TOLERANCE = 0.001
# 24/1 and 48/2 are one rate, and a float compares them well enough at this many places.
RATE_PLACES = 6
# More clips than this would only bury the line that matters.
RATES_SHOWN = 8


@dataclass(frozen=True)
class ProjectOptions:
    """What the command line says about the project, for what the skeleton leaves open."""

    size: tuple[int, int] | None = None
    fps: float | None = None
    name: str | None = None
    media_root: Path | None = None
    language: str | None = None
    platform: str | None = None
    origin: Origin = "generated"
    scene_id: str = DEFAULT_SCENE
    no_ai: bool = False
    manifest_id: str | None = None
    # The user's reason to bind generated takes that no ledger judged.
    accept_unjudged: str | None = None

    def __post_init__(self) -> None:
        if self.size is not None:
            object.__setattr__(self, "size", require_size(self.size))
        if self.fps is not None:
            object.__setattr__(self, "fps", require_positive(self.fps, "fps"))
        for label, text in (
            ("name", self.name),
            ("language", self.language),
            ("platform", self.platform),
            ("accept_unjudged", self.accept_unjudged),
        ):
            if text is not None:
                require_text(text, label)
        if self.media_root is not None and not isinstance(self.media_root, Path):
            raise ValueError(f"media_root must be a Path, got {quoted(self.media_root)}")
        if self.origin not in FILE_ORIGINS:
            raise ValueError(
                f"origin must be one of {', '.join(FILE_ORIGINS)}, got {self.origin!r}"
            )
        if not is_valid_id(self.scene_id):
            raise ValueError(f"scene_id must be {ID_RULE}, got {quoted(self.scene_id)}")
        if self.manifest_id is not None and not is_valid_id(self.manifest_id):
            raise ValueError(f"manifest_id must be {ID_RULE}, got {quoted(self.manifest_id)}")
        if not isinstance(self.no_ai, bool):
            raise ValueError(f"no_ai must be True or False, got {quoted(self.no_ai)}")


@dataclass(frozen=True)
class ClipRate:
    """The frame rate one probed clip runs at, with the name to blame when rates differ."""

    name: str
    rate: Rate


@dataclass(frozen=True)
class Settled:
    """The project block as it goes into the manifest, and the rate and size clips are held to."""

    project: Mapping[str, object]
    timeline: Timeline
    book: PathBook


def clip_rate(verdict: Verdict) -> ClipRate | None:
    """The frame rate of the video a usable verdict stands on; a still or a sound has none."""
    if not isinstance(verdict, Verdict):
        raise ValueError(f"verdict must be a Verdict, got {quoted(verdict)}")
    facts, claim = verdict.facts, verdict.claim
    if not verdict.usable or facts is None or claim is None or facts.kind != "video":
        return None
    rate = None if facts.video is None else facts.video.r_frame_rate
    return None if rate is None else ClipRate(claim.name, rate)


def whole_or_rounded(value: float) -> float:
    """24.0 as 24, 29.97002997 as 29.97: the form a person writes a rate in."""
    return int(value) if float(value).is_integer() else round(value, FPS_PLACES)


class ProjectSettler:
    """Combines a skeleton's project with the options, and takes a missing rate from the clips."""

    def __init__(self, skeleton: Skeleton | None, options: ProjectOptions, folder: Path) -> None:
        if skeleton is not None and not isinstance(skeleton, Skeleton):
            raise ValueError(f"skeleton must be a Skeleton or None, got {quoted(skeleton)}")
        if not isinstance(options, ProjectOptions):
            raise ValueError(f"options must be ProjectOptions, got {quoted(options)}")
        if not isinstance(folder, Path):
            raise ValueError(f"folder must be a Path, got {quoted(folder)}")
        if skeleton is None and options.size is None:
            raise BindInputError("--size is required without --skeleton: bind does not guess it")
        self._skeleton = skeleton
        self._options = options
        wanted = skeleton.base if skeleton and skeleton.project.get("media_root") else None
        self._book = PathBook(folder, wanted or options.media_root)
        if skeleton is not None:
            self._check_against(skeleton)

    @property
    def book(self) -> PathBook:
        return self._book

    def _check_against(self, skeleton: Skeleton) -> None:
        """Refuses options that disagree with the skeleton, before any file is read."""
        project, options = skeleton.project, self._options
        clashes = []
        if options.size is not None and options.size != (project["width"], project["height"]):
            clashes.append(
                f"--size {options.size[0]}x{options.size[1]} contradicts the skeleton, "
                f"which is {project['width']}x{project['height']}"
            )
        fps = project["timeline_fps"]
        if options.fps is not None and is_number(fps) and abs(options.fps - fps) > FPS_TOLERANCE:
            clashes.append(
                f"--fps {options.fps:g} contradicts the skeleton, which runs at {fps:g} fps"
            )
        for flag, key, text in (
            ("--name", "name", options.name),
            ("--language", "language", options.language),
            ("--platform", "platform", options.platform),
        ):
            if text is not None and key in project and project[key] != text:
                clashes.append(
                    f"{flag} {quoted(text)} contradicts the skeleton, which says "
                    f"{quoted(project[key])}"
                )
        theirs = project.get("media_root")
        if options.media_root and theirs and safe_resolve(options.media_root) != skeleton.base:
            clashes.append(
                f"--media-root {options.media_root} contradicts the skeleton, whose "
                f"media_root is {quoted(theirs)}"
            )
        disclosure = project.get("disclosure")
        if options.no_ai and isinstance(disclosure, Mapping) and disclosure.get("ai_generated"):
            clashes.append("--no-ai contradicts the skeleton, which says ai_generated is true")
        if clashes:
            LOG.warning("the options contradict the skeleton: %s", clashes)
            raise BindRefused("the options contradict the skeleton: " + "; ".join(clashes))

    def settle(self, rates: Sequence[ClipRate]) -> Settled:
        """The project block; `rates` are those of the clips that will play, for a missing rate."""
        if self._skeleton is not None:
            project = self._with_skeleton(self._skeleton)
        else:
            project = self._without_skeleton(rates)
        fps = project["timeline_fps"]
        if not is_number(fps):
            raise ValueError(f"the project has no usable timeline_fps: {quoted(fps)}")
        root = self._book.media_root_text()
        if root is None:
            project.pop("media_root", None)
        else:
            project["media_root"] = root
        timeline = Timeline(float(fps), require_size((project["width"], project["height"])))
        LOG.info("project: %dx%d at %s fps", timeline.size[0], timeline.size[1], fps)
        return Settled(project, timeline, self._book)

    def _with_skeleton(self, skeleton: Skeleton) -> dict[str, object]:
        project = dict(skeleton.project)
        for key, text in (
            ("name", self._options.name),
            ("language", self._options.language),
            ("platform", self._options.platform),
        ):
            if text is not None and key not in project:
                project[key] = text
        if self._options.no_ai and "disclosure" not in project:
            project["disclosure"] = {"ai_generated": False}
        return project

    def _without_skeleton(self, rates: Sequence[ClipRate]) -> dict[str, object]:
        options = self._options
        fps, reason = self._rate_of(rates)
        project: dict[str, object] = {}
        if options.name is not None:
            project["name"] = options.name
        project["timeline_fps"], project["fps_reason"] = fps, reason
        if options.size is not None:
            project["width"], project["height"] = options.size
        if options.language is not None:
            project["language"] = options.language
        if options.platform is not None:
            project["platform"] = options.platform
        project["disclosure"] = {
            "ai_generated": options.origin == "generated" and not options.no_ai
        }
        return project

    def _rate_of(self, rates: Sequence[ClipRate]) -> tuple[float, str]:
        """The timeline rate and why: the option's, else the one rate that all clips share."""
        if self._options.fps is not None:
            return whole_or_rounded(self._options.fps), "given with --fps"
        if not rates:
            raise BindRefused("no clip states a frame rate to take the timeline's from; pass --fps")
        distinct: dict[float, Rate] = {}
        for clip in rates:
            distinct.setdefault(round(clip.rate.value, RATE_PLACES), clip.rate)
        if len(distinct) > 1:
            listed = capped(
                [f"{quoted(clip.name)} {clip.rate.text}" for clip in rates], RATES_SHOWN
            )
            raise BindRefused(
                f"the clips run at {len(distinct)} different frame rates ({listed}), so "
                "none is picked for the timeline; pass --fps"
            )
        (rate,) = distinct.values()
        return whole_or_rounded(rate.value), f"every probed clip has r_frame_rate {rate.text}"
