"""What the vocabulary checks share: the texts a shot says of itself, and the ids it shows."""

from __future__ import annotations

from typing import NamedTuple

from dramakit.package import Package, Shot
from dramakit.shot_list import ListedShot
from dramakit.text import is_blank


class ShotText(NamedTuple):
    """A piece of what a shot says about itself, with the path of the field it is written in."""

    path: str
    text: str


def prompt_texts(listed: ListedShot) -> list[ShotText]:
    """The action and both states of the shot that are written: the texts of its video prompt."""
    shot = listed.shot
    fields = (
        ("action", shot.action),
        ("start_state", shot.start_state),
        ("end_state", shot.end_state),
    )
    return [
        ShotText(f"{listed.path}.{name}", text)
        for name, text in fields
        if text and not is_blank(text)
    ]


def shot_texts(listed: ListedShot) -> list[ShotText]:
    """The action, both states and each causal beat of the shot, those that are written."""
    return [
        *prompt_texts(listed),
        *(
            ShotText(f"{listed.path}.causal_beats[{position}]", beat)
            for position, beat in enumerate(listed.shot.causal_beats)
            if not is_blank(beat)
        ),
    ]


def shown_as(package: Package, shot: Shot, who: str) -> tuple[str, ...]:
    """The ids an asset can show a character of the shot by: its own, and that of its look."""
    look = package.look_in(shot, who)
    return (who,) if look is None else (who, look.id)
