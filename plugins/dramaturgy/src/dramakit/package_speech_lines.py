"""SHT-042: the narration line that a lip-sync shot names sits in that shot, lip-synced."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import NarrationLine, Shot
from dramakit.package_terms import AudioContent, DeliveryMode
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_LIPSYNC = AudioContent.SPEECH_LIPSYNC

# A line with its place in `narration`, as the export reads the list.
_Placed = tuple[int, NarrationLine]


class _Named(NamedTuple):
    """A lip-sync shot with its place in `shots` and the line it names."""

    place: int
    shot: Shot
    ref: str

    @property
    def path(self) -> str:
        return f"shots[{self.place}].speech_ref"


def speech_lines(subject: Subject) -> list[Issue]:
    """SHT-042: a lip-sync shot that names a line names one of its own, spoken in lip-sync.
    An id that no line has is PKG-002's, and a line named by two shots is SHT-032's.
    """
    package = subject.package
    lines = _by_id(package.narration)
    named = [
        _Named(place, shot, shot.speech_ref)
        for place, shot in enumerate(package.shots)
        if shot.audio_content is _LIPSYNC and shot.speech_ref is not None
    ]
    if not named:
        raise Unavailable("no lip-sync shot names a narration line")
    left_out = _repeats(package.shots) if subject.runs("package.speech_refs") else frozenset()
    issues = [
        issue
        for each in named
        if each.place not in left_out and each.ref in lines
        if (issue := _fault(each, lines[each.ref])) is not None
    ]
    LOG.debug("%s: %d lip-sync shots name a line not their own", package.package_id, len(issues))
    return issues


def _by_id(narration: Sequence[NarrationLine]) -> dict[str, _Placed]:
    found: dict[str, _Placed] = {}
    for place, line in enumerate(narration):
        found.setdefault(line.id, (place, line))
    return found


def _repeats(shots: Sequence[Shot]) -> frozenset[int]:
    """The shots that name a line which a shot before them names, as SHT-032 reads the list."""
    seen: set[str] = set()
    repeated: set[int] = set()
    for index, shot in enumerate(shots):
        if shot.speech_ref is None:
            continue
        if shot.speech_ref in seen:
            repeated.add(index)
        seen.add(shot.speech_ref)
    return frozenset(repeated)


def _fault(named: _Named, placed: _Placed) -> Issue | None:
    place, line = placed
    if line.shot_id != named.shot.id:
        return _elsewhere(named, place, line)
    if line.delivery_mode is not DeliveryMode.LIP_SYNC:
        return _spoken_over(named, place, line)
    return None


def _elsewhere(named: _Named, place: int, line: NarrationLine) -> Issue:
    shot_id = shown(named.shot.id)
    return Issue(
        named.path,
        f"Shot {shot_id} names the line {shown(line.id)}, which sits in shot "
        f"{shown(line.shot_id)}.",
        f"{named.path} is {shown(line.id)} and narration[{place}].shot_id is "
        f"{shown(line.shot_id)}, with the delivery {line.delivery_mode.value}; a lip-sync shot "
        "speaks a line that sits in it",
        FixKind.CREATIVE,
        f"Set speech_ref to the id of the lip-sync line of shot {shot_id}, or write that line "
        "if the shot has none.",
    )


def _spoken_over(named: _Named, place: int, line: NarrationLine) -> Issue:
    return Issue(
        named.path,
        f"Shot {shown(named.shot.id)} names the line {shown(line.id)}, which sits in the shot "
        "as a voice-over, not as a lip-sync line.",
        f"{named.path} is {shown(line.id)} and narration[{place}].delivery_mode is "
        f"{line.delivery_mode.value}; the voice of a lip-sync shot is a line in "
        f"{DeliveryMode.LIP_SYNC.value} delivery",
        FixKind.CREATIVE,
        "Make the line a lip_sync line, or take speech_ref out of the shot and let the shot "
        "carry the voice-over.",
    )
