"""A take of a set that sends no picture of the set, so the model invents it in every take.

Inserts drawn from text alone gave one desk, porch and door a new shape in each take (one 12-shot
ad, 2026-11-14); a plate of the place, or of its floor plan at another hour, is the answer.
"""

from __future__ import annotations

import logging

from falkit.media_forms import starts_a_form
from falkit.plan_copies import built_on, place_name
from falkit.plan_model import Plan, Step
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def set_plate_problems(plan: Plan, step: Step) -> list[str]:
    """The refusal of a take whose shows name a place that nothing it is built on shows; a local
    file or frame it sends may be that picture, so it counts as one."""
    place = place_name(step)
    if step.kind != "video" or place is None:
        return []
    if any(_same_set(each, step) for each in built_on(plan, step)):
        return []
    if any(_sends_a_form(value) for value in step.input.values()):
        return []
    LOG.warning("%s: no request it is built on shows %s", step.id, place)
    return [
        f"shows.place is {quoted(place)}, but no request it is built on shows that place and it "
        "sends no file of its own, so every take would invent the set; send the plate or a view "
        f"of {quoted(place)} in its references, or a first frame drawn over one"
    ]


def _same_set(plate: Step, take: Step) -> bool:
    """Whether `plate` shows the set of `take`: the same place, or the same floor plan under
    another name, such as the porch by morning sent for the porch at night."""
    if plate.shows is None or plate.shows.place is None or take.shows is None:
        return False
    one, two = plate.shows.place, take.shows.place
    if two is None:
        return False
    return one.name == two.name or (bool(one.spec) and one.spec == two.spec)


def _sends_a_form(value: object) -> bool:
    return any(starts_a_form(each) for each in (value if isinstance(value, list) else [value]))
