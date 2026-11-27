"""SHT-088: a cut-in of a listener over a speaking master keeps clear of the speaker's first and
last words."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.package import NarrationLine, Package
from dramakit.package_terms import DeliveryMode
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

_WORD = re.compile("\\w+(?:['\N{RIGHT SINGLE QUOTATION MARK}]\\w+)*")


@dataclass(frozen=True)
class _Speech:
    """A lip-synced line on the timeline of the piece, with the seconds its first word ends and
    its last word starts, the words spread over the line by letters."""

    line: NarrationLine
    start_s: float
    end_s: float
    first_ends_s: float
    last_starts_s: float


def reaction_window(subject: Subject) -> list[Issue]:
    """SHT-088: a cut-in that shows people other than the speaker of a lip-synced line and lies
    over some of that line starts after its first word and ends before its last."""
    package = subject.package
    speeches = _speeches(package)
    if not speeches:
        raise Unavailable("the package holds no lip-sync line with a speaker and a length")
    listeners = [
        each
        for each in listed_shots(package)
        if each.shot.is_insert
        and each.shot.characters
        and package.timeline.placement_fault(each.shot) is None
    ]
    if not listeners:
        raise Unavailable("the package holds no cut-in that shows a character")
    issues = [
        issue
        for each in listeners
        for speech in speeches
        if (issue := _over_edge(package, each, speech)) is not None
    ]
    LOG.debug(
        "%d cut-ins of %d keep off the edges of the speech",
        len(listeners) - len(issues),
        len(listeners),
    )
    return issues


def _speeches(package: Package) -> list[_Speech]:
    found = []
    for line in package.narration:
        shot = package.shot(line.shot_id)
        length = line.spoken_s
        if (
            line.delivery_mode is not DeliveryMode.LIP_SYNC
            or line.speaker_ref is None
            or length is None
            or shot is None
            or shot.is_insert
        ):
            continue
        words = list(_WORD.finditer(line.text))
        if not words:
            continue
        start = package.timeline.start_of(shot)
        per_letter = length / len(line.text)
        found.append(
            _Speech(
                line,
                start,
                start + length,
                start + words[0].end() * per_letter,
                start + words[-1].start() * per_letter,
            )
        )
    return found


def _over_edge(package: Package, listed: ListedShot, speech: _Speech) -> Issue | None:
    shot = listed.shot
    if speech.line.speaker_ref in shot.characters:
        return None
    start = package.timeline.start_of(shot)
    end = package.timeline.end_of(shot)
    if end <= speech.start_s + EPSILON or start >= speech.end_s - EPSILON:
        return None
    if start < speech.first_ends_s - EPSILON:
        return _stray(
            listed,
            speech,
            "first",
            f"starts at {start:g} s, before the first word ends at {speech.first_ends_s:g} s",
        )
    if end > speech.last_starts_s + EPSILON:
        return _stray(
            listed,
            speech,
            "last",
            f"ends at {end:g} s, after the last word starts at {speech.last_starts_s:g} s",
        )
    return None


def _stray(listed: ListedShot, speech: _Speech, word: str, how: str) -> Issue:
    name = shown(listed.shot.id)
    speaker = shown(speech.line.speaker_ref or "")
    return Issue(
        path=f"{listed.path}.at_s",
        message=f"The cut-in {name} covers the {word} word of {speaker}'s line "
        f"{shown(speech.line.id)}; the lips of a speaker stay seen where the speech starts "
        "and where it ends.",
        quote=f"the cut-in {how}; the line plays from {speech.start_s:g} to {speech.end_s:g} s",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Move {name} inside the speech, from {speech.first_ends_s:g} s to "
        f"{speech.last_starts_s:g} s of the piece, or shorten it to fit there.",
    )
