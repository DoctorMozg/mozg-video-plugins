"""A take that opens on the plate of its place: which views of the place the plan holds to send."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.judge_answer import QuestionAnswer
from falkit.plan_input import references_in
from falkit.plan_model import Plan, Step
from falkit.plan_shows import ShownView

LOG = logging.getLogger(__name__)

# A generator that ignores the setting picture's view shows it for a second or two before it cuts
# to the planned framing; the limit is a guess from four takes of one film (UNTESTED).
OPENING_S = 2.5
# The questions whose fault is a jump of framing: a cut, a flash, a camera that pulls out.
OPENING_QUESTIONS = ("static_holds", "cut_seen", "scene_flash")
_NO_SHOT = "its own size and angle"


@dataclass(frozen=True)
class PlateOpening:
    """The plate a take was sent as its setting, the views of that place the plan could send
    instead (empty when it holds none), and the shot they have to match, in words."""

    plate: str
    views: tuple[str, ...]
    shot: str


def _place_of(step: Step) -> str | None:
    shows = step.shows
    return None if shows is None or shows.place is None else shows.place.name


def _shows_no_one(step: Step) -> bool:
    """An image whose request states what it shows, and shows no person and no prop."""
    shows = step.shows
    return step.kind == "image" and shows is not None and not shows.people and not shows.props


def _view_of(step: Step) -> ShownView | None:
    shows = step.shows
    return None if shows is None or shows.place is None else shows.place.view


def _marked(plan: Plan, place: str | None) -> bool:
    """Whether the plan marks a picture of this place as a view (`shows.place.view`, from
    generation-plan 0.11.0). The plans without a mark are those written before 0.11.0 and the
    places a 0.11.0 plan draws as a single plate; their views are told by the edits they make."""
    return any(
        step.kind == "image" and _place_of(step) == place and _view_of(step) is not None
        for step in plan.steps
    )


def _is_view(step: Step, plan: Plan, place: str | None) -> bool:
    """A picture of the place that is a view of it: marked as one, else, where the place marks
    none, a picture that edits another picture of the place."""
    if _marked(plan, place):
        return _view_of(step) is not None
    return any(
        (earlier := plan.step(each)) is not None and _place_of(earlier) == place
        for each in step.depends_on
    )


def _drawn_once(step: Step) -> bool:
    """Not a picture made again or mended: the redraw of a view is not a second view."""
    return step.redraws is None and step.fixes is None


def _setting(plan: Plan, step: Step, place: str | None) -> Step | None:
    """The first picture the take is sent that shows its place alone."""
    for reference in references_in(step.input):
        target = plan.step(reference.target)
        if target is not None and _shows_no_one(target) and _place_of(target) == place:
            return target
    return None


def _shot_words(step: Step) -> str:
    context = step.context
    if context is None or context.size is None:
        return _NO_SHOT
    angle = "" if context.angle is None else f", {context.angle}"
    return f"a {context.size} shot{angle}"


def _opens_early(faults: Sequence[QuestionAnswer]) -> bool:
    return any(
        fault.question.key.split(":")[0] in OPENING_QUESTIONS
        and fault.from_s is not None
        and fault.from_s <= OPENING_S
        for fault in faults
    )


def plate_opening(faults: Sequence[QuestionAnswer], plan: Plan, step: Step) -> PlateOpening | None:
    """Whether the take jumped to its planned framing in its first seconds from a setting picture
    that is the plate of its place, with the views of that place the plan holds."""
    place = _place_of(step)
    if step.kind != "video" or place is None or not _opens_early(faults):
        return None
    setting = _setting(plan, step, place)
    if setting is None or _is_view(setting, plan, place):
        return None
    views = tuple(
        each.id
        for each in plan.steps
        if _shows_no_one(each)
        and _place_of(each) == place
        and setting.id in each.depends_on
        and _drawn_once(each)
        and _is_view(each, plan, place)
    )
    LOG.info("%s opens on plate %s; the plan holds %d view(s)", step.id, setting.id, len(views))
    return PlateOpening(setting.id, views, _shot_words(step))
