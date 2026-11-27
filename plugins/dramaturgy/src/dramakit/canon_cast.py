"""CAN-001, CAN-006 and CAN-011: an episode's cast and brief held to the canon of its series."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass, fields

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Kind
from dramakit.list_words import and_list
from dramakit.package import Brief, Character, Package
from dramakit.package_staged import is_written
from dramakit.series_anchors import StateAnchors, anchors_of
from dramakit.series_model import Bible, SeriesCharacter
from dramakit.series_subject import CanonFacts, moment_text
from dramakit.series_terms import CastStatus
from dramakit.shot_list import listed_shots
from dramakit.subject import Subject
from dramakit.text import counted, shown
from dramakit.vocab_cast import name_key

LOG = logging.getLogger(__name__)

# The standings in which a character may not appear in an episode set after them.
_GONE = (CastStatus.DEAD, CastStatus.EXITED)
GONE_FIX = (
    "Take the character out of the episode, set the episode at a story time before they left, "
    "or propose a retcon to the owner."
)
FIELD_FIX = "Copy the bible's value, or propose to the owner a state of the character that has it."
FORMAT_FIX = "Copy the bible's value into the brief, or ask the owner to edit the bible."


@dataclass(frozen=True)
class _Appearance:
    """Where an episode uses a character: the first place, and how it uses them."""

    path: str
    uses: tuple[str, ...]


def gone_cast(subject: Subject) -> list[Issue]:
    """CAN-001: no character who is dead or has exited at the episode's story time is cast, seen
    or heard. An exited character the episode's own delta brings back may appear; a dead one
    returns only through a retcon or an earlier story time, which the canon index reads already.
    """
    canon = subject.series
    package = subject.package
    returning = _returning(package)
    leaving = _leaving(package)
    issues: list[Issue] = []
    for character in canon.bible.cast:
        status = canon.index.status_of(character.id, canon.start)
        if status not in _GONE:
            continue
        if status is CastStatus.EXITED and character.id in returning:
            LOG.debug("%s returns in episode %d", character.id, canon.episode)
            continue
        if character.id in leaving and _marked_at_start(canon, character):
            LOG.debug("%s leaves in episode %d, which records it", character.id, canon.episode)
            continue
        appearance = _appearance(subject, character)
        if appearance is not None:
            issues.append(_gone(canon, character, status, appearance))
    return issues


def _returning(package: Package) -> frozenset[str]:
    if not is_written(package, "series_delta") or package.series_delta is None:
        return frozenset()
    return frozenset(each.subject for each in package.series_delta.returns)


def _leaving(package: Package) -> frozenset[str]:
    if not is_written(package, "series_delta") or package.series_delta is None:
        return frozenset()
    return frozenset(each.subject for each in package.series_delta.exits)


def _marked_at_start(canon: CanonFacts, character: SeriesCharacter) -> bool:
    """Whether the bible's mark of the character begins as the episode does, which is how a
    closed episode that records the exit reads back from the bible."""
    held = [mark for mark in character.status if mark.from_story_time <= canon.start]
    return bool(held) and max(mark.from_story_time for mark in held) >= canon.start


def _appearance(subject: Subject, character: SeriesCharacter) -> _Appearance | None:
    places: list[tuple[str, str]] = []
    package = subject.package
    for place, cast in enumerate(package.characters):
        if cast.id == character.id:
            places.append((f"characters[{place}]", "casts them"))
    if is_written(package, "shots"):
        shots = [
            each.path for each in listed_shots(package) if character.id in each.shot.characters
        ]
        places.extend((path, counted(len(shots), "shot")) for path in shots[:1])
    if is_written(package, "narration"):
        lines = [
            f"narration[{position}].speaker_ref"
            for position, line in enumerate(package.narration)
            if line.speaker_ref == character.id
        ]
        places.extend((path, counted(len(lines), "narration line")) for path in lines[:1])
    cues = _cues(subject, character)
    places.extend((path, counted(len(cues), "speaker cue")) for path in cues[:1])
    if not places:
        return None
    uses = [use if use == "casts them" else f"names them in {use}" for _, use in places]
    return _Appearance(places[0][0], tuple(uses))


def _cues(subject: Subject, character: SeriesCharacter) -> list[str]:
    if subject.fountain is None:
        return []
    names = {name_key(character.id), name_key(character.name)}
    return [
        subject.script.where(element.line)
        for element in subject.script.elements
        if element.kind is Kind.CHARACTER and name_key(element.text) in names
    ]


def _gone(
    canon: CanonFacts, character: SeriesCharacter, status: CastStatus, used: _Appearance
) -> Issue:
    when = moment_text(canon.start)
    standing = "is dead" if status is CastStatus.DEAD else "has left the story"
    return Issue(
        used.path,
        f"{shown(character.name)} {standing} as of {when} in the bible of "
        f"{canon.bible.series_id}, and episode {canon.episode}, which starts then, "
        f"{and_list(list(used.uses))}.",
        f"the bible marks {character.id} {status.value} as of {when}; {used.path} uses them",
        FixKind.CREATIVE,
        GONE_FIX,
    )


def cast_fields(subject: Subject) -> list[Issue]:
    """CAN-006: each character the bible holds keeps, in the episode, the name, anchors, voice
    and height the bible gives; a field the bible leaves unset is the episode's to fill, and a
    hair or outfit may be that of the state the character is in as the episode starts.
    """
    canon = subject.series
    issues: list[Issue] = []
    for place, cast in enumerate(subject.package.characters):
        held = canon.bible.character(cast.id)
        if held is None:
            continue
        state = anchors_of(canon.index.state_of(held.id, canon.start), held)
        for path, kept, written in character_fields(held.character, cast):
            if kept is None or written == kept:
                continue
            if _state_explains(path, written, state):
                continue
            issues.append(_field_differs(canon, f"characters[{place}].{path}", kept, written))
    return issues


def _state_explains(path: str, written: object, anchors: StateAnchors) -> bool:
    field = path.rpartition(".")[2]
    return written is not None and written == anchors.set.get(field)


def character_fields(held: Character, cast: Character) -> Iterator[tuple[str, object, object]]:
    """Each field the rule compares by its path in a character, as the bible keeps it and as the
    episode writes it."""
    yield "name", held.name, cast.name
    yield "height_cm", held.height_cm, cast.height_cm
    for group in ("identity_anchors", "voice"):
        kept, written = getattr(held, group), getattr(cast, group)
        if kept is None:
            continue
        for each in fields(kept):
            name = each.name
            mine = None if written is None else getattr(written, name)
            yield f"{group}.{name}", getattr(kept, name), mine


def _field_differs(canon: CanonFacts, path: str, kept: object, written: object) -> Issue:
    has = "nothing" if written is None else _value(written)
    return Issue(
        path,
        f"The episode writes {path} as {has}, and the bible of {canon.bible.series_id} has "
        f"{_value(kept)} with no state of the character that changes it.",
        f"{path} is {has}; the bible has {_value(kept)}",
        FixKind.MECHANICAL,
        FIELD_FIX,
    )


def _value(value: object) -> str:
    if isinstance(value, str):
        return shown(value)
    return f"{value:g}" if isinstance(value, float) else str(value)


def series_format(subject: Subject) -> list[Issue]:
    """CAN-011: the brief keeps the style and the format the bible sets for every episode."""
    canon = subject.series
    issues = [
        _brief_differs(canon, field, kept, written)
        for field, kept, written in _brief_fields(canon.bible, subject.brief)
        if kept is not None and written != kept
    ]
    band = canon.bible.format.runtime_band
    runtime = subject.brief.runtime_s
    if not band.min_s <= runtime <= band.max_s:
        issues.append(
            Issue(
                "brief.runtime_s",
                f"The episode runs {runtime:g} s, outside the {band.min_s:g}-{band.max_s:g} s "
                f"band of {canon.bible.series_id}.",
                f"brief.runtime_s is {runtime:g}; the bible's runtime_band is "
                f"{band.min_s:g} to {band.max_s:g}",
                FixKind.CREATIVE,
                "Fit the episode into the series' runtime band, or ask the owner to edit it.",
            )
        )
    return issues


def _brief_fields(bible: Bible, brief: Brief) -> Iterator[tuple[str, object, object]]:
    style, form = bible.style, bible.format
    yield "style_line", style.style_line, brief.style_line
    yield "palette", style.palette, brief.palette
    yield "style_family", style.style_family, brief.style_family
    yield "family", form.family, brief.family
    yield "structure_template", form.structure_template, brief.structure_template
    yield "platform", form.platform, brief.platform
    yield "aspect_ratio", form.aspect_ratio, brief.aspect_ratio
    yield "resolution", form.resolution, brief.resolution


def _brief_differs(canon: CanonFacts, field: str, kept: object, written: object) -> Issue:
    path = f"brief.{field}"
    has = "nothing" if written is None else _value(written)
    return Issue(
        path,
        f"The brief gives {field} as {has}, and the bible of {canon.bible.series_id} sets "
        f"{_value(kept)} for every episode.",
        f"{path} is {has}; the bible has {_value(kept)}",
        FixKind.MECHANICAL,
        FORMAT_FIX,
    )
