"""SHT-084 and SHT-085: a package holds the inserts its brief asks for, and each insert starts on a
moment the piece marks."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass

from dramakit.audio_timing import line_starts
from dramakit.families import InsertFloors
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Prop, Shot
from dramakit.package_terms import Inserts
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.speech_words import sentences
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown
from dramakit.tolerance import EPSILON, whole_below

LOG = logging.getLogger(__name__)

# How many words of a scene's voice the fix of SHT-084 names; more would be a list to obey.
MAX_NAMED = 3
_ARTICLE = re.compile(r"(?:the|a|an)\s+", re.IGNORECASE)
# The last word of a long prop name is the noun the voice is likely to use, if it has some body.
_NOUN_LETTERS = 3


@dataclass(frozen=True)
class _Anchor:
    """A moment of the piece an insert may land on: a point, or a stretch for a key action."""

    start_s: float
    end_s: float
    what: str

    def distance_to(self, at_s: float) -> float:
        if self.start_s <= at_s <= self.end_s:
            return 0.0
        return min(abs(at_s - self.start_s), abs(at_s - self.end_s))


@dataclass(frozen=True)
class _Named:
    """A prop the voice names: the main-line shot its line plays over, the words as the line says
    them, and the seconds into that shot where they start.
    """

    shot: Shot
    words: str
    at_s: float


def insert_floor(subject: Subject) -> list[Issue]:
    """SHT-084: `key_moments` asks one insert over each scene whose main line plays `scene_s` or
    more, `dense` one for every `every_s` of the main line; `none` asks nothing.
    """
    floors = _floors_of(subject)
    package = subject.package
    if not package.timeline.main_line:
        raise Unavailable("the package holds no shot on the main line")
    asked = package.brief.inserts
    if asked is Inserts.NONE:
        return []
    held = _inserts_by_scene(package)
    if asked is Inserts.DENSE:
        issues = _dense_shortfall(package, floors, sum(held.values()))
    else:
        issues = _scene_shortfalls(package, floors, held, _named_in_lines(package))
    LOG.debug("inserts asked %s: %d shortfalls", asked.value, len(issues))
    return issues


def insert_anchors(subject: Subject) -> list[Issue]:
    """SHT-085: an insert starts within `anchor_s` of a break of the voice, a hit of the song or a
    key action; an insert with no anchor shot to sit over is the form rule's.
    """
    floors = _floors_of(subject)
    package = subject.package
    placed = [
        each
        for each in listed_shots(package)
        if each.shot.is_insert and package.timeline.placement_fault(each.shot) is None
    ]
    if not placed:
        raise Unavailable("the package holds no insert")
    anchors = _anchors(package)
    issues = []
    for each in placed:
        at_s = package.timeline.start_of(each.shot)
        near = min(anchors, key=lambda anchor: anchor.distance_to(at_s), default=None)
        if near is None or near.distance_to(at_s) > floors.anchor_s + EPSILON:
            issues.append(_stray(each, at_s, near, floors))
    LOG.debug("%d of %d inserts land on no anchor", len(issues), len(placed))
    return issues


def _floors_of(subject: Subject) -> InsertFloors:
    floors = subject.params.inserts
    if floors is None:
        raise Unavailable("the family table holds no insert row")
    return floors


def _inserts_by_scene(package: Package) -> dict[str, int]:
    """How many inserts lie over each scene, by the scene of the shot an insert is anchored to."""
    held: dict[str, int] = {}
    for shot in package.shots:
        anchor = package.shot(shot.insert_over) if shot.insert_over is not None else None
        if anchor is not None:
            held[anchor.scene_id] = held.get(anchor.scene_id, 0) + 1
    return held


def _scene_shortfalls(
    package: Package, floors: InsertFloors, held: dict[str, int], named: list[_Named]
) -> list[Issue]:
    first: dict[str, ListedShot] = {}
    seconds: dict[str, float] = {}
    for each in listed_shots(package):
        if not each.shot.is_insert:
            first.setdefault(each.shot.scene_id, each)
            seconds[each.shot.scene_id] = seconds.get(each.shot.scene_id, 0) + each.shot.planned_s
    return [
        _scene_without(
            first[scene], length, floors, [each for each in named if each.shot.scene_id == scene]
        )
        for scene, length in seconds.items()
        if length >= floors.scene_s - EPSILON and not held.get(scene)
    ]


def _dense_shortfall(package: Package, floors: InsertFloors, held: int) -> list[Issue]:
    runtime = package.timeline.runtime_s
    needed = whole_below(runtime / floors.every_s)
    if held >= needed:
        return []
    return [
        Issue(
            path="brief.inserts",
            message=f"The main line plays {runtime:g} s and holds {held} "
            f"{'insert' if held == 1 else 'inserts'}; the brief asks for dense inserts, "
            f"{needed} here, one for every {floors.every_s:g} s.",
            quote=f"brief.inserts is 'dense'; the main line lasts {runtime:g} s and {held} shots "
            "have insert_over",
            fix_kind=FixKind.CREATIVE,
            suggested_fix=f"Add {counted(needed - held, 'insert')} at breaks of the voice, hits of "
            "the song or key actions, or ask for fewer in the brief.",
        )
    ]


def _scene_without(
    first: ListedShot, length: float, floors: InsertFloors, named: list[_Named]
) -> Issue:
    scene = shown(first.shot.scene_id)
    fix = f"Add an insert over a shot of {scene} at a break of the voice, a hit of the song or "
    fix += "the key action, or ask for none in the brief."
    if named:
        fix = _fix_on_words(named)
    return Issue(
        path=first.path,
        message=f"Scene {scene} plays {length:g} s of the main line and holds no insert; the "
        f"brief asks for key moments, one over each scene of {floors.scene_s:g} s or more.",
        quote=f"brief.inserts is 'key_moments'; the main line of scene {scene} lasts "
        f"{length:g} s and no shot has insert_over on a shot of it",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=fix,
    )


def _fix_on_words(named: list[_Named]) -> str:
    """The inserts to add, each on a word of the voice that names a prop of the scene."""
    told = sorted(named, key=lambda each: (each.shot.order, each.at_s))[:MAX_NAMED]
    places = ", ".join(
        f"over {each.shot.id} at {each.at_s:g} s for '{each.words}'" for each in told
    )
    return f"Add an insert tied to a word the voice names: {places}; or ask for none in the brief."


def _anchors(package: Package) -> list[_Anchor]:
    anchors = [*_voice_breaks(package), *_named_words(package), *_song_hits(package)]
    timeline = package.timeline
    for shot in timeline.main_line:
        start = timeline.start_of(shot)
        if shot.key is not None or shot.causal_beats:
            anchors.append(_Anchor(start, start + shot.planned_s, "a key action"))
        if shot.event_s is not None:
            anchors.append(_Anchor(start + shot.event_s, start + shot.event_s, "a key action"))
    return anchors


def _named_words(package: Package) -> Iterable[_Anchor]:
    """The seconds where a voice line names a prop of the package, on the timeline of the piece."""
    for each in _named_in_lines(package):
        at = package.timeline.start_of(each.shot) + each.at_s
        yield _Anchor(at, at, "a word the voice names")


def _named_in_lines(package: Package) -> list[_Named]:
    """Each prop a main-line voice line names, once per line, where its words start: spread over
    the line by letters like the sentence breaks.
    """
    found: list[_Named] = []
    for line in package.narration:
        shot = package.shot(line.shot_id)
        spoken = line.spoken_s
        if shot is None or shot.is_insert or spoken is None or not line.text:
            continue
        for prop in package.props:
            hit = _first_mention(prop, line.text)
            if hit is not None:
                found.append(
                    _Named(shot, hit.group(0), round(spoken * hit.start() / len(line.text), 3))
                )
    return found


def _first_mention(prop: Prop, text: str) -> re.Match[str] | None:
    """The earliest whole-word mention of the prop: its name without an article, else the last
    word of the name.
    """
    name = _ARTICLE.sub("", prop.name.strip(), count=1)
    candidates = [name]
    last = name.split()[-1] if name.split() else ""
    if last != name and len(last) >= _NOUN_LETTERS:
        candidates.append(last)
    hits = [
        found
        for each in candidates
        if (found := re.search(rf"\b{re.escape(each)}\b", text, re.IGNORECASE)) is not None
    ]
    return min(hits, key=lambda found: found.start(), default=None)


def _voice_breaks(package: Package) -> Iterable[_Anchor]:
    """The end of each voice line and the sentence breaks inside it, spread over the line by the
    letters of its text. A line plays where the lines before it on its shot have ended, which is
    where the export puts its stem.
    """
    for line, offset in zip(package.narration, line_starts(package.narration), strict=True):
        shot = package.shot(line.shot_id)
        length = line.spoken_s
        if shot is None or shot.is_insert or length is None or offset is None:
            continue
        start = package.timeline.start_of(shot) + offset
        parts = [part for part in sentences(line.text) if part.strip()]
        total = sum(len(part) for part in parts)
        if not total:
            continue
        spoken = 0
        for part in parts:
            spoken += len(part)
            at = start + length * spoken / total
            yield _Anchor(at, at, "a break of the voice")


def _song_hits(package: Package) -> Iterable[_Anchor]:
    """The hits of the song; without them the starts of its sections with music stand in."""
    song = package.brief.song
    if song is None:
        return
    if song.hits_s:
        starts = list(song.hits_s)
    else:
        starts = [each.start_s for each in song.sections if not each.silent and each.start_s > 0]
    for at in starts:
        yield _Anchor(at, at, "a hit of the song")


def _stray(listed: ListedShot, at_s: float, near: _Anchor | None, floors: InsertFloors) -> Issue:
    name = shown(listed.shot.id)
    start = f"shots[].at_s is {listed.shot.at_s:g} over {shown(listed.shot.insert_over or '')}, "
    start += f"so the insert starts at {at_s:g} s of the piece; "
    if near is None:
        quote = start + "the piece marks no break of the voice, hit of the song or key action"
        fix = f"Give {name} a moment to land on, such as a line of narration or a key shot, or "
        fix += "record the reason for it."
    else:
        where = f"{near.start_s:g} s"
        quote = start + f"the nearest anchor lies at {where} ({near.what}), "
        quote += f"more than {floors.anchor_s:g} s away"
        fix = f"Move {name} to {where} of the piece, or give the moment a reason."
    return Issue(
        path=f"{listed.path}.at_s",
        message=f"Insert {name} starts at {at_s:g} s, on no break of the voice, hit of the song "
        "or key action.",
        quote=quote,
        fix_kind=FixKind.CREATIVE,
        suggested_fix=fix,
    )
