"""CAN-008, CAN-009 and CAN-010: real people, characters borrowed from another series and the day
count of a footage series, held to the canon of the episode's series."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.canon_cast import character_fields
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Character, Package
from dramakit.package_staged import is_written
from dramakit.package_terms import Origin
from dramakit.series_loader import SeriesBibleError
from dramakit.series_model import SeriesCharacter
from dramakit.series_subject import CanonFacts, load_bible, moment_text
from dramakit.series_terms import SeriesKind
from dramakit.shot_list import listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown

LOG = logging.getLogger(__name__)

# The shots that make a new picture of whoever they show; footage shows what was filmed.
_MADE = (Origin.GENERATED, Origin.STILL)


def person_consent(subject: Subject) -> list[Issue]:
    """CAN-008: no plate, upload or generated take of a real person whose consent the bible does
    not record."""
    canon = subject.series
    people = [each for each in canon.bible.cast if each.person is not None]
    if not people:
        raise Unavailable("no character of the bible is a real person")
    issues: list[Issue] = []
    for person in people:
        if person.person is not None and person.person.consent is not None:
            continue
        uses = _likenesses(canon, subject.package, person.id)
        if uses:
            issues.append(_no_consent(canon, person, uses))
    return issues


def _likenesses(canon: CanonFacts, package: Package, person: str) -> list[tuple[str, str]]:
    """Where the episode has a picture of the person: each asset of theirs, then the first shot
    made of them."""
    plates = {each.id: each.subject for each in canon.bible.library.plates}
    assets = [
        f"assets[{place}]"
        for place, asset in enumerate(package.assets)
        if asset.subject_id == person or plates.get(str(asset.plate_id)) == person
    ]
    found = [(path, counted(len(assets), "asset")) for path in assets[:1]]
    if is_written(package, "shots"):
        made = [
            each.path for each in listed_shots(package, *_MADE) if person in each.shot.characters
        ]
        found.extend((path, counted(len(made), "generated shot")) for path in made[:1])
    return found


def _no_consent(canon: CanonFacts, person: SeriesCharacter, uses: list[tuple[str, str]]) -> Issue:
    path = uses[0][0]
    named = and_list([what for _, what in uses])
    return Issue(
        path,
        f"{shown(person.name)} is a real person with no consent recorded in the bible of "
        f"{canon.bible.series_id}, and episode {canon.episode} makes pictures of them: {named}.",
        f"the bible's person of {person.id} has no consent; {path} shows them",
        FixKind.CREATIVE,
        "Record the person's consent in the bible in their own words, or take them out.",
    )


def shared_identity(subject: Subject) -> list[Issue]:
    """CAN-009: a character the episode borrows from another series is the one its owner's bible
    holds, read at the sha256 the borrowing bible pinned."""
    canon = subject.series
    borrowed = [
        (place, held)
        for place, cast in enumerate(subject.package.characters)
        if (held := canon.bible.character(cast.id)) is not None and held.shared is not None
    ]
    if not borrowed:
        raise Unavailable("the episode casts no character borrowed from another series")
    issues: list[Issue] = []
    for place, held in borrowed:
        issues.extend(_borrowed_faults(canon, f"characters[{place}]", held))
    return issues


def _borrowed_faults(canon: CanonFacts, path: str, held: SeriesCharacter) -> Iterator[Issue]:
    shared = held.shared
    if shared is None:
        return
    owner_path = canon.path.parent / shared.bible
    try:
        sha256, owner = load_bible(owner_path, f"the shared entry of {held.id} names")
    except SeriesBibleError as error:
        yield _borrowed(path, f"the bible that lends {held.id} cannot be read: {error}", str(error))
        return
    if owner.series_id != shared.series_id:
        what = f"{owner_path} is the bible of {owner.series_id}, not of {shared.series_id}"
        yield _borrowed(path, what, what)
        return
    if sha256 != shared.bible_sha:
        LOG.info("the bible of %s changed since %s was pinned", owner.series_id, held.id)
        yield _borrowed(
            path,
            f"the bible of {owner.series_id} changed since {held.id} was borrowed from it, so "
            "the borrowed identity cannot be held against it",
            f"{owner_path} has the sha256 {sha256}; the shared entry pins {shared.bible_sha}",
        )
        return
    lent = owner.character(shared.id)
    if lent is None:
        what = f"the bible of {owner.series_id} has no character {shared.id}"
        yield _borrowed(path, what, what)
        return
    differ = _differences(lent.character, held.character)
    if differ:
        yield _borrowed(
            path,
            f"{held.id} differs from {shared.id} of {owner.series_id} in {and_list(differ)}",
            f"the borrowing bible's {held.id} differs in {and_list(differ)}",
        )


def _differences(lent: Character, borrowed: Character) -> list[str]:
    return [
        field
        for field, kept, written in character_fields(lent, borrowed)
        if kept is not None and written != kept
    ]


def _borrowed(path: str, what: str, quote: str) -> Issue:
    return Issue(
        path,
        f"The episode casts a borrowed character, and {what}.",
        quote,
        FixKind.CREATIVE,
        "Ask the owner to re-pin the shared entry to the owning bible as it stands.",
    )


def footage_counter(subject: Subject) -> list[Issue]:
    """CAN-010: the day count of a footage series never goes back: an episode starts no earlier
    than the episodes released before it end."""
    canon = subject.series
    if canon.bible.kind is not SeriesKind.FOOTAGE:
        raise Unavailable(f"the series {canon.bible.series_id} is not a footage series")
    ends = [
        (each.story_time.end, each.number)
        for each in canon.bible.episodes
        if each.number < canon.episode and each.story_time is not None
    ]
    if not ends:
        raise Unavailable(f"no episode before episode {canon.episode} has a story time")
    reached, number = max(ends)
    if canon.start >= reached:
        return []
    path = "brief.series.story_time.start"
    return [
        Issue(
            path,
            f"Episode {canon.episode} of the footage series {canon.bible.series_id} starts at "
            f"{moment_text(canon.start)}, before episode {number} ends at "
            f"{moment_text(reached)}; the day count of filmed days only goes forward.",
            f"{path} is {moment_text(canon.start)}; episode {number} ends at "
            f"{moment_text(reached)}",
            FixKind.MECHANICAL,
            "Set the story time to the day the clips were filmed.",
        )
    ]
