"""SHT-032: a lip-sync shot names its own line, and no other shot names one."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.package_terms import AudioContent
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_LIPSYNC = AudioContent.SPEECH_LIPSYNC


def speech_refs(subject: Subject) -> list[Issue]:
    """SHT-032: speech_ref is set on every lip-sync shot, on no other, and on each only once."""
    package = subject.package
    if not package.shots:
        raise Unavailable("the package lists no shot")
    issues = list(_faults(package))
    LOG.debug("%s: %d faults in the lines of the shots", package.package_id, len(issues))
    return issues


def _faults(package: Package) -> Iterator[Issue]:
    first: dict[str, int] = {}
    for index, shot in enumerate(package.shots):
        path = f"shots[{index}].speech_ref"
        if shot.speech_ref is None:
            if shot.audio_content is _LIPSYNC:
                yield _unnamed(shot.id, path)
            continue
        if shot.audio_content is not _LIPSYNC:
            yield _unvoiced(shot.id, path, shot.speech_ref, shot.audio_content)
        earlier = first.setdefault(shot.speech_ref, index)
        if earlier != index:
            yield _shared(shot.id, path, shot.speech_ref, earlier, package.shots[earlier].id)


def _unnamed(shot_id: str, path: str) -> Issue:
    return Issue(
        path,
        f"Shot {shown(shot_id)} is a lip-sync shot and names no narration line.",
        f"{path} is not set and the audio_content of the shot is {_LIPSYNC.value}; the voice of "
        "a lip-sync shot is the line it names",
        FixKind.CREATIVE,
        "Set speech_ref to the id of the line that the speaker of the shot says.",
    )


def _unvoiced(shot_id: str, path: str, line: str, content: AudioContent) -> Issue:
    return Issue(
        path,
        f"Shot {shown(shot_id)} names the line {shown(line)} and is not a lip-sync shot.",
        f"{path} is {shown(line)} and the audio_content of the shot is {content.value}; only a "
        f"{_LIPSYNC.value} shot names a line, and a voice-over line is placed by its own shot_id",
        FixKind.CREATIVE,
        "Take speech_ref out of the shot, or make the shot a lip-sync shot.",
    )


def _shared(shot_id: str, path: str, line: str, earlier: int, earlier_id: str) -> Issue:
    return Issue(
        path,
        f"Shot {shown(shot_id)} names the line {shown(line)}, which shot {shown(earlier_id)} "
        "names already.",
        f"{path} is {shown(line)}, as shots[{earlier}].speech_ref is; each lip-sync shot has a "
        "line of its own",
        FixKind.CREATIVE,
        f"Write a line for shot {shown(shot_id)}, or merge the two shots.",
    )
