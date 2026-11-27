"""SHT-023: a footage shot is cut inside its clip, lasts as planned and claims only real sound."""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import Clip, Shot
from dramakit.package_terms import AudioContent, Origin
from dramakit.subject import Subject, Unavailable
from dramakit.text import MAX_MESSAGE, shown

LOG = logging.getLogger(__name__)

# A duration is written at best to the millisecond, so an out point that close to the end is on it,
# and a stretch that close to the planned length has it.
RANGE_SLACK_S = 0.001


class _Cut(NamedTuple):
    """A footage shot that gives both points, with its place in `shots`."""

    place: int
    shot: Shot
    in_s: float
    out_s: float

    @property
    def path(self) -> str:
        return f"shots[{self.place}]"


class _Source(NamedTuple):
    """The clip a shot is cut from, with its place in `footage`."""

    place: int
    clip: Clip


def ranges_inside_clips(subject: Subject) -> list[Issue]:
    """SHT-023: a footage shot starts at 0 or later, ends after it starts and inside its clip."""
    package = subject.package
    footage = [
        (place, shot) for place, shot in enumerate(package.shots) if shot.origin is Origin.FOOTAGE
    ]
    if not footage:
        raise Unavailable("no shot of the package comes from footage")
    cuts = [
        _Cut(place, shot, shot.in_s, shot.out_s)
        for place, shot in footage
        if shot.in_s is not None and shot.out_s is not None
    ]
    if not cuts:
        raise Unavailable("no footage shot gives both an in point and an out point")
    sources = _sources_by_id(package.footage)
    issues = [issue for cut in cuts for issue in _faults(cut, _source_of(cut.shot, sources))]
    LOG.debug("%d faults among the ranges of %d footage shots", len(issues), len(cuts))
    return issues


def _sources_by_id(clips: tuple[Clip, ...]) -> dict[str, _Source]:
    found: dict[str, _Source] = {}
    for place, clip in enumerate(clips):
        found.setdefault(clip.id, _Source(place, clip))
    return found


def _source_of(shot: Shot, sources: dict[str, _Source]) -> _Source | None:
    return None if shot.clip_id is None else sources.get(shot.clip_id)


def _faults(cut: _Cut, source: _Source | None) -> list[Issue]:
    issues = _point_faults(cut, source)
    # A stretch that is not inside its clip is mended first, and its length says nothing yet.
    if not issues:
        issues.extend(_unplanned_length(cut))
    if source is not None and _claims_missing_sound(cut, source):
        issues.append(_no_sound(cut, source))
    return issues


def _point_faults(cut: _Cut, source: _Source | None) -> list[Issue]:
    issues: list[Issue] = []
    if cut.in_s < 0:
        issues.append(_before_start(cut))
    if cut.out_s <= cut.in_s:
        issues.append(_not_after(cut))
    if source is not None and cut.out_s > source.clip.duration_s + RANGE_SLACK_S:
        issues.append(_past_end(cut, source))
    return issues


def _unplanned_length(cut: _Cut) -> list[Issue]:
    stretch, planned = cut.out_s - cut.in_s, cut.shot.planned_s
    if abs(stretch - planned) <= RANGE_SLACK_S:
        return []
    return [_stretch_off_plan(cut, stretch, planned)]


def _claims_missing_sound(cut: _Cut, source: _Source) -> bool:
    return source.clip.has_audio is False and cut.shot.audio_content is not AudioContent.NONE


def _seconds(value: float) -> str:
    return f"{value:g} s"


def _before_start(cut: _Cut) -> Issue:
    shot = shown(cut.shot.id, MAX_MESSAGE)
    return Issue(
        path=f"{cut.path}.in_s",
        message=f"The in point of {shot} is {_seconds(cut.in_s)}, which is before "
        "the start of its clip.",
        quote=f"{cut.path}.in_s is {cut.in_s:g}; an in point must be 0 or later",
        fix_kind=FixKind.CREATIVE,
        suggested_fix="Choose an in point of 0 s or later inside the clip.",
    )


def _not_after(cut: _Cut) -> Issue:
    shot = shown(cut.shot.id, MAX_MESSAGE)
    return Issue(
        path=f"{cut.path}.out_s",
        message=f"The out point of {shot} is {_seconds(cut.out_s)}, which is not "
        f"after its in point at {_seconds(cut.in_s)}.",
        quote=f"{cut.path}.out_s is {cut.out_s:g} and {cut.path}.in_s is {cut.in_s:g}; the in "
        "point must come before the out point",
        fix_kind=FixKind.CREATIVE,
        suggested_fix="Choose an out point after the in point, or swap the two points if they "
        "were entered the wrong way round.",
    )


def _past_end(cut: _Cut, source: _Source) -> Issue:
    duration = source.clip.duration_s
    shot = shown(cut.shot.id, MAX_MESSAGE)
    clip = shown(source.clip.id, MAX_MESSAGE)
    return Issue(
        path=f"{cut.path}.out_s",
        message=f"The out point of {shot} is {_seconds(cut.out_s)}, which is past "
        f"the end of its clip {clip}, {_seconds(duration)} long.",
        quote=f"{cut.path}.out_s is {cut.out_s:g} and footage[{source.place}].duration_s is "
        f"{duration:g}; the out point must not pass the end of the clip",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"End the shot at {_seconds(duration)} or earlier, or cut it from a longer "
        "clip.",
    )


def _stretch_off_plan(cut: _Cut, stretch: float, planned: float) -> Issue:
    shot = shown(cut.shot.id, MAX_MESSAGE)
    shorter = stretch < planned
    effect = "so the clip gives less than the shot plays" if shorter else "so the cut plays longer"
    return Issue(
        path=f"{cut.path}.out_s",
        message=f"The stretch of {shot} lasts {_seconds(stretch)} and the shot is planned for "
        f"{planned} s, {effect}.",
        quote=f"{cut.path}.out_s less {cut.path}.in_s is {stretch:g} and {cut.path}.planned_s is "
        f"{planned}; the cut plays the whole stretch, so the two lengths must agree",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"End the stretch at {_seconds(cut.in_s + planned)}, or plan the shot for "
        "the whole seconds the stretch lasts.",
    )


def _no_sound(cut: _Cut, source: _Source) -> Issue:
    shot = shown(cut.shot.id, MAX_MESSAGE)
    clip = shown(source.clip.id, MAX_MESSAGE)
    sound = cut.shot.audio_content.value
    return Issue(
        path=f"{cut.path}.audio_content",
        message=f"The shot {shot} claims the sound {sound} from its clip {clip}, which has no "
        "audio.",
        quote=f"{cut.path}.audio_content is {sound} and footage[{source.place}].has_audio is "
        "false; a clip without a sound stream gives none",
        fix_kind=FixKind.CREATIVE,
        suggested_fix="Set audio_content to none, or cut the shot from a clip that has sound.",
    )
