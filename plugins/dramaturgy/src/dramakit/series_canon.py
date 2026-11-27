"""Canon as of a story time: where each subject stands, which state and plates hold, who knows a
secret, who holds a prop and which loops are open. Built once from a loaded bible, then asked
without reading the bible's history again."""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Generic, TypeVar

from dramakit.package import StorySpan, StoryTime
from dramakit.package_terms import FactKind
from dramakit.series_model import (
    IMPLICIT_STATE,
    Bible,
    CanonFact,
    Knower,
    Loop,
    Plate,
    SeriesPlace,
    SeriesProp,
    StatusMark,
    SubjectState,
)
from dramakit.series_terms import CastStatus, ThingStatus

LOG = logging.getLogger(__name__)

T = TypeVar("T")
Standing = TypeVar("Standing", CastStatus, ThingStatus)


class _Timeline(Generic[T]):
    """Entries that each hold from a moment on, in story order."""

    def __init__(self, entries: Iterable[T], start: Callable[[T], StoryTime]) -> None:
        self.entries = tuple(sorted(entries, key=start))
        self._starts = [start(each) for each in self.entries]

    def count_by(self, at: StoryTime) -> int:
        """How many entries have started at or before `at`."""
        return bisect_right(self._starts, at)


@dataclass(frozen=True, kw_only=True)
class PropStanding:
    """A prop as of a moment: who holds it, whether it is there, its state and tracked levels."""

    holders: tuple[str, ...]
    status: ThingStatus
    state: SubjectState | None
    levels: Mapping[str, int]


class CanonIndex:
    """The bible's canon, indexed by story time.

    A fact holds from its story time until the story time of the fact that supersedes it, so a
    retcon at the same moment replaces it outright. A status mark holds from its moment until a
    later one, and only while the fact that set it holds. A subject is in the state whose start
    is the latest at or before the moment that has not ended, and has none before its first.
    """

    def __init__(self, bible: Bible) -> None:
        if not isinstance(bible, Bible):
            raise ValueError(f"a canon index is built from a loaded Bible, got {bible!r}")
        self.bible = bible
        facts = bible.facts_by_id
        self._until: dict[str, StoryTime | None] = {
            fact.id: None if fact.superseded_by is None else facts[fact.superseded_by].story_time
            for fact in bible.facts
        }
        self._states: dict[str, _Timeline[SubjectState]] = {}
        self._levels: dict[str, tuple[Mapping[str, int], ...]] = {}
        for subject in bible.subjects.values():
            timeline = _Timeline(subject.states, _state_start)
            self._states[subject.id] = timeline
            self._levels[subject.id] = _running_levels(timeline.entries)
        self._cast_marks: dict[str, _Timeline[StatusMark[CastStatus]]] = {
            each.id: _Timeline(each.status, _mark_start) for each in bible.cast
        }
        things: tuple[SeriesPlace | SeriesProp, ...] = (*bible.places, *bible.props)
        self._thing_marks: dict[str, _Timeline[StatusMark[ThingStatus]]] = {
            each.id: _Timeline(each.status, _mark_start) for each in things
        }
        self._props = frozenset(each.id for each in bible.props)
        self._plates = _plates_by_state(bible.library.plates)
        self._knowers = {each.id: _Timeline(each.known_by, _known_since) for each in bible.secrets}
        self._holding = _holding_facts(bible.facts)
        self._about = _facts_by_subject(bible.facts)
        LOG.debug(
            "canon of %s indexed: %d facts, %d subjects",
            bible.series_id,
            len(facts),
            len(self._states),
        )

    def holds(self, fact_id: str, at: StoryTime) -> bool:
        """Whether the fact holds at the moment."""
        fact = self._fact(fact_id)
        until = self._until[fact.id]
        return fact.story_time <= at and (until is None or at < until)

    def facts_of(self, subject_id: str) -> tuple[CanonFact, ...]:
        """Every fact about the subject in story order, superseded ones included."""
        self._subject(subject_id)
        return self._about.get(subject_id, ())

    def status_of(self, character_id: str, at: StoryTime) -> CastStatus:
        """Where the character stands; active when no mark holds, as before the first."""
        if character_id not in self._cast_marks:
            raise ValueError(
                f"the bible of {self.bible.series_id} has no character {character_id!r}"
            )
        return self._standing(self._cast_marks[character_id], at) or CastStatus.ACTIVE

    def thing_status(self, subject_id: str, at: StoryTime) -> ThingStatus:
        """Whether a place or prop is there; intact when no mark holds."""
        if subject_id not in self._thing_marks:
            raise ValueError(
                f"the bible of {self.bible.series_id} has no place or prop {subject_id!r}"
            )
        return self._standing(self._thing_marks[subject_id], at) or ThingStatus.INTACT

    def state_of(self, subject_id: str, at: StoryTime) -> SubjectState | None:
        """The subject's state at the moment: the latest to start that has not ended, or None when
        none has started or every one that has has ended."""
        timeline = self._states[self._subject(subject_id)]
        started = timeline.entries[: timeline.count_by(at)]
        return next((each for each in reversed(started) if _holds(each, at)), None)

    def plates_of(self, subject_id: str, at: StoryTime) -> tuple[Plate, ...]:
        """The library plates of the state the subject is in at the moment; a subject that lists no
        state has the plates of the implicit one throughout."""
        state = self.state_of(subject_id, at)
        if state is not None:
            return self._plates.get((subject_id, state.id), ())
        if not self._states[self._subject(subject_id)].entries:
            return self._plates.get((subject_id, IMPLICIT_STATE), ())
        return ()

    def plates_over(self, subject_id: str, span: StorySpan) -> tuple[Plate, ...]:
        """The plates of every state the subject is in at some moment of the span: the one in
        force as it starts, and each one that starts, or resumes when another ends, within it."""
        timeline = self._states[self._subject(subject_id)]
        moments = {span.start}
        for state in timeline.entries:
            moments |= {each for each in (state.from_story_time, state.until) if each is not None}
        within = sorted(each for each in moments if span.start <= each <= span.end)
        found: dict[str, Plate] = {}
        for moment in within:
            found.update((plate.id, plate) for plate in self.plates_of(subject_id, moment))
        return tuple(found.values())

    def levels_of(self, subject_id: str, at: StoryTime) -> Mapping[str, int]:
        """The tracked levels that hold at the moment: each from the latest state that sets it."""
        started = self._states[self._subject(subject_id)].count_by(at)
        return self._levels[subject_id][started - 1] if started else MappingProxyType({})

    def knowers_of(self, secret_id: str, at: StoryTime) -> frozenset[str]:
        """The characters who know the secret at the moment."""
        if secret_id not in self._knowers:
            raise ValueError(f"the bible of {self.bible.series_id} has no secret {secret_id!r}")
        timeline = self._knowers[secret_id]
        return frozenset(each.who for each in timeline.entries[: timeline.count_by(at)])

    def prop_at(self, prop_id: str, at: StoryTime) -> PropStanding:
        """Who holds the prop and how it stands; two holders at once is a break of canon."""
        if prop_id not in self._props:
            raise ValueError(f"the bible of {self.bible.series_id} has no prop {prop_id!r}")
        timeline = self._holding.get(prop_id)
        held = () if timeline is None else timeline.entries[: timeline.count_by(at)]
        return PropStanding(
            holders=tuple(
                fact.subject_id or fact.subject for fact in held if self.holds(fact.id, at)
            ),
            status=self.thing_status(prop_id, at),
            state=self.state_of(prop_id, at),
            levels=self.levels_of(prop_id, at),
        )

    def open_loops(self, episode: int) -> tuple[Loop, ...]:
        """The loops open as the episode begins: opened in an earlier one and not closed before."""
        _require_episode(episode)
        return tuple(
            loop
            for loop in self.bible.loops
            if loop.opened_in < episode and (loop.closed_in is None or loop.closed_in >= episode)
        )

    def overdue_loops(self, episode: int) -> tuple[Loop, ...]:
        """The open loops whose window ended before the episode."""
        return tuple(loop for loop in self.open_loops(episode) if loop.window.last < episode)

    def _standing(
        self, timeline: _Timeline[StatusMark[Standing]], at: StoryTime
    ) -> Standing | None:
        # A mark whose fact was superseded stands down, and the mark before it holds again.
        for mark in reversed(timeline.entries[: timeline.count_by(at)]):
            if mark.fact is None or self.holds(mark.fact, at):
                return mark.status
        return None

    def _fact(self, fact_id: str) -> CanonFact:
        fact = self.bible.facts_by_id.get(fact_id)
        if fact is None:
            raise ValueError(f"the bible of {self.bible.series_id} has no fact {fact_id!r}")
        return fact

    def _subject(self, subject_id: str) -> str:
        if subject_id not in self._states:
            raise ValueError(
                f"the bible of {self.bible.series_id} has no character, place or prop "
                f"{subject_id!r}"
            )
        return subject_id


