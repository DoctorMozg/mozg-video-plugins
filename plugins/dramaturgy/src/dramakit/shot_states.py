"""Where in an episode a started state takes hold, read from the shots it is started at."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.export_text import comma_list
from dramakit.ledger_anchors import states_started
from dramakit.package import Asset, Character, Look, Package, Shot, StateChanges, StateStarted


def play_position(package: Package, shot: Shot) -> int:
    """Where a shot plays: its order number, or for an insert the position of the shot it lies over,
    since inserts are numbered after the main line.
    """
    base = None if shot.insert_over is None else package.shot(shot.insert_over)
    return shot.order if base is None else base.order


def start_of(package: Package, started: StateStarted) -> int | None:
    """The position of the shot a state starts at: the shot named, or the first shot of the scene
    named. None where `at` is a beat, which no shot position follows from.
    """
    shot = package.shot(started.at)
    if shot is not None:
        return play_position(package, shot)
    places = [play_position(package, each) for each in package.shots if each.scene_id == started.at]
    return min(places) if places else None


@dataclass(frozen=True)
class ActiveState:
    """A state with a plate that a shot shows a character in. The shot it starts at still shows
    the old plate and says the change as its ending; the shots after it are sent the state plate.
    """

    started: StateStarted
    starts: bool

    @property
    def plate(self) -> str:
        if self.started.plate is None:
            raise ValueError(f"the state {self.started.state!r} has no plate")
        return self.started.plate

    @property
    def sends_plate(self) -> bool:
        return not self.starts


def active_state(package: Package, shot: Shot, character_id: str) -> ActiveState | None:
    """The latest state with a plate that has started for the character as the shot plays, if
    any. A state ends with the episode: the `until` of the bible is a story day, not a shot.
    """
    here = play_position(package, shot)
    found: tuple[int, StateStarted] | None = None
    for started in states_started(package):
        if started.subject != character_id or started.plate is None:
            continue
        begins = start_of(package, started)
        if begins is None or begins > here:
            continue
        if found is None or begins >= found[0]:
            found = (begins, started)
    if found is None:
        return None
    return ActiveState(found[1], starts=found[0] == here)


def states_of(package: Package, shot: Shot) -> tuple[ActiveState, ...]:
    """The states with a plate that the characters of the shot are in, one for each character."""
    found = (active_state(package, shot, who) for who in dict.fromkeys(shot.characters))
    return tuple(each for each in found if each is not None)


def plate_ids(package: Package) -> frozenset[str]:
    """The ids of the assets that are the plate of a started state."""
    return frozenset(each.plate for each in states_started(package) if each.plate is not None)


def is_replaced(package: Package, asset: Asset, sending: tuple[ActiveState, ...]) -> bool:
    """Whether a shot sent the state plates of `sending` leaves this asset out: a plate of the
    character or of one of their looks, but for the picture that fixes their face.
    """
    if asset.subject_id is None or asset.is_identity_master:
        return False
    owner = package.character(asset.subject_id) or package.wearer(asset.subject_id)
    return owner is not None and any(each.started.subject == owner.id for each in sending)


def changed_text(changes: StateChanges | None) -> str | None:
    """What a state changes about the character, in the words of the state, or None."""
    if changes is None:
        return None
    named = comma_list(
        [
            changes.outfit,
            changes.hair,
            changes.base_expression,
            changes.build,
            changes.marks,
            changes.condition,
        ]
    )
    return named or None


def look_in_state(character: Character, worn: Look | None, state: StateStarted) -> Look:
    """The look the character has in the state: the outfit and hair the state sets in place of
    those of the look worn, else of the anchors. Other changes reach the take through the plate.
    """
    changes = state.changes
    anchors = character.identity_anchors
    outfit = (changes.outfit if changes else None) or (worn.outfit if worn else None)
    outfit = outfit or (anchors.outfit if anchors else None) or ""
    hair = (changes.hair if changes else None) or (worn.hair if worn else None)
    return Look(id=state.state, outfit=outfit, hair=hair)
