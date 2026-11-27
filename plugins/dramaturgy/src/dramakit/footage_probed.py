"""PKG-008: every clip of the footage inventory has a probed duration and exists as a file."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.footage_files import FileFacts
from dramakit.package import Clip
from dramakit.subject import Subject, Unavailable
from dramakit.text import MAX_MESSAGE, shown

LOG = logging.getLogger(__name__)


def inventory_probed(subject: Subject) -> list[Issue]:
    """PKG-008: each clip lasts more than 0 s and, once the files are looked at, has its file."""
    clips = subject.package.footage
    if not clips:
        raise Unavailable("the package lists no footage clips")
    files = subject.files
    issues = [issue for place, clip in enumerate(clips) for issue in _faults(place, clip, files)]
    if not issues and files is None:
        # Sound durations say nothing of the files, and a clean answer would claim they are there.
        raise Unavailable("the clip files on disk were not looked at in this run")
    LOG.debug("%d faults among %d clips (files looked at: %s)", len(issues), len(clips), files)
    return issues


def _faults(place: int, clip: Clip, files: FileFacts | None) -> list[Issue]:
    issues: list[Issue] = []
    if clip.duration_s <= 0:
        issues.append(_not_probed(place, clip))
    problem = None if files is None else files.problems.get(clip.file)
    if problem is not None:
        issues.append(_unusable(place, clip, problem))
    return issues


def _not_probed(place: int, clip: Clip) -> Issue:
    return Issue(
        path=f"footage[{place}].duration_s",
        message=f"The clip {shown(clip.id, MAX_MESSAGE)} has no probed duration, for it lasts "
        f"{clip.duration_s:g} s.",
        quote=f"footage[{place}].duration_s is {clip.duration_s:g}; a probed clip lasts more "
        "than 0 s",
        fix_kind=FixKind.MECHANICAL,
        suggested_fix="Probe the file with `dvr-probe --json` and take the clip record from "
        "`dramakit footage inventory`.",
    )


def _unusable(place: int, clip: Clip, problem: str) -> Issue:
    file = shown(clip.file, MAX_MESSAGE)
    return Issue(
        path=f"footage[{place}].file",
        message=f"The file {file} of the clip {shown(clip.id, MAX_MESSAGE)} {problem}.",
        quote=f"footage[{place}].file is {file}; every clip of the inventory must exist as a file",
        fix_kind=FixKind.CREATIVE,
        suggested_fix="Point the clip at its file, put the file back, or take the clip out of "
        "the inventory.",
    )
