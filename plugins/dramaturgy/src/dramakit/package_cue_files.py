"""PKG-017: only a cue from the user or the library names a file, and the file is there."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.footage_files import FileFacts
from dramakit.package import AudioCue
from dramakit.package_terms import SUPPLIED
from dramakit.subject import Subject, Unavailable
from dramakit.text import MAX_MESSAGE, SHOWN_LIMIT, clipped, shown

LOG = logging.getLogger(__name__)


def cue_files(subject: Subject) -> list[Issue]:
    """PKG-017: each file named by a cue whose source brings none, and, once the files are looked
    at, each file of a cue from the user or the library that cannot be used.
    """
    named = [
        (place, cue, cue.file)
        for place, cue in enumerate(subject.package.audio_cues)
        if cue.file is not None
    ]
    if not named:
        raise Unavailable("no audio cue names a file")
    files = subject.files
    issues = [issue for place, cue, file in named for issue in _faults(place, cue, file, files)]
    if not issues and files is None:
        # A clean answer would claim that the files are there, and nobody has looked.
        raise Unavailable("the cue files on disk were not looked at in this run")
    LOG.debug("%d faults among %d cue files (files looked at: %s)", len(issues), len(named), files)
    return issues


def _faults(place: int, cue: AudioCue, file: str, files: FileFacts | None) -> Iterator[Issue]:
    if cue.source not in SUPPLIED:
        yield _no_file_for_the_source(place, cue, file)
        return
    problem = None if files is None else files.cues.get(file)
    if problem is not None:
        yield _unusable(place, cue, file, problem)


def _no_file_for_the_source(place: int, cue: AudioCue, file: str) -> Issue:
    source = "not given" if cue.source is None else cue.source.value
    return Issue(
        f"audio_cues[{place}].file",
        f"The cue {clipped(cue.id, SHOWN_LIMIT)} names a file, but its source is {source}, and "
        "only a cue from the user or the library has one.",
        f"audio_cues[{place}].file is {shown(file, SHOWN_LIMIT)}; "
        f"audio_cues[{place}].source is {source}",
        FixKind.CREATIVE,
        "Set the source of the cue to user or library, or take the file out of the cue.",
    )


def _unusable(place: int, cue: AudioCue, file: str, problem: str) -> Issue:
    name = shown(file, MAX_MESSAGE)
    return Issue(
        f"audio_cues[{place}].file",
        f"The file {name} of the cue {clipped(cue.id, SHOWN_LIMIT)} {problem}.",
        f"audio_cues[{place}].file is {name}; the file of a cue from the user or the library "
        "must exist as a file",
        FixKind.CREATIVE,
        "Point the cue at its file, put the file back, or take the file out of the cue.",
    )