def _require_episode(episode: int) -> None:
    if isinstance(episode, bool) or not isinstance(episode, int) or episode < 1:
        raise ValueError(f"an episode is a whole number from 1, got {episode!r}")


def _holds(state: SubjectState, at: StoryTime) -> bool:
    return state.until is None or at < state.until


def _state_start(state: SubjectState) -> StoryTime:
    return state.from_story_time


def _mark_start(mark: StatusMark[CastStatus] | StatusMark[ThingStatus]) -> StoryTime:
    return mark.from_story_time


def _known_since(knower: Knower) -> StoryTime:
    return knower.since


def _fact_start(fact: CanonFact) -> StoryTime:
    return fact.story_time


def _running_levels(states: Sequence[SubjectState]) -> tuple[Mapping[str, int], ...]:
    """For each state in story order, the levels in force once it starts."""
    running: dict[str, int] = {}
    after: list[Mapping[str, int]] = []
    for state in states:
        running.update((each.state, each.level) for each in state.tracked)
        after.append(MappingProxyType(dict(running)))
    return tuple(after)


def _plates_by_state(plates: Iterable[Plate]) -> dict[tuple[str, str], tuple[Plate, ...]]:
    found: dict[tuple[str, str], list[Plate]] = {}
    for plate in plates:
        if not plate.in_use:
            continue
        found.setdefault((plate.subject, plate.state), []).append(plate)
    return {key: tuple(each) for key, each in found.items()}


def _holding_facts(facts: Iterable[CanonFact]) -> dict[str, _Timeline[CanonFact]]:
    by_object: dict[str, list[CanonFact]] = {}
    for fact in facts:
        if fact.kind is FactKind.HOLDS and fact.object_id is not None:
            by_object.setdefault(fact.object_id, []).append(fact)
    return {key: _Timeline(each, _fact_start) for key, each in by_object.items()}


def _facts_by_subject(facts: Iterable[CanonFact]) -> dict[str, tuple[CanonFact, ...]]:
    by_subject: dict[str, list[CanonFact]] = {}
    for fact in facts:
        if fact.subject_id is not None:
            by_subject.setdefault(fact.subject_id, []).append(fact)
    return {key: _Timeline(each, _fact_start).entries for key, each in by_subject.items()}
