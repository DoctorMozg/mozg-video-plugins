"""A request whose `shows` still describe the shot it was copied from."""

from __future__ import annotations

import logging
from pathlib import PurePosixPath

from falkit.plan_input import REF_PREFIX
from falkit.plan_model import Plan, Step
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def _shot_of(plan: Plan, step: Step) -> str | None:
    """The shot of a request: its own link, or the one shot of the takes that build on it."""
    if step.links.shot_id is not None:
        return step.links.shot_id
    shots = {
        other.links.shot_id
        for other in plan.steps
        if step.id in other.depends_on and other.links.shot_id is not None
    }
    return shots.pop() if len(shots) == 1 else None


def place_name(step: Step) -> str | None:
    return step.shows.place.name if step.shows and step.shows.place else None


def _equal_fields(first: Step, second: Step) -> list[str]:
    """The fields among place, props and light that two requests state alike; none if no place."""
    one, two = first.shows, second.shows
    if one is None or two is None or one.place is None or two.place is None:
        return []
    # Two views of one place are two pictures of it, not a copy.
    if (one.place.name, one.place.spec, one.place.view) != (
        two.place.name,
        two.place.spec,
        two.place.view,
    ):
        return []
    found = ["shows.place"]
    found += [f"shows.{key}" for key in ("props", "light") if getattr(one, key) is not None]
    same = all(getattr(one, key) == getattr(two, key) for key in ("props", "light"))
    return found if same else []


def built_on(plan: Plan, step: Step) -> list[Step]:
    """The requests this one is built on, through depends_on or an `@ref:` in its input."""
    named = set(step.depends_on)
    for value in step.input.values():
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str) and item.startswith(REF_PREFIX):
                named.add(item.removeprefix(REF_PREFIX))
    return [found for each in sorted(named) if (found := plan.step(each)) is not None]


def _contradicted_by_inputs(plan: Plan, step: Step) -> str | None:
    """A place that every built-on request with a place names, none of them the request's own."""
    places = {place_name(each) for each in built_on(plan, step)} - {None}
    own = place_name(step)
    if not places or own in places:
        return None
    return sorted(str(place) for place in places)[0]


def copied_shows_notes(plan: Plan) -> tuple[str, ...]:
    """A note for each request whose shows equal another shot's while the pictures it is built
    on show another place: a place plain equality cannot tell from a shared one."""
    notes: list[str] = []
    for step in plan.steps:
        shot = _shot_of(plan, step)
        elsewhere = _contradicted_by_inputs(plan, step)
        if shot is None or elsewhere is None:
            continue
        for source in plan.steps:
            other = _shot_of(plan, source)
            fields = _equal_fields(step, source)
            if other is None or other == shot or not fields:
                continue
            LOG.warning("%s: shows look copied from %s", step.id, source.id)
            notes.append(
                f"{step.id}: {', '.join(fields)} equal those of {source.id}, a request of shot "
                f"{quoted(other)}, but the requests {step.id} is built on show {quoted(elsewhere)} "
                f"and not {quoted(place_name(step))}; {', '.join(fields)} look copied from "
                f"{source.id}, so set shows from the own shot of {step.id} ({quoted(shot)})"
            )
            break
    return tuple(notes)


def copied_out_notes(plan: Plan) -> tuple[str, ...]:
    """A note for each request of a shot whose `out` folder is named after another shot of the
    plan, as a request copied from that shot keeps it, so its takes would land among those."""
    shots = {step.links.shot_id for step in plan.steps} - {None}
    notes: list[str] = []
    for step in plan.steps:
        own, out = step.links.shot_id, step.out
        if own is None or out is None:
            continue
        named = PurePosixPath(out).name
        if named in shots and named != own:
            LOG.warning("%s: out %s is the folder of shot %s", step.id, out, named)
            notes.append(
                f"{step.id}: out is {out}, the folder of shot {quoted(named)}, but {step.id} makes "
                f"shot {quoted(own)}, so its takes would land among those of {quoted(named)}; "
                "set out to the folder of its own shot"
            )
    return tuple(notes)
