"""CAN-003 and CAN-004: the props, tracked levels, plates, states and delta facts of an episode,
held to the canon of its series."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue, Severity
from dramakit.list_words import and_list
from dramakit.package import Package, SeriesDelta, StateStarted
from dramakit.package_staged import is_written
from dramakit.package_terms import StateScope
from dramakit.series_delta_facts import lacking_subjects
from dramakit.series_model import IMPLICIT_STATE, Plate, SubjectState
from dramakit.series_subject import CanonFacts, moment_text
from dramakit.series_terms import ThingStatus
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.state_scope import scope_of
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded

LOG = logging.getLogger(__name__)

RETCON_FIX = "Take it out of the episode, or propose a retcon to the owner."


def _shots(package: Package) -> list[ListedShot]:
    return listed_shots(package) if is_written(package, "shots") else []


def prop_standing(subject: Subject) -> list[Issue]:
    """CAN-003: a prop of the bible the episode shows has one holder at most and is still there
    as the episode starts, and no shot gives a tracked level of the series below the bible's.
    """
    canon = subject.series
    props = {each.id for each in canon.bible.props}
    shots = _shots(subject.package)
    shown = [(listed, prop) for listed in shots for prop in listed.shot.props if prop in props]
    subjects = canon.bible.subjects
    tracks = any(each.id in subjects for listed in shots for each in listed.shot.tracked)
    if not shown and not tracks:
        raise Unavailable("no shot shows a prop of the bible or a tracked level of its subjects")
    issues: list[Issue] = []
    seen: set[str] = set()
    for listed, prop in shown:
        if prop in seen:
            continue
        seen.add(prop)
        issues.extend(_prop_faults(canon, listed, prop))
    issues.extend(_tracked(canon, shots))
    return issues


def _prop_faults(canon: CanonFacts, listed: ListedShot, prop: str) -> Iterator[Issue]:
    path = f"{listed.path}.props"
    standing = canon.index.prop_at(prop, canon.start)
    when = moment_text(canon.start)
    if len(standing.holders) > 1:
        holders = and_list(list(standing.holders))
        yield Issue(
            path,
            f"Shot {listed.shot.id} shows the prop {prop}, and as of {when} the bible of "
            f"{canon.bible.series_id} has {holders} each holding it.",
            f"{path} names {prop}; its holders as of {when} are {holders}",
            FixKind.CREATIVE,
            "Ask the owner which character holds the prop, and supersede the other fact.",
        )
    if standing.status is not ThingStatus.INTACT:
        gone = "destroyed" if standing.status is ThingStatus.DESTROYED else "used up"
        yield Issue(
            path,
            f"Shot {listed.shot.id} shows the prop {prop}, which the bible of "
            f"{canon.bible.series_id} marks {gone} as of {when}.",
            f"{path} names {prop}; the bible marks it {standing.status.value} as of {when}",
            FixKind.CREATIVE,
            RETCON_FIX,
        )


def _tracked(canon: CanonFacts, shots: list[ListedShot]) -> Iterator[Issue]:
    """Levels of the whole film below the level the bible has reached; scene levels start anew."""
    subjects = canon.bible.subjects
    for listed in shots:
        for place, tracked in enumerate(listed.shot.tracked):
            if tracked.id not in subjects or scope_of(tracked) is not StateScope.FILM:
                continue
            reached = {
                folded(name): level
                for name, level in canon.index.levels_of(tracked.id, canon.start).items()
            }
            floor = reached.get(folded(tracked.state))
            if floor is not None and tracked.level < floor:
                path = f"{listed.path}.tracked[{place}].level"
                yield Issue(
                    path,
                    f"Shot {listed.shot.id} gives the {tracked.state} of {tracked.id} level "
                    f"{tracked.level}, and the bible of {canon.bible.series_id} has it at "
                    f"{floor} as of {moment_text(canon.start)}; a level never falls.",
                    f"{path} is {tracked.level}; the bible's level is {floor}",
                    FixKind.MECHANICAL,
                    f"Start the level at {floor} or above.",
                )


def plate_states(subject: Subject) -> list[Issue]:
    """CAN-004: a library plate the episode uses shows a state its subject is in during the
    episode, and is derived from a plate of that state or of its parent; a state the episode
    starts derives from a state the subject has.
    """
    canon = subject.series
    package = subject.package
    plated = [(place, asset) for place, asset in enumerate(package.assets) if asset.plate_id]
    delta = package.series_delta if is_written(package, "series_delta") else None
    started = () if delta is None else delta.states_started
    established = () if delta is None else delta.facts_established
    if not plated and not started and not established:
        raise Unavailable(
            "no asset is a plate of the library, and the episode starts no state or fact"
        )
    plates = {each.id: each for each in canon.bible.library.plates}
    issues: list[Issue] = []
    for place, asset in plated:
        path = f"assets[{place}].plate_id"
        plate = plates.get(str(asset.plate_id))
        if plate is None:
            issues.append(_no_plate(canon, path, str(asset.plate_id)))
            continue
        issues.extend(_plate_faults(canon, delta, path, plate, plates))
    issues.extend(_broken_parents(canon, started))
    issues.extend(_unplaced_facts(canon, package, delta))
    return issues


def _unplaced_facts(canon: CanonFacts, package: Package, delta: SeriesDelta | None) -> list[Issue]:
    """The facts the delta establishes about a subject the bible lacks: `series close` refuses
    them, so the owner hears of them here, while the bible can still take the subject."""
    if delta is None or not is_written(package, "script"):
        return []
    facts = {fact.id: fact for fact in package.script.facts}
    return [
        Issue(
            f"series_delta.facts_established[{place}]",
            f"The episode establishes the fact {fact.id} of {fact.subject_id!r}, who is no "
            f"character, place or prop of the bible of {canon.bible.series_id}, so `series close` "
            "will refuse it.",
            f"series_delta.facts_established[{place}] is {fact.id}; the bible has no subject "
            f"{fact.subject_id!r}",
            FixKind.CREATIVE,
            "Add the subject to cast, places or props with `dramakit series edit` before the "
            "close (the owner decides), or take the fact out of the delta.",
            # A bible edit may still add the subject before the close, so this only warns.
            at_most=Severity.WARNING,
        )
        for place, fact in lacking_subjects(facts, delta, canon.bible.subjects)
    ]


def _plate_faults(
    canon: CanonFacts, delta: SeriesDelta | None, path: str, plate: Plate, plates: dict[str, Plate]
) -> Iterator[Issue]:
    if not plate.in_use:
        yield Issue(
            path,
            f"The plate {plate.id} is retired: the owner took it out of use.",
            f"{path} is {plate.id}, which library.plates marks retired",
            FixKind.MECHANICAL,
            "Swap it for the plate that replaces it with `dramakit series plates swap`.",
        )
    held = canon.bible.subjects[plate.subject]
    states = {each.id: each for each in held.states}
    allowed = _states_during(canon, delta, plate.subject, held.states)
    if plate.state not in allowed:
        now = _states_text(allowed)
        yield Issue(
            path,
            f"The plate {plate.id} shows {plate.subject} in the state {plate.state}, and from "
            f"{moment_text(canon.start)} to {moment_text(canon.end)} the bible has them in "
            f"{now}.",
            f"{path} is {plate.id}, a plate of the state {plate.state}",
            FixKind.MECHANICAL,
            "Use a plate of the state the subject is in, or start that state in the episode.",
        )
    parent = None if plate.parent_plate is None else plates.get(plate.parent_plate)
    state = states.get(plate.state)
    if parent is not None and state is not None and parent.state not in (state.id, state.parent):
        yield Issue(
            path,
            f"The plate {plate.id} of the state {plate.state} is an edit of {parent.id}, a plate "
            f"of {parent.state}, which is neither that state nor its parent.",
            f"{path} is {plate.id}; its parent plate shows the state {parent.state}",
            FixKind.CREATIVE,
            "Ask the owner to remake the plate from a plate of the state's parent.",
        )


def _states_during(
    canon: CanonFacts,
    delta: SeriesDelta | None,
    subject_id: str,
    states: tuple[SubjectState, ...],
) -> set[str]:
    """The states the subject is in at some moment of the episode, those it starts included; one
    that lists no state is in the implicit one throughout, as the library's plates of it are."""
    during = {each.id for each in states if canon.start < each.from_story_time <= canon.end}
    if not states:
        during.add(IMPLICIT_STATE)
    current = canon.index.state_of(subject_id, canon.start)
    if current is not None:
        during.add(current.id)
    if delta is not None:
        during.update(each.state for each in delta.states_started if each.subject == subject_id)
    return during


