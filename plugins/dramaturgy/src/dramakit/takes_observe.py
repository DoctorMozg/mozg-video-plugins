"""What the kept takes show at the out points of their windows against what the package planned,
shot by shot, and the one change the differences of each take lead to. Nothing changes here: a
proposal waits for the person's yes, and an accepted one is a package edit and a new export."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from dramakit.package import Package, Shot
from dramakit.package_takes import Take
from dramakit.take_record import Observation, TakeRecord
from dramakit.text import folded, words

LOG = logging.getLogger(__name__)

# Words that join a description rather than name what it shows, so they never count as shown.
_GLUE: Final = frozenset(
    {
        *("a", "an", "the", "of", "in", "on", "at", "to", "from", "with", "and", "or", "by"),
        *("for", "into", "onto", "through", "as", "is", "are", "was", "were", "be", "being"),
        *("he", "she", "it", "they", "him", "her", "his", "its", "them", "their"),
    }
)
# What a judge writes for a hand that holds nothing.
_EMPTY_HAND: Final = frozenset({"nothing", "empty", "none"})
# Endings cut before two words are compared, so "coils" and "coiled" name the same thing, and so
# do "wet" and "wetness".
_ENDINGS: Final = ("ness", "ing", "ed", "es", "s")
_STEM_MIN: Final = 3
_FACING: Final = {"camera": "the camera", "away": "away from the camera"}


class ProposalKind(StrEnum):
    """The change a take leads to, in the words of the review-page contract."""

    START_STATE = "start_state"
    CARRIED_SENTENCE = "carried_sentence"
    RETAKE = "retake"


@dataclass(frozen=True)
class Difference:
    """One way a take differs from the plan, and the change it would lead to on its own."""

    about: str
    planned: str
    observed: str
    leads_to: ProposalKind


@dataclass(frozen=True)
class Proposal:
    """The one change of a take; `target` is the shot it edits: the next one, or the observed
    one for a retake."""

    kind: ProposalKind
    text: str
    target: str


@dataclass(frozen=True)
class ObservedTake:
    """A window whose take differs from the plan at its out point, seen at `at_s` of the take."""

    shot_id: str
    owner_id: str
    at_s: float
    differences: tuple[Difference, ...]
    proposal: Proposal


@dataclass(frozen=True)
class Unobserved:
    shot_id: str
    reason: str


@dataclass(frozen=True)
class TakesObserved:
    """The takes that differ from the plan in play order, and the windows nothing was seen for."""

    takes: tuple[ObservedTake, ...]
    unobserved: tuple[Unobserved, ...]


def observe_takes(package: Package, record: TakeRecord) -> TakesObserved:
    """Every generated window held against what its kept take shows at the window's out point."""
    if not isinstance(package, Package):
        raise ValueError(f"package must be a Package, got {package!r}")
    if not isinstance(record, TakeRecord):
        raise ValueError(f"record must be a TakeRecord, got {record!r}")
    observed: list[ObservedTake] = []
    unobserved: list[Unobserved] = []
    for shot in package.in_play_order():
        if package.takes.fault_of(shot) is not None:
            continue
        take = package.takes.of(shot)
        seen = record.end_of(take)
        if seen is None:
            unobserved.append(Unobserved(shot.id, _unseen(record, take)))
            continue
        row = _ShotCheck(package, shot, _Frame.of(seen)).row(take.owner.id, seen.at_s)
        if row is not None:
            observed.append(row)
    LOG.info(
        "%s: %d take(s) differ from the plan, %d window(s) not observed",
        package.package_id,
        len(observed),
        len(unobserved),
    )
    return TakesObserved(tuple(observed), tuple(unobserved))


def _unseen(record: TakeRecord, take: Take) -> str:
    owner = take.owner.id
    if record.kept(owner) is None:
        return f"the export keeps no take of {owner}"
    return f"the kept take of {owner} has no observation at {take.out_s:g} s"


@dataclass(frozen=True)
class _Subject:
    name: str
    id: str | None
    wears: str | None
    # (side, what) for each hand the judge saw, left before right.
    holds: tuple[tuple[str, str], ...]
    state: str | None
    screen: str | None
    facing: str | None

    def held(self) -> tuple[tuple[str, str], ...]:
        return tuple((side, what) for side, what in self.holds if folded(what) not in _EMPTY_HAND)


@dataclass(frozen=True)
class _Prop:
    name: str
    state: str | None
    where: str | None


@dataclass(frozen=True)
class _Frame:
    """The contract's observation, read; a list the judge left out is None, unlike ()."""

    subjects: tuple[_Subject, ...] | None
    props: tuple[_Prop, ...] | None
    light: str | None
    time_of_day: str | None

    @classmethod
    def of(cls, seen: Observation) -> _Frame:
        frame = seen.frame
        subjects = frame.get("subjects")
        props = frame.get("props")
        return cls(
            subjects=None if subjects is None else tuple(map(_subject, _objects(subjects))),
            props=None if props is None else tuple(map(_prop, _objects(props))),
            light=_text(frame, "light"),
            time_of_day=_text(frame, "time_of_day"),
        )

    def all_text(self) -> str:
        texts = [self.light, self.time_of_day]
        for each in self.subjects or ():
            texts += [each.name, each.wears, each.state, *(what for _, what in each.holds)]
        for prop in self.props or ():
            texts += [prop.name, prop.state, prop.where]
        return " ".join(text for text in texts if text)

    def described(self) -> str:
        """The frame as a start state: each subject and prop with what the judge saw of it."""
        sentences = [_sentence(each.name, _subject_parts(each)) for each in self.subjects or ()]
        sentences += [_sentence(each.name, (each.state, each.where)) for each in self.props or ()]
        return " ".join(sentences)


