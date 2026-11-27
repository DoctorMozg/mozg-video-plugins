"""Boxes around the people of a first or last frame: the judge draws them, and the code measures
the colour inside each against that person's reference pictures (see judge_figure_colour).

How well a judge places a box is UNTESTED.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from falkit.judge_cover import SubjectBox, read_subject_box
from falkit.judge_labels import is_frame
from falkit.plan_model import Plan, Step
from falkit.text import quoted

LOG = logging.getLogger(__name__)

FIGURES_KEY = "figure_boxes"
# Under this share of the picture a side is a few pixels of a sheet's cell (UNTESTED).
MIN_SIDE = 0.02


@dataclass(frozen=True)
class Figure:
    """One person's figure as the judge boxed it."""

    person: str
    box: SubjectBox

    def as_document(self) -> dict[str, float]:
        return {"x": self.box.x, "y": self.box.y, "w": self.box.w, "h": self.box.h}


def figure_names(
    plan: Plan, step: Step, references: Mapping[str, tuple[str, ...]]
) -> tuple[str, ...]:
    """The people to box: those of a still a take is sent as its first or last frame that have a
    picture to hold their colour against, are not shown in a glass and are not drawn grey."""
    shows = step.shows
    if shows is None or shows.people is None or shows.palette == "monochrome":
        return ()
    if not is_frame(plan, step):
        return ()
    return tuple(
        person.name
        for person in shows.people
        if person.seen_in is None and references.get(person.name.strip().casefold())
    )


def figure_lines(names: Sequence[str]) -> list[str]:
    """The block of a sheet that asks for the boxes; nothing where no one is to be boxed."""
    if not names:
        return []
    box = '{"x": 0.2, "y": 0.1, "w": 0.3, "h": 0.8}'
    example = f'"{FIGURES_KEY}": {{"{names[0]}": {box}}}'
    return [
        "figure boxes: the colour of each person's figure is measured against their reference "
        f'pictures, and the code measures it; give the boxes as "{FIGURES_KEY}" in the answer, '
        "or leave it out, and answer every question as asked either way",
        f"  one box for each of {', '.join(names)} who shows in this picture: the smallest box "
        "that holds the figure as it shows, head, body, hands and clothes, whatever part of "
        "them is in frame; leave out a person who does not show",
        "  x and y are the top left corner of the box, w and h its width and height; all four "
        "are fractions (0 to 1) of the picture, counted from its top left corner",
        f"  for example {example}",
    ]


def figures_document(names: Sequence[str]) -> dict[str, object] | None:
    return None if not names else {"key": FIGURES_KEY, "people": list(names)}


def read_figures(names: Sequence[str], raw: object) -> tuple[tuple[Figure, ...], list[str]]:
    """The judge's boxes and every fault in them, each said by what to write."""
    if not names:
        return (), [
            f"{FIGURES_KEY} is for a first or last frame with people who have reference "
            "pictures, and this sheet has none: leave it out"
        ]
    if not isinstance(raw, Mapping):
        return (), [f"{FIGURES_KEY} must be an object of boxes by person, got {quoted(raw)}"]
    by_name = {each.strip().casefold(): each for each in names}
    found: dict[str, Figure] = {}
    problems: list[str] = []
    for given, body in raw.items():
        name = by_name.get(str(given).strip().casefold())
        where = f"{FIGURES_KEY} {quoted(given)}"
        if name is None:
            problems.append(f"{where} is no person of this sheet; they are {', '.join(names)}")
            continue
        if name in found:
            problems.append(f"{where} boxes {name} a second time")
            continue
        box, said = read_subject_box(body, where)
        problems += said
        if box is not None and min(box.w, box.h) < MIN_SIDE:
            problems.append(f"{where} is too small to measure: a side under {MIN_SIDE:g}")
        elif box is not None:
            found[name] = Figure(name, box)
    if problems:
        return (), problems
    ordered = tuple(found[name] for name in names if name in found)
    LOG.debug("%d figure box(es) read", len(ordered))
    return ordered, []
