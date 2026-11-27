"""TIM-023 and TIM-024: each cut-down the brief asks for is cut from the master, and long enough to
be placed."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, VersionCut
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def version_cut(subject: Subject) -> list[Issue]:
    """TIM-023: the brief's versions and the package's cuts match one to one, each cut keeps
    stretches of main-line master shots, each shot once, and lasts what the brief asks, give or
    take a frame."""
    package = subject.package
    asked = {ask.id: ask.runtime_s for ask in subject.brief.versions}
    if not asked and not package.versions:
        raise Unavailable("the brief asks for no version and the package cuts none")
    cut_ids = {cut.id for cut in package.versions}
    issues = [
        _issue(
            f"brief.versions[{place}]",
            f"The brief asks for the version {shown(ask.id)}, and the package cuts none.",
            f"versions has no cut {ask.id}",
            "Add the cut to versions, or take the version out of the brief.",
        )
        for place, ask in enumerate(subject.brief.versions)
        if ask.id not in cut_ids
    ]
    frame = frame_s(subject)
    for place, cut in enumerate(package.versions):
        where = f"versions[{place}]"
        runtime = asked.get(cut.id)
        if runtime is None:
            issues.append(
                _issue(
                    f"{where}.id",
                    f"The version {shown(cut.id)} is cut, and the brief does not ask for it.",
                    f"brief.versions has no {cut.id}",
                    "Add the version to the brief, or drop the cut.",
                )
            )
        kept_s = 0.0
        for issue_or_length in _kept(package, cut, where):
            if isinstance(issue_or_length, Issue):
                issues.append(issue_or_length)
            else:
                kept_s += issue_or_length
        if runtime is not None and abs(kept_s - runtime) > frame + EPSILON:
            issues.append(
                _issue(
                    f"{where}.shots",
                    f"The version {shown(cut.id)} lasts {seconds(kept_s)}, and the brief asks "
                    f"for {seconds(runtime)}.",
                    f"the kept stretches add up to {num(kept_s)} s; runtime_s is {num(runtime)}",
                    "Keep more or less of the shots, or change the length the brief asks for.",
                )
            )
    LOG.debug("%s: %d faults in the cuts", package.package_id, len(issues))
    return issues


def version_length(subject: Subject) -> list[Issue]:
    """TIM-024: each version the brief asks for lasts at least the family's shortest cut-down
    and less than the master."""
    floor = subject.params.version_min_s
    if floor is None:
        raise Unavailable("the family table gives no shortest cut-down")
    asks = subject.brief.versions
    if not asks:
        raise Unavailable("the brief asks for no version")
    master = subject.brief.runtime_s
    issues: list[Issue] = []
    for place, ask in enumerate(asks):
        path = f"brief.versions[{place}].runtime_s"
        if ask.runtime_s < floor - EPSILON:
            issues.append(
                _issue(
                    path,
                    f"The version {shown(ask.id)} lasts {seconds(ask.runtime_s)}, under the "
                    f"{seconds(floor)} of the shortest placement for a cut-down.",
                    f"{path} is {num(ask.runtime_s)}, under {num(floor)}",
                    f"Make the version at least {seconds(floor)}, or ask the user where it runs.",
                    FixKind.CREATIVE,
                )
            )
        elif ask.runtime_s >= master - EPSILON:
            issues.append(
                _issue(
                    path,
                    f"The version {shown(ask.id)} lasts {seconds(ask.runtime_s)}, as long as the "
                    f"master's {seconds(master)} or longer, so it cuts nothing down.",
                    f"{path} is {num(ask.runtime_s)}; brief.runtime_s is {num(master)}",
                    "Make the version shorter than the master, or drop it.",
                    FixKind.CREATIVE,
                )
            )
    return issues


def _kept(package: Package, cut: VersionCut, where: str) -> Iterator[Issue | float]:
    """Each fault of a kept stretch, or its length when it holds."""
    seen: set[str] = set()
    for index, kept in enumerate(cut.shots):
        path = f"{where}.shots[{index}]"
        shot = package.shot(kept.shot_id)
        if shot is None or shot.is_insert:
            what = "no shot of the master" if shot is None else "an insert, which adds no time"
            yield _issue(
                f"{path}.shot_id",
                f"The version {shown(cut.id)} keeps {kept.shot_id}, {what}.",
                f"{path}.shot_id is {kept.shot_id}, {what}",
                "Keep a shot of the master's main line.",
            )
            continue
        if shot.id in seen:
            yield _issue(
                f"{path}.shot_id",
                f"The version {shown(cut.id)} keeps {shot.id} twice.",
                f"{path}.shot_id repeats {shot.id}",
                "Keep each shot once; its take plays once.",
            )
        seen.add(shot.id)
        first = kept.in_s or 0.0
        last = shot.planned_s if kept.out_s is None else kept.out_s
        if first < -EPSILON or last <= first + EPSILON or last > shot.planned_s + EPSILON:
            yield _issue(
                path,
                f"The version {shown(cut.id)} keeps {num(first)} to {num(last)} s of {shot.id}, "
                f"which lasts {seconds(shot.planned_s)}.",
                f"{path} keeps {num(first)} to {num(last)} s of a {num(shot.planned_s)} s shot",
                f"Keep a stretch from 0 to {num(shot.planned_s)} s that ends after it starts.",
            )
            continue
        yield last - first


def _issue(
    path: str, message: str, quote: str, fix: str, kind: FixKind = FixKind.MECHANICAL
) -> Issue:
    return Issue(path, message, quote, kind, fix)
