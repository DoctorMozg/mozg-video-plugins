"""SHT-074 and SHT-075: a music video gives a share of its runtime, and every interlude of its
song, to pictures in which no face performs."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from itertools import pairwise
from typing import Final, NamedTuple

from dramakit.budget_common import num, percent, seconds
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package, Song
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown, spelling_key
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# The low end of the 20 to 30 % of runtime that music-video practice gives to story action.
# UNTESTED against a viewer.
STORY_SHARE_MIN: Final = 0.20
# A rest of the voice this long reads as an interlude, not a breath between lines. UNTESTED.
INTERLUDE_MIN_S: Final = 4.0
INTERLUDE: Final = "interlude"


class _Stretch(NamedTuple):
    """A stretch of the cut and the pictures on screen through it: the inserts that cover it, else
    the shot of the main line.
    """

    start_s: float
    end_s: float
    shown: tuple[ListedShot, ...]

    @property
    def performs(self) -> bool:
        return all(each.picture.shot.is_performance for each in self.shown)


class _Interlude(NamedTuple):
    """A stretch of the song without singing, the field that records it and how a message names
    it."""

    start_s: float
    end_s: float
    path: str
    told: str
    recorded: str


def story_share(subject: Subject) -> list[Issue]:
    """SHT-074: at least STORY_SHARE_MIN of the runtime shows pictures in which no face performs;
    an insert counts for the seconds it covers.
    """
    package = subject.package
    runtime = package.timeline.runtime_s
    if runtime <= EPSILON:
        raise Unavailable("the plan has no shot on the main line")
    if not any(each.picture.shot.is_performance for each in listed_shots(package)):
        raise Unavailable("no shot sings with the song or lip-syncs a line")
    performed = sum(each.end_s - each.start_s for each in _stretches(package) if each.performs)
    story = runtime - performed
    LOG.debug(
        "%s: %s of %s show no face that performs", package.package_id, num(story), num(runtime)
    )
    if story >= STORY_SHARE_MIN * runtime - EPSILON:
        return []
    return [_share_issue(runtime, story)]


def _share_issue(runtime: float, story: float) -> Issue:
    share, wanted = percent(round(story / runtime, 3)), percent(STORY_SHARE_MIN)
    lacking = round(STORY_SHARE_MIN * runtime - story, 2)
    return Issue(
        "shots",
        f"Of the {seconds(runtime)} of the music video, {seconds(round(story, 2))} ({share}) show "
        f"no face that performs, short of the {wanted} a music video gives to the story.",
        f"shots[].song_sync and shots[].audio_content make {num(round(runtime - story, 2))} s of "
        f"the {num(runtime)} s main line a performance, inserts counted for the seconds they "
        f"cover; the rest is {share}, and at least {wanted} is asked",
        FixKind.CREATIVE,
        f"Give {seconds(lacking)} more to pictures in which no face performs: story action, a "
        "place, or an insert over the singing; or keep the performance with a reason.",
    )


def interlude_story(subject: Subject) -> list[Issue]:
    """SHT-075: each interlude of the song, a section named so or a rest of the voice of
    INTERLUDE_MIN_S or more, shows at least one picture in which no face performs.
    """
    song = subject.brief.song
    if song is None:
        raise Unavailable("the brief records no song")
    interludes = _interludes(song)
    if not interludes:
        raise Unavailable(_no_interlude(song))
    package = subject.package
    stretches = _stretches(package)
    runtime = package.timeline.runtime_s
    issues = []
    for interlude in interludes:
        end = min(interlude.end_s, runtime)
        inside = [
            each
            for each in stretches
            if each.start_s < end - EPSILON and each.end_s > interlude.start_s + EPSILON
        ]
        if not inside:
            LOG.debug("%s plays after the cut ends", interlude.told)
        elif all(each.performs for each in inside):
            issues.append(_interlude_issue(interlude, inside))
    LOG.debug(
        "%s: %d of %d interludes hold no story", package.package_id, len(issues), len(interludes)
    )
    return issues


def _interludes(song: Song) -> list[_Interlude]:
    """The sections named interlude, then each rest of the voice between two sung stretches that
    is long enough and lies in no such section.
    """
    ends = [each.start_s for each in song.sections[1:]] + [song.length_s]
    named = [
        _Interlude(
            section.start_s,
            end,
            f"brief.song.sections[{place}]",
            f"The interlude {shown(section.name)}",
            f"brief.song.sections[{place}] is named {shown(section.name)}",
        )
        # A song with no sections has one end and nothing to pair it with.
        for place, (section, end) in enumerate(zip(song.sections, ends, strict=False))
        if not section.silent and INTERLUDE in spelling_key(section.name).split()
    ]
    rests = [
        _Interlude(
            before.to_s,
            after.from_s,
            f"brief.song.vocal_activity[{place}].to_s",
            f"The rest of the voice of {seconds(round(after.from_s - before.to_s, 2))}",
            f"brief.song.vocal_activity has no voice between {num(before.to_s)} s and "
            f"{num(after.from_s)} s, and a rest of {seconds(INTERLUDE_MIN_S)} or more is an "
            "interlude",
        )
        for place, (before, after) in enumerate(pairwise(song.vocal_activity or ()))
        if after.from_s - before.to_s >= INTERLUDE_MIN_S - EPSILON
    ]
    return named + [rest for rest in rests if not _overlaps_any(rest, named)]


def _overlaps_any(rest: _Interlude, named: Sequence[_Interlude]) -> bool:
    return any(
        each.start_s < rest.end_s - EPSILON and each.end_s > rest.start_s + EPSILON
        for each in named
    )


def _no_interlude(song: Song) -> str:
    if song.vocal_activity is None:
        return "the song has no section named interlude, and nobody measured where its voice rests"
    return (
        "the song has no section named interlude and no rest of the voice of "
        f"{seconds(INTERLUDE_MIN_S)} or more"
    )


def _interlude_issue(interlude: _Interlude, inside: Sequence[_Stretch]) -> Issue:
    ids = and_list(list(dict.fromkeys(shown(each.shot.id) for s in inside for each in s.shown)))
    span = f"{seconds(interlude.start_s)} to {seconds(interlude.end_s)}"
    return Issue(
        interlude.path,
        f"{interlude.told}, {span} of the song, shows only shots in which a face performs "
        f"({ids}), so the break in the singing holds no story.",
        f"{interlude.recorded}; every picture from {num(interlude.start_s)} s to "
        f"{num(interlude.end_s)} s performs (shots[].song_sync or shots[].audio_content "
        f"speech_lipsync): {ids}",
        FixKind.CREATIVE,
        "Play a picture in which no face performs in the interlude: story action, a place, or "
        "an insert over the performance; or keep the performance with a reason.",
    )


def _stretches(package: Package) -> list[_Stretch]:
    """The cut split wherever a shot starts or ends, each stretch with the pictures it shows."""
    timeline = package.timeline
    runtime = timeline.runtime_s
    placed = [each for each in listed_shots(package) if timeline.placement_fault(each.shot) is None]
    spans = [(each, timeline.start_of(each.shot), timeline.end_of(each.shot)) for each in placed]
    # An insert may reach past the end of the cut, where nothing plays.
    bounds = (min(max(mark, 0.0), runtime) for _, begin, until in spans for mark in (begin, until))
    marks = sorted({0.0, runtime, *bounds})
    stretches = []
    for start, end in pairwise(marks):
        if end - start <= EPSILON:
            continue
        middle = (start + end) / 2
        playing = [each for each, begin, until in spans if begin <= middle < until]
        covering = tuple(each for each in playing if each.shot.is_insert)
        under = tuple(each for each in playing if not each.shot.is_insert)
        stretches.append(_Stretch(start, end, covering or under))
    return stretches
