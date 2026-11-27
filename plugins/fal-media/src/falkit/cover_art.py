"""The request that makes a cover for a film: one edit of a frame of its key shot, with the plates
of the people it shows, drawn 9:16 with the subject inside the central 3:4 band.

The wording and the choice of endpoint are UNTESTED on fal; a title's spelling is the least
tested part, which is why the judge's sheet asks about it.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.estimate import Estimate, Estimator
from falkit.judge_edit import EDIT_MAX_IMAGES, thinking_fields
from falkit.models import UnpricedError
from falkit.plan_input import REF_PREFIX
from falkit.plan_model import Plan, Step
from falkit.text import quoted

LOG = logging.getLogger(__name__)

Json = dict[str, object]
COVER_ENDPOINT = "google/nano-banana-2.1/edit"
COVER_RATIO = "9:16"
COVER_OUT = "media/covers"
_PREFIX = "cover-"
_FRAME = (
    "Medium close shot at eye level, the camera straight on and level. Image 1 is the frame to "
    "work from, used only for its place, its light, its colours and its look. Compose a vertical "
    "9:16 cover: the subject stands inside the central 3:4 band of the frame, nothing that matters "
    "in the margins above and below it, and the top of the frame is left open and calm for a title."
)
_WITH_PLATE = (
    "Image {number} is {name}, used only for their face, facial features, hair and build; "
    "their clothes come from Image 1."
)
_NO_PLATE = "{name} looks as in Image 1."
_WITH_TITLE = (
    "Draw the title in the open space at the top, in one line of plain large letters, spelled "
    'exactly "{title}"; every other surface in the picture is blank, plain and unlabelled.'
)
_NO_TITLE = "Every surface in the picture is blank, plain and unlabelled."


@dataclass(frozen=True)
class CoverSpec:
    """A cover to make: the video request whose take gives the frame, the second to grab, the
    title to draw (None for a cover with no text)."""

    id: str
    master: Step
    at_s: float | None
    title: str | None = None
    # `@file:` tokens of files that exist already, for a film whose takes ran in another ledger:
    # one stands for the frame, and one for each plate in the order `plates_of` finds them.
    frame_file: str | None = None
    plate_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class CoverRequest:
    """The request of a cover, the people it has no plate for, and its price."""

    request: Json
    # The names of the shown people that no picture of the plan shows alone.
    without_plate: tuple[str, ...]
    price: Estimate | None
    note: str | None = None


def title_problem(title: str) -> str | None:
    """Why a title cannot be quoted into the prompt exactly, or None when it can."""
    if not title.strip():
        return "must hold some text"
    if "\n" in title or "\r" in title:
        return "must be one line"
    if '"' in title:
        return "must not hold a double quote, which would end the quoted spelling"
    return None


def free_id(plan: Plan) -> str:
    """`cover-<n>` with the least n that no request of the plan has."""
    number = 1
    while plan.step(f"{_PREFIX}{number}") is not None:
        number += 1
    return f"{_PREFIX}{number}"


def _is_plate_of(step: Step, name: str) -> bool:
    shows = step.shows
    if step.kind != "image" or step.fixes or step.redraws or shows is None:
        return False
    if shows.cover is not None or shows.people is None or len(shows.people) != 1:
        return False
    return shows.people[0].name.strip().casefold() == name.strip().casefold()


def plates_of(plan: Plan, master: Step) -> tuple[list[tuple[str, str]], list[str]]:
    """For each person the master shows, the id of the picture of the plan that shows them
    alone: the one their `references` name, else the first picture of them; and the names left
    without one."""
    people = () if master.shows is None or master.shows.people is None else master.shows.people
    found: list[tuple[str, str]] = []
    missing: list[str] = []
    for person in people:
        listed = [text.removeprefix(REF_PREFIX) for text in person.references or ()]
        plate = next((each for each in listed if _kind_of(plan, each) == "image"), None)
        if plate is None:
            plate = next((step.id for step in plan.steps if _is_plate_of(step, person.name)), None)
        if plate is None:
            missing.append(person.name)
        elif plate not in (each for _, each in found):
            found.append((person.name, plate))
    return found, missing


def _kind_of(plan: Plan, step_id: str) -> str | None:
    step = plan.step(step_id)
    return None if step is None else step.kind


def _prompt(plates: Sequence[tuple[str, str]], missing: Sequence[str], title: str | None) -> str:
    # Image 1 is the frame, so the plates are Images 2 and on.
    parts = [_FRAME]
    parts += [
        _WITH_PLATE.format(name=name, number=number)
        for number, (name, _) in enumerate(plates, start=2)
    ]
    parts += [_NO_PLATE.format(name=name) for name in missing]
    parts.append(_NO_TITLE if title is None else _WITH_TITLE.format(title=title))
    return " ".join(parts)


def build_cover(spec: CoverSpec, plan: Plan, estimator: Estimator) -> CoverRequest:
    """The edit request of the cover with its price."""
    if spec.title is not None and (problem := title_problem(spec.title)):
        raise ValueError(f"the title {quoted(spec.title)} {problem}")
    plates, missing = plates_of(plan, spec.master)
    if len(plates) + 1 > EDIT_MAX_IMAGES:
        raise ValueError(
            f"{spec.master.id} shows {len(plates)} people with plates, and an edit takes at most "
            f"{EDIT_MAX_IMAGES} pictures with the frame"
        )
    if spec.plate_files and len(spec.plate_files) != len(plates):
        names = ", ".join(name for name, _ in plates) or "nobody"
        raise ValueError(
            f"{len(spec.plate_files)} --plate file(s) given, but the cover needs {len(plates)}: "
            f"one for each of {names}, in that order"
        )
    if spec.frame_file is None and spec.at_s is None:
        raise ValueError("a cover needs the second to grab, or a frame file")
    frame = spec.frame_file or f"@frame:{spec.master.id}:{spec.at_s:.2f}"
    # The plates the plan makes are named by id; a file stands in without waiting for any request.
    sources = spec.plate_files or tuple(f"{REF_PREFIX}{each}" for _, each in plates)
    images = [frame, *sources]
    waits_for = [] if spec.frame_file else [spec.master.id]
    if not spec.plate_files:
        waits_for += [each for _, each in plates]
    request: Json = {
        "id": spec.id,
        "kind": "image",
        "endpoint": COVER_ENDPOINT,
        "input": {
            "prompt": _prompt(plates, missing, spec.title),
            "image_urls": images,
            "aspect_ratio": COVER_RATIO,
            "resolution": "1K",
            **thinking_fields(COVER_ENDPOINT, len(images)),
            "num_images": 1,
        },
        "depends_on": waits_for,
        "shows": _shows(spec, plates, sources),
    }
    # `out` counts from the film folder, which only a plan that names one has.
    if spec.master.out is not None:
        request["out"] = COVER_OUT
    price, note = _price(request, estimator)
    if price is not None:
        request["est_usd"] = round(price.expected_usd, 4)
    LOG.info("cover %s: %s, %d plate(s)", spec.id, frame, len(plates))
    return CoverRequest(request, tuple(missing), price, note)


def _shows(spec: CoverSpec, plates: Sequence[tuple[str, str]], sources: Sequence[str]) -> Json:
    """The people of the master, each with the plate they are drawn from; only a name and the
    plate go over, since what they say or wear in the take has no place on a cover."""
    shown = spec.master.shows
    found: Json = {}
    if shown is not None and shown.people is not None:
        by_name = {
            name.casefold(): source for (name, _), source in zip(plates, sources, strict=True)
        }
        people: list[Json] = []
        for person in shown.people:
            body: Json = {"name": person.name}
            source = by_name.get(person.name.casefold())
            if source is not None:
                body["references"] = [source]
            people.append(body)
        found["people"] = people
    found["cover"] = {} if spec.title is None else {"title": spec.title}
    return found


def _price(request: Json, estimator: Estimator) -> tuple[Estimate | None, str | None]:
    body = request["input"]
    assert isinstance(body, dict)
    try:
        return estimator.estimate(COVER_ENDPOINT, body), None
    except UnpricedError as error:
        LOG.warning("a cover cannot be priced: %s", error)
        return None, f"cannot be priced: {error}"
