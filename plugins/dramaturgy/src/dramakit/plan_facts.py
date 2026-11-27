"""The story facts resolve: one id each, a beat that exists, a bible record once bound, and a
replacement that the story establishes later.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.package import Fact, Package
from dramakit.package_ids import IdGroup, Reference, dangling, repeated
from dramakit.package_staged import is_written
from dramakit.plan_story import PlacedBeat, in_time_order
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_BIBLE = ("characters", "locations", "props")


def story_facts(subject: Subject) -> list[Issue]:
    """Every way a fact of the script map fails to resolve, in the order of the checks."""
    package = subject.package
    if not package.script.facts:
        raise Unavailable("the script map lists no fact")
    issues = [
        *repeated([IdGroup("script.facts", "fact", package.script.facts)], "the facts"),
        *dangling(_beats_named(package)),
        *dangling(_subjects_bound(package)),
        *dangling(_replacements_named(package)),
        *_replaced_too_early(package),
    ]
    LOG.debug("%s: %d facts fail to resolve", package.package_id, len(issues))
    return issues


def _beats_named(package: Package) -> Iterator[Reference]:
    known = tuple(beat.id for beat in package.script.beats)
    for index, fact in enumerate(package.script.facts):
        yield Reference(
            f"script.facts[{index}].beat_id",
            f"Fact {shown(fact.id)} is established in the beat",
            fact.beat_id,
            known,
            "script.beats[].id",
        )


def _subjects_bound(package: Package) -> Iterator[Reference]:
    """drama-bible binds a subject, so before the bible is written there is nothing to bind to."""
    if not all(is_written(package, part) for part in _BIBLE):
        return
    known = tuple(
        record.id
        for records in (package.characters, package.locations, package.props)
        for record in records
    )
    for index, fact in enumerate(package.script.facts):
        if fact.subject_id is not None:
            yield Reference(
                f"script.facts[{index}].subject_id",
                f"Fact {shown(fact.id)} is about",
                fact.subject_id,
                known,
                "characters[].id, locations[].id and props[].id",
            )


def _replacements_named(package: Package) -> Iterator[Reference]:
    known = tuple(fact.id for fact in package.script.facts)
    for index, fact in enumerate(package.script.facts):
        if fact.superseded_by is not None:
            yield Reference(
                f"script.facts[{index}].superseded_by",
                f"Fact {shown(fact.id)} is replaced by the fact",
                fact.superseded_by,
                known,
                "script.facts[].id",
            )


def _replaced_too_early(package: Package) -> Iterator[Issue]:
    """A replacement comes later: in a beat that starts later, or after it in the same beat. A fact
    or beat that is not there is the finding of another part of the check and is passed over here.
    """
    beats: dict[str, tuple[int, PlacedBeat]] = {}
    for rank, placed in enumerate(in_time_order(package)):
        beats.setdefault(placed.beat.id, (rank, placed))
    facts = package.script.facts
    first: dict[str, int] = {}
    for position, fact in enumerate(facts):
        first.setdefault(fact.id, position)
    for position, fact in enumerate(facts):
        named = first.get(fact.superseded_by or "")
        if named is None or fact.beat_id not in beats or facts[named].beat_id not in beats:
            continue
        (rank, beat), (other_rank, other) = beats[fact.beat_id], beats[facts[named].beat_id]
        if (other_rank, named) <= (rank, position):
            yield _too_early(position, fact, beat, other)


def _too_early(position: int, fact: Fact, beat: PlacedBeat, other: PlacedBeat) -> Issue:
    where, replaced = f"script.facts[{position}].superseded_by", shown(fact.id)
    replacement = shown(fact.superseded_by or "")
    if beat.beat.id == other.beat.id:
        condition = (
            f"{where} is {replacement}, which beat {shown(beat.beat.id)} lists "
            f"no later than {replaced}"
        )
    else:
        condition = (
            f"{where} is {replacement}, of beat {shown(other.beat.id)} at "
            f"{other.beat.start_s:g} s; {replaced} is of beat {shown(beat.beat.id)} at "
            f"{beat.beat.start_s:g} s"
        )
    return Issue(
        where,
        f"Fact {replaced} is replaced by {replacement}, which the story does not establish "
        "after it.",
        condition,
        FixKind.CREATIVE,
        f"Name a fact that the story establishes after {replaced}, or move {replacement} later.",
    )
