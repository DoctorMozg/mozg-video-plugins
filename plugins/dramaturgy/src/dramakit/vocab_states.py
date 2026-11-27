"""CHR-019: the bible and the plate briefs name no state that a shot changes."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import asdict
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import BRIEF_SHOWN_LIMIT, states_started
from dramakit.ledger_text import holds_run
from dramakit.package import Character, Location, Package, StateStarted
from dramakit.plate_briefs import generated_plates
from dramakit.state_scope import StateKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, is_blank, shown, words

LOG = logging.getLogger(__name__)

Run = tuple[str, ...]


class _State(NamedTuple):
    """A run of words that names a state, and the kind of state it is."""

    kind: StateKind
    run: Run


def _runs(kind: StateKind, *texts: str) -> Iterator[_State]:
    for text in texts:
        yield _State(kind, tuple(text.split()))


# The kinds are shared with the scope of a tracked state; a hyphenated word is one word, so
# `well-lit` passes. Words with a lasting sense stay out (`dirty blond`, `stained glass`).
_STATES: tuple[_State, ...] = (
    *_runs(StateKind.WOUND, "wounded", "bleeding", "bloodied", "bruised", "injured", "limping"),
    *_runs(StateKind.POSITION, "hung", "lying", "leaning", "kneeling", "crouching", "propped"),
    *_runs(StateKind.MOOD, "crying", "weeping", "sobbing", "tearful", "laughing"),
    *_runs(StateKind.MOOD, "screaming", "shouting", "yelling"),
    *_runs(StateKind.HELD, "holding", "carrying", "clutching", "gripping", "wielding"),
    *_runs(StateKind.HELD, "in his hand", "in her hand", "in their hands", "in one hand"),
    *_runs(StateKind.HELD, "in his hands", "in her hands", "in both hands"),
    *_runs(StateKind.WET_OR_DIRTY, "wet", "soaked", "drenched", "dripping", "sweaty", "smeared"),
    *_runs(StateKind.WET_OR_DIRTY, "splattered", "covered in", "covered with"),
    *_runs(StateKind.WEAR, "dust", "dusty", "dusted with", "caked"),
    *_runs(StateKind.OPEN_OR_CLOSED, "open", "closed", "ajar", "shut", "locked", "unlocked"),
    *_runs(StateKind.LIT, "lit", "unlit", "burning", "switched on", "switched off"),
    *_runs(StateKind.EMPTY_OR_FULL, "empty", "emptied"),
)


# Words that frame a plate and are no state of a shot: the empty frame of any plate, and the object
# of a prop plate lying alone on its ground (assets-and-plates.md of drama-bible).
_FRAME: frozenset[Run] = frozenset({("empty",)})
_PROP_FRAME: frozenset[Run] = _FRAME | {("lying",)}
_BRIEF_SUFFIX = ".brief"
_RECORD_FIX = (
    "Move the state to the shots that show it (start_state, end_state or tracked); a word that "
    "is true in every shot of the subject stays, with a waiver on record."
)
_BRIEF_FIX = (
    "Take the state out of the brief and write it where a shot shows it (start_state, end_state "
    "or tracked); a word that is true in every shot of the subject stays, with a waiver on record."
)


class Description(NamedTuple):
    """A text of the bible or of a plate brief, and where it is written. `plates_of` are the ids
    whose plate briefs repeat it, and `told` the runs of words that this text is not read for.
    """

    path: str
    owner: str
    text: str
    plates_of: tuple[str, ...] = ()
    told: frozenset[Run] = frozenset()


def passing_states(subject: Subject) -> list[Issue]:
    """CHR-019: each description is read for the words of the states a shot can change."""
    package = subject.package
    records = list(_descriptions(package))
    described = [*records, *_brief_descriptions(package, records)]
    if not described:
        raise Unavailable(
            "no character, look, location, prop or plate brief carries a description to read"
        )
    issues = [issue for each in described if (issue := _issue(each)) is not None]
    LOG.debug("%d of %d descriptions name a state", len(issues), len(described))
    return issues


def _descriptions(package: Package) -> Iterator[Description]:
    for place, character in enumerate(package.characters):
        owner, base = f"the character {shown(character.id)}", f"characters[{place}]"
        plates_of = (character.id, *(look.id for look in character.looks))
        anchors = character.identity_anchors
        for name, value in asdict(anchors).items() if anchors is not None else ():
            yield from _described(f"{base}.identity_anchors.{name}", owner, value, plates_of)
        hook = character.silhouette_hook
        yield from _described(f"{base}.silhouette_hook", owner, hook, plates_of)
        yield from _look_descriptions(base, character)
    for place, location in enumerate(package.locations):
        yield from _place_descriptions(f"locations[{place}]", location)
    for place, prop in enumerate(package.props):
        owner, plates_of = f"the prop {shown(prop.id)}", (prop.id,)
        yield from _described(f"props[{place}].spec", owner, prop.spec, plates_of)


def _look_descriptions(base: str, character: Character) -> Iterator[Description]:
    """Outfit and hair of a look hold in every shot that names it, so they are read like anchors."""
    for place, look in enumerate(character.looks):
        owner, plates_of = f"the look {shown(look.id)}", (look.id,)
        yield from _described(f"{base}.looks[{place}].outfit", owner, look.outfit, plates_of)
        yield from _described(f"{base}.looks[{place}].hair", owner, look.hair, plates_of)


def _place_descriptions(base: str, location: Location) -> Iterator[Description]:
    """The spec, the time of day and the light of a place go into the setting of every shot."""
    owner, plates_of = f"the place {shown(location.id)}", (location.id,)
    yield from _described(f"{base}.spec", owner, location.spec, plates_of)
    yield from _described(f"{base}.time_of_day", owner, location.time_of_day, plates_of)
    yield from _described(f"{base}.lighting", owner, location.lighting, plates_of)


def _described(
    path: str, owner: str, text: str | None, plates_of: tuple[str, ...]
) -> Iterator[Description]:
    if text is not None and not is_blank(text):
        yield Description(path, owner, text, plates_of)


def _brief_descriptions(package: Package, records: list[Description]) -> Iterator[Description]:
    """The brief of a plate repeats the records of its subject, whose findings stand for it. A frame
    is left out: it is the moment a take opens or closes on, so its state is meant.
    """
    props = {prop.id for prop in package.props}
    for plate in generated_plates(package):
        if plate.asset.is_frame:
            continue
        subject_id = plate.asset.subject_id
        told = (
            _told_by_records(records, subject_id)
            | _told_by_states(package, subject_id)
            | (_PROP_FRAME if subject_id in props else _FRAME)
        )
        owner = f"the asset {shown(plate.asset.id)}"
        yield Description(f"assets[{plate.position}]{_BRIEF_SUFFIX}", owner, plate.brief, told=told)


def _told_by_records(records: list[Description], subject_id: str | None) -> frozenset[Run]:
    return frozenset(
        state.run
        for each in records
        if subject_id is not None and subject_id in each.plates_of
        for state in _named_states(each.text)
    )


def _told_by_states(package: Package, subject_id: str | None) -> frozenset[Run]:
    """The states the episode starts for the subject: a plate shows the state, so what its record
    says of it is not told again in the plate."""
    if subject_id is None:
        return frozenset()
    texts = [
        text
        for started in states_started(package)
        if started.subject == subject_id
        for text in (*_changed_texts(started), started.reason)
        if text is not None
    ]
    return frozenset(state.run for text in texts for state in _named_states(text))


def _changed_texts(started: StateStarted) -> tuple[str | None, ...]:
    changes = started.changes
    if changes is None:
        return ()
    return (
        changes.outfit,
        changes.hair,
        changes.base_expression,
        changes.build,
        changes.marks,
        changes.condition,
    )


def _named_states(text: str) -> list[_State]:
    text_words = words(folded(text), hyphenated=True)
    return [state for state in _STATES if holds_run(text_words, state.run)]


def names_a_state(text: str) -> bool:
    """Whether the text holds the words of a state that a shot can change, as CHR-019 reads them."""
    if not isinstance(text, str):
        raise ValueError("the text to read for states must be a string")
    return bool(_named_states(text))


def _issue(each: Description) -> Issue | None:
    named = [state for state in _named_states(each.text) if state.run not in each.told]
    if not named:
        return None
    field = each.path.rpartition(".")[2].replace("_", " ")
    listed = ", ".join(f"{shown(' '.join(state.run))} ({state.kind})" for state in named)
    is_brief = each.path.endswith(_BRIEF_SUFFIX)
    return Issue(
        each.path,
        f"The {field} of {each.owner} holds words for a state that a shot can change: {listed}.",
        f"{each.path} is {shown(each.text, BRIEF_SHOWN_LIMIT) if is_brief else shown(each.text)}",
        FixKind.CREATIVE,
        _BRIEF_FIX if is_brief else _RECORD_FIX,
    )