class _ShotCheck:
    """The differences between one shot's plan and the frame at its out point."""

    def __init__(self, package: Package, shot: Shot, frame: _Frame) -> None:
        self._package = package
        self._shot = shot
        self._frame = frame
        self._carried: list[str] = []

    def row(self, owner_id: str, at_s: float) -> ObservedTake | None:
        differences = (
            *self._positions(),
            *self._hands(),
            *self._wears(),
            *self._tracked(),
            *self._props(),
            *self._end(),
            *self._setting(),
        )
        if not differences:
            return None
        proposal = self._proposal(owner_id, differences)
        LOG.debug("%s: %d difference(s), %s", self._shot.id, len(differences), proposal.kind)
        return ObservedTake(self._shot.id, owner_id, at_s, differences, proposal)

    def _proposal(self, owner_id: str, differences: tuple[Difference, ...]) -> Proposal:
        kinds = {each.leads_to for each in differences}
        after = _next_of(self._package, self._shot)
        start = self._frame.described()
        if after is not None and kinds == {ProposalKind.CARRIED_SENTENCE}:
            return Proposal(ProposalKind.CARRIED_SENTENCE, " ".join(self._carried), after.id)
        if after is not None and ProposalKind.RETAKE not in kinds and start:
            return Proposal(ProposalKind.START_STATE, start, after.id)
        # Nothing later can take the frame over, or what differs would spread if it did.
        wanted = "; ".join(f"{each.about}: {each.planned}" for each in differences)
        text = f"Draw the take of {owner_id} again to the plan: {wanted}."
        return Proposal(ProposalKind.RETAKE, text, self._shot.id)

    def _seen(self, character_id: str) -> _Subject | None:
        character = self._package.character(character_id)
        name = None if character is None else folded(character.name)
        found = self._frame.subjects or ()
        return next(
            (each for each in found if each.id == character_id or folded(each.name) == name), None
        )

    def _seen_prop(self, prop_id: str) -> _Prop | None:
        prop = self._package.prop(prop_id)
        name = None if prop is None else folded(prop.name)
        return next((each for each in self._frame.props or () if folded(each.name) == name), None)

    def _positions(self) -> list[Difference]:
        found: list[Difference] = []
        staging = self._shot.staging
        for staged in () if staging is None else staging.subjects:
            seen = self._seen(staged.id)
            if seen is None:
                continue
            for part, planned, observed in (
                ("screen", staged.screen.value, seen.screen),
                ("facing", staged.facing.value, seen.facing),
            ):
                if observed is not None and observed != planned:
                    about = f"{seen.name}: {part}"
                    found.append(Difference(about, planned, observed, ProposalKind.START_STATE))
        return found

    def _hands(self) -> list[Difference]:
        """A held object the shot never names, which the next shot has to keep in that hand."""
        shot = self._shot
        props = [self._package.prop(each) for each in shot.props]
        named = [shot.action, shot.start_state, shot.end_state]
        named += [text for prop in props if prop for text in (prop.name, prop.spec)]
        planned = " ".join(text for text in named if text)
        found: list[Difference] = []
        for seen in self._frame.subjects or ():
            for side, what in seen.held():
                if _shows(what, planned):
                    continue
                about = f"{seen.name}: {side} hand"
                found.append(
                    Difference(about, "nothing named", what, ProposalKind.CARRIED_SENTENCE)
                )
                self._carried.append(f"{seen.name} holds {what} in the {side} hand.")
        return found

    def _wears(self) -> list[Difference]:
        found: list[Difference] = []
        for character_id in self._shot.characters:
            seen = self._seen(character_id)
            outfit = self._outfit(character_id)
            if seen is None or seen.wears is None or outfit is None:
                continue
            if not _shows(outfit, seen.wears):
                about = f"{seen.name}: wears"
                found.append(Difference(about, outfit, seen.wears, ProposalKind.RETAKE))
        return found

    def _outfit(self, character_id: str) -> str | None:
        look = self._package.look_in(self._shot, character_id)
        if look is not None:
            return look.outfit
        character = self._package.character(character_id)
        anchors = None if character is None else character.identity_anchors
        return None if anchors is None else anchors.outfit

    def _tracked(self) -> list[Difference]:
        """A tracked state at a level above none that the frame does not name: a lost wound or
        wetness is redrawn, since every later shot of its scope still carries it."""
        found: list[Difference] = []
        for tracked in self._shot.tracked:
            held = self._state_of(tracked.id)
            if tracked.level <= 0 or held is None:
                continue
            name, said, shown = held
            if not _shows(tracked.state, shown):
                planned = f"{tracked.state} at level {tracked.level}"
                about = f"{name}: {tracked.state}"
                observed = said or "not described"
                found.append(Difference(about, planned, observed, ProposalKind.RETAKE))
        return found

    def _state_of(self, tracked_id: str) -> tuple[str, str | None, str] | None:
        """Who a state is tracked on, the state the judge wrote, and every word that may name it."""
        seen = self._seen(tracked_id)
        if seen is not None:
            return seen.name, seen.state, " ".join(filter(None, (seen.state, seen.wears)))
        prop = self._seen_prop(tracked_id)
        return None if prop is None else (prop.name, prop.state, prop.state or "")

    def _props(self) -> list[Difference]:
        if self._frame.props is None:
            return []
        found: list[Difference] = []
        for prop_id in self._shot.props:
            prop = self._package.prop(prop_id)
            if prop is not None and self._seen_prop(prop_id) is None:
                about = f"{prop.name}: in frame"
                found.append(Difference(about, "in frame", "not seen", ProposalKind.START_STATE))
        return found

    def _end(self) -> list[Difference]:
        planned = self._shot.end_state
        if planned is None or _shows(planned, self._frame.all_text()):
            return []
        observed = self._frame.described() or "nothing described"
        return [Difference("end state", planned, observed, ProposalKind.START_STATE)]

    def _setting(self) -> list[Difference]:
        """Time of day and light against the location's, which a scene shares across its shots."""
        scene = self._package.scene(self._shot.scene_id)
        place = None if scene is None else scene.location_id
        location = None if place is None else self._package.location(place)
        if location is None:
            return []
        found: list[Difference] = []
        for about, planned, observed in (
            ("time of day", location.time_of_day, self._frame.time_of_day),
            ("light", location.lighting, self._frame.light),
        ):
            if planned is not None and observed is not None and not _shows(planned, observed):
                found.append(Difference(about, planned, observed, ProposalKind.RETAKE))
        return found


