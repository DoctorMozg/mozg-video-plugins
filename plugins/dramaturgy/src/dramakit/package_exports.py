"""PKG-006: the package makes a generation plan and an assembly manifest that fit their schemas."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import replace

from dramakit.budget_voice_floor import lipsync_floor
from dramakit.errors import DramaError
from dramakit.export_manifest import build_manifest
from dramakit.export_model import Export, ExportProblem
from dramakit.export_pair import build_exports
from dramakit.export_report import NOTHING_TO_GENERATE
from dramakit.export_version import VersionExport
from dramakit.findings import Issue
from dramakit.footage_ranges import ranges_inside_clips
from dramakit.package import Package
from dramakit.package_asset_sources import asset_sources
from dramakit.package_assets import asset_graph
from dramakit.package_bible_ids import bible_ids
from dramakit.package_clip_points import clip_points
from dramakit.package_image_profile import image_profile
from dramakit.package_references import references
from dramakit.package_shot_ids import shot_ids
from dramakit.package_shot_references import shot_references
from dramakit.package_song_sync import song_sync
from dramakit.package_speech_refs import speech_refs
from dramakit.package_take_reuse import take_reuse
from dramakit.package_take_windows import take_windows
from dramakit.package_voices import character_voices
from dramakit.subject import Evaluator, Subject, Unavailable

LOG = logging.getLogger(__name__)

# The time is not part of what is checked, and a check gives the same answer every run.
CHECKED_AT = "2000-01-01T00:00:00Z"

# Checks of earlier stages that tell, in the same run, faults an export stumbles on at the same
# place: the export leaves such a fault to them, so that it is told once.
EARLIER: tuple[tuple[str, Evaluator], ...] = (
    ("package.asset_graph", asset_graph),
    ("package.asset_sources", asset_sources),
    ("package.bible_ids", bible_ids),
    ("package.character_voices", character_voices),
    ("package.clip_points", clip_points),
    ("package.image_profile", image_profile),
    ("package.references", references),
    ("package.shot_ids", shot_ids),
    ("package.shot_references", shot_references),
    ("package.song_sync", song_sync),
    ("package.speech_refs", speech_refs),
    ("package.take_reuse", take_reuse),
    ("package.take_windows", take_windows),
    ("budget.lipsync_floor", lipsync_floor),
    ("footage.ranges_inside_clips", ranges_inside_clips),
)

_LINE_OF_SHOT = re.compile(r"^shots\[(?P<at>\d+)\]\.audio_content$")
_CONTINUITY_OF_SHOT = re.compile(r"^shots\[(?P<at>\d+)\]\.continuity_from$")

Told = tuple[Export, ExportProblem]


def exports(subject: Subject) -> list[Issue]:
    """Every place where the package stands in the way of an export, told once.
    A package that asks for nothing to generate has no plan to validate, and the export command
    refuses it with the same words.
    """
    made = build_exports(subject, CHECKED_AT)
    problems = [(export, each) for export in (made.plan, made.manifest) for each in export.problems]
    own = _not_told_earlier(subject, problems)
    told: dict[str, Issue] = {}
    for export, problem in own:
        told.setdefault(problem.line, _issue(export, problem))
    LOG.debug(
        "%s: %d export problems, %d of them told by earlier checks",
        subject.package.package_id,
        len(problems),
        len(problems) - len(own),
    )
    if not problems and made.plan.is_empty:
        raise Unavailable(NOTHING_TO_GENERATE.message)
    if not problems:
        for issue in _version_issues(subject, made.manifest, not made.plan.is_empty):
            told.setdefault(issue.message, issue)
    return list(told.values())


def _version_issues(subject: Subject, master: Export, has_plan: bool) -> list[Issue]:
    """The problems of the manifest of each version at each aspect, told at the version or the
    aspect, since the paths of the package a version derives point at other records. A cut the
    export cannot make is told by TIM-023."""
    brief = subject.package.brief
    aspects = [
        (None, ""),
        *((aspect, f"brief.aspects[{n}]") for n, aspect in enumerate(brief.aspects)),
    ]
    cuts = [
        (None, ""),
        *((cut.id, f"versions[{n}]") for n, cut in enumerate(subject.package.versions)),
    ]
    issues: list[Issue] = []
    for version_id, version_path in cuts:
        for aspect, aspect_path in aspects:
            if version_id is None and aspect is None:
                continue
            try:
                cut = VersionExport(subject.package, version_id, aspect)
            except DramaError as error:
                LOG.debug("version %s at %s is left to TIM-023: %s", version_id, aspect, error)
                continue
            derived = replace(subject, package=cut.package())
            made = build_manifest(derived, CHECKED_AT, has_plan, None, cut.of(master.document))
            name = f"{cut.version_id} at {aspect or brief.aspect_ratio}"
            issues.extend(
                Issue(
                    version_path or aspect_path,
                    f"The assembly manifest of {name} cannot be made: {problem.path}: "
                    f"{problem.message.rstrip('.')}.",
                    f"the manifest of {name} fails at {problem.path}: {problem.message}",
                )
                for problem in made.problems
            )
    LOG.debug(
        "%s: %d problems in the manifests of versions", subject.package.package_id, len(issues)
    )
    return issues


def _not_told_earlier(subject: Subject, problems: Sequence[Told]) -> list[Told]:
    """The export problems that no earlier check of the run tells, and that no fault told earlier
    explains.
    """
    places = _places_told_earlier(subject)
    untold = [pair for pair in problems if not _is_told(pair[1].path, places)]
    return [pair for pair in untold if not _is_orphaned(subject.package, pair[1], problems, untold)]


def _places_told_earlier(subject: Subject) -> frozenset[str]:
    """The paths where the earlier checks of this run find a fault; a check that is not part of
    the run, or has nothing to read, tells none.
    """
    places: set[str] = set()
    for check, evaluator in EARLIER:
        if not subject.runs(check):
            continue
        try:
            places.update(issue.path for issue in evaluator(subject))
        except Unavailable:
            LOG.debug("%s tells nothing here: it has nothing to read", check)
    return frozenset(places)


def _is_told(path: str, places: frozenset[str]) -> bool:
    # A record whose id is taken twice is named by the export and its id by the check.
    return path in places or f"{path}.id" in places or _line_gap_told(path, places)


def _line_gap_told(path: str, places: frozenset[str]) -> bool:
    """The export asks for a line of a lip-sync shot; SHT-032 tells a shot whose line is none."""
    found = _LINE_OF_SHOT.match(path)
    return found is not None and f"shots[{found['at']}].speech_ref" in places


def _is_orphaned(
    package: Package, problem: ExportProblem, problems: Sequence[Told], untold: Sequence[Told]
) -> bool:
    """A shot continues from one that the export had trouble with, and every trouble it had with
    that shot is told earlier: the loss of the shot is the fault that was told, not a new one.
    """
    found = _CONTINUITY_OF_SHOT.match(problem.path)
    if found is None:
        return False
    target = package.shots[int(found["at"])].continuity_from
    records = _records_of(package, target)
    has_trouble = any(_within(each.path, records) for _, each in problems)
    return has_trouble and not any(_within(each.path, records) for _, each in untold)


def _records_of(package: Package, shot_id: str | None) -> tuple[str, ...]:
    """The shot and the narration lines that sit in it: a fault of a line stops its shot."""
    shots = tuple(f"shots[{at}]" for at, shot in enumerate(package.shots) if shot.id == shot_id)
    lines = tuple(
        f"narration[{at}]" for at, line in enumerate(package.narration) if line.shot_id == shot_id
    )
    return shots + lines


def _within(path: str, records: tuple[str, ...]) -> bool:
    return any(
        path == record or path.startswith((f"{record}.", f"{record}[")) for record in records
    )


def _issue(export: Export, problem: ExportProblem) -> Issue:
    label = export.kind.label
    return Issue(
        problem.path,
        f"The {label} cannot be made from the package: {problem.message.rstrip('.')}.",
        f"the {label} made from the package fails at {problem.path}: {problem.message}",
    )
