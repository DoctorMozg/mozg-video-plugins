"""Scenes against their shots and the generator: the length a scene declares, the limit it keeps."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Scene, Shot
from dramakit.package_terms import Origin
from dramakit.profiles import GeneratorProfile
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, counted
from dramakit.tolerance import EPSILON, same_second, whole_above

# How much of the list of shots a message spells out.
_LIST_LIMIT = 100


@dataclass(frozen=True)
class _Held:
    """A scene with the shots of the main line that belong to it, in play order, and its place
    in the package; an insert adds no time, so it is not counted in the scene it names.
    """

    index: int
    scene: Scene
    shots: tuple[Shot, ...]

    @property
    def total(self) -> float:
        return sum(shot.planned_s for shot in self.shots)


def scene_sum(subject: Subject) -> list[Issue]:
    """A scene that declares its length declares the sum of the planned lengths of its shots."""
    declaring = [
        (held, held.scene.duration_s)
        for held in _held(subject.package)
        if held.scene.duration_s is not None
    ]
    if not declaring:
        raise Unavailable("no scene of the package declares its length, so no sum is held to it")
    return [
        _disagrees(held, declared)
        for held, declared in declaring
        if not same_second(declared, held.total)
    ]


def scene_max(subject: Subject) -> list[Issue]:
    """A scene with generated shots runs no longer than the scene limit of the generator."""
    generator = subject.generator
    drawn = [
        held
        for held in _held(subject.package)
        if any(shot.origin is Origin.GENERATED for shot in held.shots)
    ]
    if not drawn:
        raise Unavailable(
            "no scene of the package holds a generated shot, so no scene limit applies"
        )
    limit = generator.scene_limit_s + EPSILON
    return [_too_long(held, generator) for held in drawn if held.total > limit]


def _held(package: Package) -> list[_Held]:
    return [
        _Held(index, scene, package.timeline.main_line_of(scene.id))
        for index, scene in enumerate(package.scenes)
    ]


def _disagrees(held: _Held, declared: float) -> Issue:
    path = f"scenes[{held.index}].duration_s"
    scene = held.scene
    if not held.shots:
        return Issue(
            path,
            f"Scene {scene.id} declares {seconds(declared)}, but no shot belongs to it",
            f"{path} is {num(declared)}; no shots[] entry has the scene_id {scene.id}, so its "
            "shots add up to 0",
            FixKind.CREATIVE,
            f"Add the shots of {scene.id}, or remove the scene.",
        )
    lengths = ", ".join(f"{shot.id} {seconds(shot.planned_s)}" for shot in held.shots)
    return Issue(
        path,
        f"Scene {scene.id} declares {seconds(declared)}, but its shots add up to "
        f"{seconds(held.total)} ({clipped(lengths, _LIST_LIMIT)})",
        f"{path} is {num(declared)}; the planned_s of the shots of scene {scene.id} add up "
        f"to {num(held.total)}",
        FixKind.MECHANICAL,
        f"Set the duration of {scene.id} to {seconds(held.total)}, the sum of its shots.",
    )


def _too_long(held: _Held, generator: GeneratorProfile) -> Issue:
    limit = generator.scene_limit_s
    path = f"scenes[{held.index}]"
    scene = held.scene
    return Issue(
        path,
        f"Scene {scene.id} runs {seconds(held.total)} in {counted(len(held.shots), 'shot')}, "
        f"over the {seconds(limit)} scene limit of {generator.ref}",
        f"{path} runs {num(held.total)}, the sum of shots[].planned_s of scene {scene.id}; the "
        f"scene_limit_s of {generator.ref} is {num(limit)}",
        FixKind.CREATIVE,
        f"Cut the event into at least {whole_above(held.total / limit)} scenes of "
        f"{seconds(limit)} or less, joined by continuous transitions.",
    )