def _next_of(package: Package, shot: Shot) -> Shot | None:
    """The shot a change carries into: the one naming this shot in continuity_from, else the next
    of its scene. None for an insert, whose base plays on, and for a next shot that makes no
    request, since only a new request can start from what the take shows."""
    if shot.is_insert:
        return None
    later = [each for each in package.timeline.main_line if each.order > shot.order]
    named = next((each for each in later if each.continuity_from == shot.id), None)
    after = named or next((each for each in later if each.scene_id == shot.scene_id), None)
    return after if after is not None and after.makes_request else None


def _shows(planned: str, observed: str) -> bool:
    """Whether the observed text names at least half of the words the planned text names: a
    judge describes in words of its own, so a stricter test flags every rewording."""
    wanted = _named(planned)
    if not wanted:
        return True
    found = _named(observed)
    hits = sum(1 for word in wanted if any(_same_word(word, other) for other in found))
    return 2 * hits >= len(wanted)


def _named(text: str) -> frozenset[str]:
    return frozenset(word for word in words(folded(text)) if word not in _GLUE)


def _same_word(one: str, other: str) -> bool:
    return one == other or _stem(one) in (other, _stem(other)) or one == _stem(other)


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= _STEM_MIN:
            return word[: -len(ending)]
    return word


def _subject_parts(seen: _Subject) -> tuple[str | None, ...]:
    facing = None if seen.facing is None else _FACING.get(seen.facing, seen.facing)
    return (
        seen.state,
        None if seen.screen is None else f"at screen {seen.screen}",
        None if facing is None else f"facing {facing}",
        *(f"{what} in the {side} hand" for side, what in seen.held()),
    )


def _sentence(name: str, parts: tuple[str | None, ...]) -> str:
    said = [part for part in parts if part]
    return f"{name}: {', '.join(said)}." if said else f"{name} in frame."


def _objects(value: object) -> list[Mapping[str, object]]:
    return [each for each in value if isinstance(each, dict)] if isinstance(value, list) else []


def _text(found: Mapping[str, object], key: str) -> str | None:
    value = found.get(key)
    return value if isinstance(value, str) else None


def _subject(found: Mapping[str, object]) -> _Subject:
    holds = found.get("holds")
    hands = holds if isinstance(holds, dict) else {}
    position = found.get("position")
    placed = position if isinstance(position, dict) else {}
    return _Subject(
        name=_text(found, "name") or "",
        id=_text(found, "id"),
        wears=_text(found, "wears"),
        holds=_held_by(hands),
        state=_text(found, "state"),
        screen=_text(placed, "screen"),
        facing=_text(placed, "facing"),
    )


def _held_by(hands: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    held: list[tuple[str, str]] = []
    for side in ("left", "right"):
        what = hands.get(side)
        if isinstance(what, str):
            held.append((side, what))
    return tuple(held)


def _prop(found: Mapping[str, object]) -> _Prop:
    return _Prop(_text(found, "name") or "", _text(found, "state"), _text(found, "where"))
