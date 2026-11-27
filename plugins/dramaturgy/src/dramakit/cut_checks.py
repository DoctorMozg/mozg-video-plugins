"""The checks of a bound cut: the plan's length and order checks run again on the lengths and the
order the takes were bound at, and a shot the plan moves is held to the motion of its window."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace

from dramakit.check_budget import EVALUATORS as BUDGET_CHECKS
from dramakit.check_plan import EVALUATORS as PLAN_CHECKS
from dramakit.cut_manifest import BoundCut, BoundShot
from dramakit.cut_motion import Motion, MotionData
from dramakit.findings import FixKind, Issue
from dramakit.package import Beat, Package, Shot
from dramakit.shot_list import in_play_order
from dramakit.subject import Evaluator, Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_CHECKS: Mapping[str, Evaluator] = {**PLAN_CHECKS, **BUDGET_CHECKS}
# The rules whose checks read lengths, order or beat times, with the check each one runs.
RERUN: Mapping[str, tuple[str, Evaluator]] = {
    rule: (name, _CHECKS[name])
    for rule, name in (
        ("SHT-008", "plan.same_size_runs"),
        ("SHT-011", "plan.uniform_lengths"),
        ("SHT-028", "plan.slideshow_score"),
        ("SHT-072", "plan.same_length_run"),
        ("SHT-073", "plan.key_shots"),
        ("TIM-018", "plan.hold_bands"),
        ("TIM-020", "plan.uncut_stretch"),
        ("SCR-011", "budget.hook_deadline"),
    )
}
# A run is found on the first shot past the allowed run, so a reorder moves the finding without
# making the cut worse: these count as worse only with more findings than the plan.
_RUNS = frozenset({"SHT-008", "SHT-072"})
_SHOT_PATH = re.compile(r"shots\[(?P<position>[0-9]+)\]")


@dataclass(frozen=True)
class CutFacts:
    """A bound cut and the motion measured in its windows, read by the command, not the check."""

    cut: BoundCut
    motion: tuple[Motion, ...]
    motion_data: MotionData


@dataclass(frozen=True)
class CutPackage:
    """The package as the cut plays it, and the place in the package of each shot it keeps."""

    package: Package
    positions: tuple[int, ...]

    def path_in_plan(self, path: str) -> str:
        """The path an issue of the cut package has in the package, where skipped shots stand."""
        return _SHOT_PATH.sub(
            lambda found: f"shots[{self.positions[int(found['position'])]}]", path, count=1
        )


def bound_package(package: Package, cut: BoundCut) -> CutPackage:
    """The package with each shot's length and order as bound and each beat where its shots play;
    a skipped shot is left out, since it does not play."""
    if cut.package_id is not None and cut.package_id != package.package_id:
        raise Unavailable(
            f"the cut {cut.manifest_id} was bound from the package {cut.package_id}, "
            f"not from {package.package_id}"
        )
    bound = {each.shot_id: each for each in cut.shots}
    planned = {shot.id for shot in package.shots}
    if unbound := sorted(planned - set(bound)):
        raise Unavailable(f"the cut {cut.manifest_id} holds no shot {', '.join(unbound)}")
    if unplanned := sorted(set(bound) - planned):
        raise Unavailable(f"the plan holds no shot {', '.join(unplanned)} of {cut.manifest_id}")
    kept = [
        (position, _as_bound(shot, bound[shot.id]))
        for position, shot in enumerate(package.shots)
        if not bound[shot.id].skipped
    ]
    script = replace(package.script, beats=_beats_as_cut(package, cut))
    return CutPackage(
        replace(package, shots=tuple(shot for _, shot in kept), script=script),
        tuple(position for position, _ in kept),
    )


def _as_bound(shot: Shot, bound: BoundShot) -> Shot:
    return replace(shot, planned_s=bound.bound_s, order=bound.order)


def _beats_as_cut(package: Package, cut: BoundCut) -> tuple[Beat, ...]:
    """Each beat from the cut start of its first shot to the end of its last; a beat with no
    shot on the cut keeps the times of the script."""
    beat_of = {shot.id: shot.beat_id for shot in package.shots}
    starts = cut.starts()
    spans: dict[str, tuple[float, float]] = {}
    for each in cut.timeline:
        beat = beat_of[each.shot_id]
        if beat is None:
            continue
        start = starts[each.shot_id]
        first, last = spans.get(beat, (start, start))
        spans[beat] = (min(first, start), max(last, start + each.bound_s))
    return tuple(
        replace(beat, start_s=spans[beat.id][0], end_s=spans[beat.id][1])
        if beat.id in spans
        else beat
        for beat in package.script.beats
    )


def no_worse_than_plan(subject: Subject) -> list[Issue]:
    """What a length, order or beat-time check finds on the cut at a place where it finds
    nothing on the approved plan; a check that cannot run on the plan is left out."""
    facts = subject.bound
    played = bound_package(subject.package, facts.cut)
    on_cut = replace(subject, package=played.package)
    issues: list[Issue] = []
    skipped: list[str] = []
    for rule, (name, check) in RERUN.items():
        try:
            planned = {issue.path for issue in check(subject)}
            found = check(on_cut)
        except Unavailable as reason:
            LOG.debug("%s is not run again on the cut: %s", name, reason)
            skipped.append(f"{rule} ({reason})")
            continue
        if rule in _RUNS and len(found) <= len(planned):
            continue
        for issue in found:
            path = played.path_in_plan(issue.path)
            if path not in planned:
                issues.append(_worse(rule, facts.cut, issue, path))
    if len(skipped) == len(RERUN):
        raise Unavailable(f"no check can run again on the cut: {'; '.join(skipped)}")
    LOG.debug("%s: %d places worse than the plan", facts.cut.manifest_id, len(issues))
    return issues


def _worse(rule: str, cut: BoundCut, issue: Issue, path: str) -> Issue:
    return replace(
        issue,
        path=path,
        message=f"On the bound cut, not in the plan ({rule}): {issue.message}",
        quote=f"{rule} on the lengths and order bound in {cut.manifest_id}, where planned_s reads "
        f"as the bound length: {issue.quote}; the approved plan holds there",
    )


def moving_near_static(subject: Subject) -> list[Issue]:
    """A shot whose plan moves the camera and whose bound window plays near-static."""
    facts = subject.bound
    camera_words = subject.catalog.families.camera
    measured = {motion.shot_id: motion for motion in facts.motion}
    moving = [
        (listed, movement)
        for listed in in_play_order(subject.package)
        if (camera := listed.picture.shot.camera) is not None
        and (movement := camera.movement) is not None
        and not camera_words.is_still(movement)
        and listed.shot.id in measured
    ]
    if not moving:
        raise Unavailable("no shot with a bound take moves its camera in the plan")
    limit, unit = facts.motion_data.near_static, facts.motion_data.unit
    issues = []
    for listed, movement in moving:
        motion = measured[listed.shot.id]
        if not motion.near_static or motion.value is None:
            continue
        name = shown(listed.shot.id)
        issues.append(
            Issue(
                path=f"{listed.path}.camera.movement",
                message=f"Shot {name} plans a {shown(movement)} move, and its bound window plays "
                "near-static.",
                quote=f"shots[].camera.movement of {name} is {shown(movement)}; the frames of its "
                f"window in {facts.cut.manifest_id} differ by {motion.value:.2f} {unit} on "
                f"average, under the near-static value of {limit:g}",
                fix_kind=FixKind.CREATIVE,
                suggested_fix=f"Bind a take of {name} that shows the move, or make it again; or "
                "plan the shot static.",
            )
        )
    return issues
