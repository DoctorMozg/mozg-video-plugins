"""The clip planner: the clips that hold the beats of each scene, by the generator profile."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import NamedTuple

from dramakit.catalog import Catalog
from dramakit.clip_plan_split import SplitLimits, Stretch, shares, split_stretch
from dramakit.errors import DramaError
from dramakit.package import Brief, Package, Scene
from dramakit.package_staged import is_written
from dramakit.package_terms import Origin
from dramakit.profiles import GeneratorProfile
from dramakit.rules import Mode
from dramakit.subject import Unavailable, split_reference
from dramakit.text import counted
from dramakit.tolerance import whole_above, whole_below

LOG = logging.getLogger(__name__)

# A plan that needs more clips than this comes from a duration that is not in seconds.
MAX_CLIPS = 1000

_FOOTAGE_MODE_NOTE = (
    "the brief is in footage mode: its shots are cuts from the footage, so there are no "
    "generated clips to plan"
)
_FOOTAGE_SCENE_NOTE = (
    "has footage shots, which are cuts from clips and not generated ones, so it is left out"
)
_NO_TIME_NOTE = (
    "has no duration_s and no beat with a time, so there are no seconds to lay clips over"
)
TIME_FROM_DURATION = "duration_s"
TIME_FROM_BEATS = "beats"


@dataclass(frozen=True)
class PlanLimits:
    """The numbers of the generator profile that a plan is laid out with."""

    generator: str
    clips: SplitLimits
    scene_limit_s: float

    def __post_init__(self) -> None:
        if whole_below(self.scene_limit_s) < self.clips.shortest_s:
            raise ValueError(
                f"the scene limit of {self.generator}, {self.scene_limit_s:g} s, is shorter than "
                f"its shortest clip of {self.clips.shortest_s} s"
            )

    @property
    def scene_cap_s(self) -> int:
        """The whole seconds that one scene may last."""
        return whole_below(self.scene_limit_s)

    def as_dict(self) -> dict[str, object]:
        return {
            "clip_window_s": {"low": self.clips.shortest_s, "high": self.clips.longest_s},
            "beat_price_s": self.clips.beat_price_s,
            "scene_limit_s": self.scene_limit_s,
        }


class SceneTime(NamedTuple):
    """The seconds of a scene as the package gives them, and in the whole seconds a plan counts."""

    given_s: float
    source: str
    whole_s: int


@dataclass(frozen=True)
class ScenePlan:
    """What the plan says of one scene; a scene left out has no parts and says why in its notes."""

    scene_id: str
    title: str | None
    beats: int
    time: SceneTime | None
    parts: tuple[Stretch, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def planned(self) -> bool:
        return bool(self.parts)

    @property
    def clip_count(self) -> int:
        return sum(len(part.clips) for part in self.parts)

    @property
    def planned_s(self) -> int:
        return sum(part.length_s for part in self.parts)

    def as_dict(self) -> dict[str, object]:
        time = self.time
        return {
            "scene": self.scene_id,
            "title": self.title,
            "beats": self.beats,
            "given_s": None if time is None else time.given_s,
            "time_from": None if time is None else time.source,
            "time_s": None if time is None else time.whole_s,
            "planned": self.planned,
            "parts": [_part_dict(number, part) for number, part in enumerate(self.parts, start=1)],
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class ClipPlan:
    """The clips proposed for a package; the plan is a proposal and the package is not changed."""

    package_id: str
    mode: Mode
    runtime_s: float
    limits: PlanLimits | None
    scenes: tuple[ScenePlan, ...]
    notes: tuple[str, ...] = ()

    @property
    def clip_count(self) -> int:
        return sum(scene.clip_count for scene in self.scenes)

    @property
    def planned_s(self) -> int:
        return sum(scene.planned_s for scene in self.scenes)

    @property
    def given_s(self) -> float:
        """The seconds the scenes give before rounding; a scene with no time adds none."""
        return sum(scene.time.given_s for scene in self.scenes if scene.time is not None)

    @property
    def note_count(self) -> int:
        return len(self.notes) + sum(len(scene.notes) for scene in self.scenes)

    def as_dict(self, source: str) -> dict[str, object]:
        return {
            "source": source,
            "package_id": self.package_id,
            "mode": self.mode.value,
            "generator": None if self.limits is None else self.limits.generator,
            "limits": None if self.limits is None else self.limits.as_dict(),
            "scenes": [scene.as_dict() for scene in self.scenes],
            "notes": list(self.notes),
            "summary": {
                "scenes": len(self.scenes),
                "planned": sum(scene.planned for scene in self.scenes),
                "clips": self.clip_count,
                "planned_s": self.planned_s,
                "given_s": self.given_s,
                "runtime_s": self.runtime_s,
                "notes": self.note_count,
            },
        }


def plan_clips(package: Package, catalog: Catalog) -> ClipPlan:
    """The clips for each scene of the package; a footage brief has none to plan."""
    brief = package.brief
    if brief.mode is Mode.FOOTAGE:
        LOG.info("%s is in footage mode, so nothing is planned", package.package_id)
        return ClipPlan(
            package.package_id, brief.mode, brief.runtime_s, None, (), (_FOOTAGE_MODE_NOTE,)
        )
    limits = plan_limits(_generator_of(brief, catalog))
    planner = _Planner(package, limits)
    scenes = tuple(planner.scene(scene) for scene in package.scenes)
    plan = ClipPlan(package.package_id, brief.mode, brief.runtime_s, limits, scenes)
    LOG.info(
        "planned %s with %s: %s for %s, %d notes",
        package.package_id,
        limits.generator,
        counted(plan.clip_count, "clip"),
        counted(len(scenes), "scene"),
        plan.note_count,
    )
    return plan


def plan_limits(generator: GeneratorProfile) -> PlanLimits:
    """The clip window, the beat price and the scene limit of a generator profile."""
    window = generator.clip_window
    clips = SplitLimits(int(window.low), int(window.high), generator.beat_price_s)
    return PlanLimits(generator.ref, clips, generator.scene_limit_s)


def _generator_of(brief: Brief, catalog: Catalog) -> GeneratorProfile:
    ref = brief.generator_profile
    if ref is None:
        raise DramaError(
            "the brief names no generator profile, so there is no clip window or beat price to "
            "plan with"
        )
    try:
        name, revision = split_reference(ref, "generator profile")
        return catalog.profiles.generator(name, revision)
    except (Unavailable, ValueError) as error:
        raise DramaError(str(error)) from error


class _Planner:
    """Lays the scenes of one package over clips, keeping count of the clips laid so far."""

    def __init__(self, package: Package, limits: PlanLimits) -> None:
        self._package = package
        self._limits = limits
        self._placed = 0

    def scene(self, scene: Scene) -> ScenePlan:
        beats = len(scene.beat_ids)
        if self._has_footage(scene):
            return self._left_out(scene, beats, None, _FOOTAGE_SCENE_NOTE)
        time = _scene_time(self._package, scene)
        if time is None:
            return self._left_out(scene, beats, None, _NO_TIME_NOTE)
        if time.whole_s == 0:
            return self._left_out(
                scene, beats, time, f"lasts {time.given_s:g} s, which rounds to no whole second"
            )
        return self._planned(scene, beats, time)

    def _planned(self, scene: Scene, beats: int, time: SceneTime) -> ScenePlan:
        limits = self._limits
        parts = whole_above(time.whole_s / limits.scene_cap_s)
        fewest = max(parts, limits.clips.fewest_clips(beats, time.whole_s))
        if self._placed + fewest > MAX_CLIPS:
            return self._left_out(
                scene,
                beats,
                time,
                f"would take the plan past {MAX_CLIPS} clips; check its beats and its duration_s",
            )
        stretches = tuple(
            split_stretch(held, seconds, limits.clips)
            for held, seconds in zip(shares(beats, parts), shares(time.whole_s, parts), strict=True)
        )
        self._placed += sum(len(stretch.clips) for stretch in stretches)
        if parts > 1:
            LOG.info(
                "scene %s lasts %d s and is planned as %d scenes", scene.id, time.whole_s, parts
            )
        return ScenePlan(
            scene.id,
            scene.title,
            beats,
            time,
            stretches,
            tuple(self._notes(time, beats, stretches)),
        )

    def _notes(self, time: SceneTime, beats: int, stretches: tuple[Stretch, ...]) -> list[str]:
        notes = []
        if len(stretches) > 1:
            notes.append(
                f"lasts {time.whole_s} s, past the {self._limits.scene_limit_s:g} s a scene may "
                f"last; planned as {len(stretches)} scenes joined by continuous transitions, "
                "cut between beats"
            )
        short = sum(stretch.short_s for stretch in stretches)
        if short:
            notes.append(self._short_note(time, beats, stretches, short))
        return notes

    def _short_note(
        self, time: SceneTime, beats: int, stretches: tuple[Stretch, ...], short: int
    ) -> str:
        limits = self._limits.clips
        if beats == 0:
            return (
                f"lasts {time.whole_s} s, {short} s short of the {limits.shortest_s} s that the "
                "shortest clip takes"
            )
        needed = sum(stretch.needed_s for stretch in stretches)
        return (
            f"lasts {time.whole_s} s, {short} s short of the {needed} s needed for "
            f"{counted(beats, 'beat')} at {limits.beat_price_s:g} s a beat in clips of "
            f"{limits.shortest_s} to {limits.longest_s} s"
        )

    def _has_footage(self, scene: Scene) -> bool:
        # The planner runs once the scenes exist, before their shots do: no shots, no footage cuts.
        if not is_written(self._package, "shots"):
            return False
        main_line = self._package.timeline.main_line_of(scene.id)
        return any(shot.origin is Origin.FOOTAGE for shot in main_line)

    @staticmethod
    def _left_out(scene: Scene, beats: int, time: SceneTime | None, note: str) -> ScenePlan:
        LOG.info("scene %s is left out of the plan: %s", scene.id, note)
        return ScenePlan(scene.id, scene.title, beats, time, (), (note,))


def _scene_time(package: Package, scene: Scene) -> SceneTime | None:
    if scene.duration_s is not None:
        return SceneTime(scene.duration_s, TIME_FROM_DURATION, _rounded(scene.duration_s))
    timed = [beat for beat in map(package.beat, scene.beat_ids) if beat is not None]
    if not timed:
        return None
    span = max(beat.end_s for beat in timed) - min(beat.start_s for beat in timed)
    return SceneTime(span, TIME_FROM_BEATS, _rounded(span))


def _rounded(seconds: float) -> int:
    return whole_below(seconds + 0.5)


def _part_dict(number: int, part: Stretch) -> dict[str, object]:
    return {
        "part": number,
        "time_s": part.seconds,
        "beats": sum(clip.beats for clip in part.clips),
        "short_s": part.short_s,
        "clips": [
            {"clip": index, "length_s": clip.length_s, "beats": clip.beats}
            for index, clip in enumerate(part.clips, start=1)
        ],
    }
