"""A request that fills a gap: it opens on a frame and runs the missing seconds plus a margin."""

from __future__ import annotations

import copy
import math
import posixpath
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from falkit.cutin_requests import shot_of, take_input
from falkit.inputs import check_input
from falkit.ledger_cli_write import Refusal
from falkit.models import Models
from falkit.plan_model import FillKind, Step
from falkit.plan_schema import PlanSchemas
from falkit.text import quoted

Json = dict[str, object]
FIRST_FRAME_FIELD = "image_url"
# What the request says about the old shot and no longer holds for the new action.
_DROPPED = (
    "joins",
    "key",
    "fixes",
    "redraws",
    "repairs",
    "premise",
    "context",
    "est_usd",
    "prompt_source",
)
_OPENS_ON_A_FRAME = "image-to-video"
# What a fill leaves alone, said as what stays instead of "keep everything".
UNTOUCHED = (
    "Everything else stays as in the opening picture: the faces, hair and clothes of the people, "
    "the place, the light and the camera position."
)
_DESCRIPTION = re.compile(r"^integrated_multimodal_description:", re.MULTILINE)
_LABEL = re.compile(r"^(?:overall_soundscape|non_diegetic_music):", re.MULTILINE)
_NO_FRAME = ("text-to-video", "reference-to-video")


@dataclass(frozen=True)
class FillSpec:
    """How a fill opens and what it covers: the frame it is cut from and the seconds it plays."""

    kind: FillKind
    source: str
    at_s: float
    seconds: float
    action: str = ""
    # Input fields the user set by hand; they go over what the master carries.
    fields: Mapping[str, object] = field(default_factory=dict)


def frame_marker(source: str, at_s: float) -> str:
    """The `@frame:` form for the second of the take of `source`, to three decimals."""
    seconds = format(round(at_s, 3), "f").rstrip("0").rstrip(".")
    return f"@frame:{source}:{seconds or '0'}"


def fill_endpoint(step: Step, models: Models) -> str:
    """The endpoint that opens on a frame: the request's own, else its image-to-video sibling."""
    if FIRST_FRAME_FIELD in step.input:
        return step.endpoint
    family, _, name = step.endpoint.rpartition("/")
    sibling = f"{family}/{_OPENS_ON_A_FRAME}"
    if name in _NO_FRAME and sibling in models.endpoints():
        return sibling
    raise Refusal(
        f"{step.id} sends no start frame and {step.endpoint} has no image-to-video endpoint this "
        "tool knows, so a fill cannot open on a frame"
    )


def fill_input(step: Step, spec: FillSpec, asked: int, endpoint: str, schemas: PlanSchemas) -> Json:
    """The input of the fill: the action over the frame, made like any short take that opens on a
    picture, in the size and the settings of the request it follows.
    """
    prompt = fill_prompt(step, spec)
    body = take_input(step, endpoint, prompt, frame_marker(spec.source, spec.at_s), asked, schemas)
    return body | dict(spec.fields)


def fill_prompt(step: Step, spec: FillSpec) -> str:
    """The action, what stays untouched, and the shot's literals; a master written as an H3 record
    keeps its record: the first line, the sound fields and their order stay, and only the
    description is the fill's."""
    body = " ".join(text for text in [spec.action.strip(), UNTOUCHED, *_literals(step)] if text)
    master = step.input.get("prompt")
    if not isinstance(master, str):
        return body
    opened = _DESCRIPTION.search(master)
    if opened is None:
        return body
    later = _LABEL.search(master, opened.end())
    rest = "" if later is None else f"\n\n{master[later.start() :].rstrip()}"
    return f"{master[: opened.end()]} {body}{rest}"


def _literals(step: Step) -> tuple[str, ...]:
    """The sentences the shot's prompt must keep; the fill is a part of that shot."""
    return () if step.context is None else step.context.prompt_literals or ()


def asked_seconds(
    step: Step, spec: FillSpec, endpoint: str, schemas: PlanSchemas, margin_s: float
) -> int:
    """Whole seconds to ask: the seconds to cover and the margin, up to what the endpoint takes."""
    wanted = max(1, math.ceil(spec.seconds + margin_s - 1e-9))
    body = fill_input(step, spec, wanted, endpoint, schemas)
    problems = check_input(schemas.schema(endpoint), body)
    if any(problem.path.endswith("duration") for problem in problems):
        raise Refusal(
            f"no duration of {spec.seconds:g} s and a margin fits {endpoint}: "
            f"its schema refuses {body['duration']!r}"
        )
    return int(str(body["duration"]))


def fill_request(
    parent: Mapping[str, object],
    step: Step,
    new_id: str,
    endpoint: str,
    spec: FillSpec,
    asked: int,
    schemas: PlanSchemas,
) -> Json:
    """The request document of the fill, made from the document of the request it follows."""
    request: Json = copy.deepcopy(dict(parent))
    body = fill_input(step, spec, asked, endpoint, schemas)
    for name in _DROPPED:
        request.pop(name, None)
    request.update(
        {
            "id": new_id,
            "endpoint": endpoint,
            "input": body,
            "depends_on": [spec.source],
            "expect": _expect(step, spec, asked, body),
            "fills": {"after": step.id, "kind": spec.kind, "seconds": spec.seconds},
            "links": {"shot_id": new_id},
        }
    )
    _own_folder(request, new_id)
    _without_motion(request)
    return request


def _expect(step: Step, spec: FillSpec, asked: int, body: Json) -> Json:
    expect: Json = {"duration_s": asked, "window": {"in_s": 0, "out_s": spec.seconds}}
    for name in ("width", "height", "fps", "has_audio"):
        value = getattr(step.expect, name)
        if value is not None:
            expect[name] = value
    # The take is made without sound where the endpoint has a switch for it.
    if body.get("generate_audio") is False and "has_audio" in expect:
        expect["has_audio"] = False
    return expect


def _own_folder(request: Json, new_id: str) -> None:
    """The fill's takes go beside the parent's, in a folder named after the fill: the parent's own
    folder may carry its shot's name (a redraw) and is not the fill's to write into."""
    folder = request.get("out")
    if isinstance(folder, str):
        request["out"] = posixpath.join(posixpath.dirname(folder), new_id)


def _without_motion(request: Json) -> None:
    """The motion of the old shot is not the fill's action, and the judge asks from it."""
    shows = request.get("shows")
    if isinstance(shows, dict):
        shows.pop("motion", None)


def new_fill_id(steps: Iterable[Step], step: Step) -> str:
    """`<shot>-fill`, then `<shot>-fill-2`, `-3` and on, for the first the plan uses neither as a
    request nor as a shot. The fill is a shot of its own, so the ledger never counts its take as
    another attempt of the shot it follows."""
    taken = {name for each in steps for name in (each.id, each.links.shot_id) if name}
    base = f"{shot_of(step)}-fill"
    number = 1
    while (name := base if number == 1 else f"{base}-{number}") in taken:
        number += 1
    return name


def require_action(text: str) -> str:
    if not text.strip():
        raise Refusal(f"a fill needs the action it shows, got {quoted(text)}")
    return text.strip()