def _broken_parents(canon: CanonFacts, started: tuple[StateStarted, ...]) -> Iterator[Issue]:
    subjects = canon.bible.subjects
    begun: dict[str, set[str]] = {}
    for place, state in enumerate(started):
        known = subjects.get(state.subject)
        if known is None:
            path = f"series_delta.states_started[{place}].subject"
            yield _no_such_subject(canon, path, state.subject)
            continue
        have = {each.id for each in known.states} | begun.get(state.subject, set())
        if state.parent is not None and state.parent not in have:
            path = f"series_delta.states_started[{place}].parent"
            LOG.debug("state %s of %s has no parent %s", state.state, state.subject, state.parent)
            yield Issue(
                path,
                f"The episode starts the state {state.state} of {state.subject} from "
                f"{state.parent}, which is no state of {state.subject} in the bible of "
                f"{canon.bible.series_id} or earlier in the episode.",
                f"{path} is {state.parent}; {state.subject} has {_states_text(have)}",
                FixKind.MECHANICAL,
                "Derive the state from one the subject has.",
            )
        begun.setdefault(state.subject, set()).add(state.state)


def _states_text(states: set[str]) -> str:
    return f"the states {and_list(sorted(states))}" if states else "no state"


def _no_plate(canon: CanonFacts, path: str, plate_id: str) -> Issue:
    return Issue(
        path,
        f"The library of {canon.bible.series_id} has no plate {plate_id}.",
        f"{path} is {plate_id}; the library holds no plate with that id",
        FixKind.MECHANICAL,
        "Name a plate of the library, or plan the picture as a new asset.",
    )


def _no_such_subject(canon: CanonFacts, path: str, written: str) -> Issue:
    return Issue(
        path,
        f"The episode starts a state of {written}, who is no character, place or prop of the "
        f"bible of {canon.bible.series_id}.",
        f"{path} is {written}; the bible has no subject with that id",
        FixKind.MECHANICAL,
        "Name a subject of the bible.",
    )
