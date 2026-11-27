"""A still's skin colour against each person's face references, after their own colour measure."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from falkit.judge_shows import Asked, ShowsQuestions
from falkit.plan_shows import RequestShows
from falkit.text import quoted

LOG = logging.getLogger(__name__)

SKIN_KEY = "skin_colour"
COLOUR_HOLDS_KEY = "colour_holds"
# One tag for every colour fault: the measured loss of an edit and the skin a judge sees.
COLOUR_TAG = "colour"
ReferenceColour = Literal["kept", "lost", "unmeasured"]


@dataclass(frozen=True)
class ReferenceColours:
    """What judging each reference found of its own colour, by R number; the rest kept it."""

    lost: frozenset[str] = frozenset()
    unmeasured: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        both = self.lost & self.unmeasured
        if both:
            raise ValueError(f"{', '.join(sorted(both))} cannot be lost and not measured at once")

    @classmethod
    def of(cls, found: Mapping[str, ReferenceColour]) -> ReferenceColours:
        return cls(
            frozenset(label for label, colour in found.items() if colour == "lost"),
            frozenset(label for label, colour in found.items() if colour == "unmeasured"),
        )


def _skin(name: str, labels: tuple[str, ...]) -> Asked:
    shown = ", ".join(labels)
    noun = "picture" if len(labels) == 1 else "pictures"
    ask = f"Does the skin of {name} have the colour it has in reference {noun} {shown}?"
    look = (
        f"Open {shown} (listed under references; a line marked NOT FOUND there cannot be "
        f"opened) and compare the skin of the face, neck and hands of {name} with "
        f"{'it' if len(labels) == 1 else 'each of them'}: hue, saturation and warmth. Fail when "
        "the skin reads grey, ashen, washed out or of another tone than there. Pass when the "
        "light of the picture explains the shift, such as warm lamp light or a cool shadow, and "
        "the skin keeps its colour under it. Answer unverified when the skin is too small or "
        "covered to compare, or when no picture to compare with can be opened."
    )
    return Asked(f"{SKIN_KEY}:{name}", "major", COLOUR_TAG, ask, look, labels=labels)


def _person(
    name: str, labels: tuple[str, ...], colours: ReferenceColours
) -> tuple[Asked | None, list[str]]:
    lost = [label for label in labels if label in colours.lost]
    compared = tuple(label for label in labels if label not in colours.lost)
    if not compared:
        return None, [
            f"no skin colour question for {name}: every reference ({', '.join(lost)}) was found "
            "to have lost colour when judged"
        ]
    notes = []
    if lost:
        notes.append(
            f"skin colour of {name} leaves out {', '.join(lost)}: found to have lost colour "
            "when judged"
        )
    unmeasured = [label for label in compared if label in colours.unmeasured]
    if unmeasured:
        notes.append(
            f"skin colour of {name}: the colour of {', '.join(unmeasured)} was not measured, "
            "so a grey reference is not ruled out"
        )
    return _skin(name, compared), notes


def skin_questions(
    shows: RequestShows, references: Mapping[str, tuple[str, ...]], colours: ReferenceColours
) -> ShowsQuestions:
    """A major `skin_colour` question per person whose face is seen and has references.

    A reference whose own colour was found lost is left out: it would compare grey with grey.
    """
    if not isinstance(shows, RequestShows):
        raise ValueError(f"shows must be RequestShows, got {quoted(shows)}")
    if not isinstance(colours, ReferenceColours):
        raise ValueError(f"colours must be ReferenceColours, got {quoted(colours)}")
    # A picture drawn without colour on purpose has no skin colour to hold against a reference.
    if shows.people is None or shows.palette == "monochrome":
        return ShowsQuestions(())
    asked: list[Asked] = []
    notes: list[str] = []
    for person in shows.people:
        found = references.get(person.name.strip().casefold())
        # A hidden face, or one with no picture to hold it against, has no skin to compare.
        if not person.face_seen or found is None:
            continue
        question, said = _person(person.name, found, colours)
        asked += [] if question is None else [question]
        notes += said
    LOG.debug("skin colour: %d question(s), %d note(s)", len(asked), len(notes))
    return ShowsQuestions(tuple(asked), tuple(notes))


def take_colour_questions(shows: RequestShows | None) -> list[Asked]:
    """The question of a take's colour from its first cell to its last, which the still's skin
    question cannot see; none where the plan draws the picture without colour on purpose.
    """
    if shows is not None and not isinstance(shows, RequestShows):
        raise ValueError(f"shows must be RequestShows or None, got {quoted(shows)}")
    if shows is not None and shows.palette == "monochrome":
        return []
    lighting = None if shows is None or shows.place is None else shows.place.lighting
    named = f" The place names: {lighting}." if lighting else ""
    ask = (
        "Does the colour of the take hold from the first cell to the last frame, in the whole "
        "picture and in each person?"
    )
    look = (
        "Compare the first cell with each later cell and the large last frame: how saturated the "
        "whole picture is, the warm and cool colours of the light, and the skin, hair and "
        f"clothes of each person against their references.{named} Fail when the whole picture "
        "drains toward grey or black and white, when a colour of light that the first cell shows "
        "is gone later, or when one person or one part of the picture is grey, at any cell, "
        "while the rest of the picture or their references hold colour. A change of light or "
        "exposure that the scene itself explains is no fault. A drain toward grey and a shift "
        "of colour are a fail by default, whatever the prompt says. They are no fail only when "
        "both hold: the prompt or the plan declares black and white, monochrome or a "
        "desaturated look, in whatever language it is written, and the reference pictures on "
        "this sheet are themselves monochrome or desaturated. Then that look is the colour to "
        "hold, and only a change of the declared look between cells is a fail, as when a tint "
        "goes or a colour appears. A declared look beside references that hold colour exempts "
        "nothing. Name the cells where it shows, and for a pass write the evidence 'colour as "
        "in the first cell and the references'."
    )
    LOG.debug("a colour-holds question, place light named: %s", bool(lighting))
    held = Asked(
        COLOUR_HOLDS_KEY, "major", COLOUR_TAG, ask, look, evidence_required=True, timed=True
    )
    return [held]
