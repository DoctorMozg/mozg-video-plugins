"""The two requests of a cut-in and their price: a close still edited from a frame of the master's
take, then a short image-to-video take that opens on it, laid over the master as an insert.

The prompts and the choice of image-to-video are UNTESTED on fal. `falkit plan fill` makes a take
from a master's own request in the same way, and the two meet in `take_input`.
"""

from __future__ import annotations

import logging
import math
import posixpath
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.cutin_propose import Moment
from falkit.estimate import Estimate, Estimator
from falkit.judge_edit import EDIT_ENDPOINT, edit_settings
from falkit.models import Models, UnpricedError
from falkit.plan_model import Step
from falkit.plan_schema import PlanSchemas
from falkit.schemas_input import InputSchema

LOG = logging.getLogger(__name__)

Json = dict[str, object]
_FROM_PICTURE = "image-to-video"
# What the take sets itself: the picture it opens on and its length and sound, and what would pull
# it away from that picture (other pictures, clips, a driving track) or repeat the master's draw.
_SET_BY_THE_TAKE = frozenset(
    {
        "prompt",
        "image_url",
        "image_urls",
        "end_image_url",
        "video_urls",
        "audio_urls",
        "target_audio_url",
        "duration",
        "generate_audio",
        "seed",
    }
)
_SIZE_FIELDS = ("resolution", "aspect_ratio")
_STILL_ACTION = (
    "A close, tight view of the point of the action in this picture, at the moment it happens: "
    "the hands and what they touch. Keep the place, the light, the colours, the look and the "
    "people of the picture; add nothing new."
)
_STILL_PROP = (
    "A close, tight view of {subject} as it appears in this picture. Keep the place, the light, "
    "the colours and the look of the picture; add nothing new."
)
_STILL_REACTION = (
    "A close view of {subject} in this picture, listening to what is said: the mouth closed, the "
    "eyes on the one who speaks. Keep the place, the light, the colours and the look of the "
    "picture; add nothing new."
)
_TAKE_ACTION = (
    "Close detail. The action in the picture goes on and finishes. The camera stays still."
)
_TAKE_PROP = "Close detail of {subject}. Nothing else enters the frame. The camera stays still."
_TAKE_REACTION = (
    "Close view of {subject} listening. The face reacts a little to what is heard; the mouth stays "
    "closed. Nothing else enters the frame. The camera stays still."
)


@dataclass(frozen=True)
class Cutin:
    """An insert proposed over a master: `id` is the shot it makes, `shot` the shot it covers."""

    id: str
    master: Step
    shot: str
    moment: Moment
    seconds: float


@dataclass(frozen=True)
class CutinRequests:
    """The requests that make a cut-in, in the order to run them, and what they cost together."""

    still: Json
    take: Json
    # What the still and the take cost; None where one cannot be priced, and `note` says why.
    prices: tuple[Estimate, Estimate] | None
    note: str | None = None

    @property
    def expected_usd(self) -> float | None:
        return None if self.prices is None else sum(each.expected_usd for each in self.prices)

    @property
    def worst_case_usd(self) -> float | None:
        return None if self.prices is None else sum(each.worst_case_usd for each in self.prices)


def shot_of(master: Step) -> str:
    """The shot a master's take plays: its link, else its own id."""
    return master.links.shot_id or master.id


def from_picture(endpoint: str, models: Models) -> str | None:
    """The image-to-video endpoint of the model a master uses, if the data prices one."""
    sibling = f"{posixpath.dirname(endpoint)}/{_FROM_PICTURE}"
    return sibling if sibling in models.endpoints() else None


def build_cutin(cutin: Cutin, estimator: Estimator, schemas: PlanSchemas) -> CutinRequests | None:
    """The still and the take of a cut-in with their price; None where the master's model has no
    image-to-video endpoint to open the take on the still."""
    master = cutin.master
    endpoint = from_picture(master.endpoint, estimator.models)
    if endpoint is None:
        LOG.info(
            "no image-to-video endpoint beside %s, so %s is not offered", master.endpoint, cutin.id
        )
        return None
    still = _still(cutin, schemas)
    take = _take(cutin, endpoint, schemas)
    prices, note = _price(still, take, estimator)
    return CutinRequests(still, take, prices, note)


def take_input(
    master: Step, endpoint: str, prompt: str, picture: str, seconds: float, schemas: PlanSchemas
) -> Json:
    """The input of a short take that opens on a picture, in the settings of the master's own."""
    found = schemas.find(endpoint)
    fields: Json = {"prompt": prompt, "image_url": picture}
    for name, value in master.input.items():
        if found is None or value is None or name in _SET_BY_THE_TAKE or not found.has_field(name):
            continue
        offered = _offered(found, name, value)
        if name in _SIZE_FIELDS or _is_listed(found, name, offered):
            fields[name] = offered
        else:
            LOG.info("%s: %s=%r is not offered by %s, left out", master.id, name, value, endpoint)
    if found is not None and found.has_field("generate_audio"):
        fields["generate_audio"] = False
    asked = _whole_seconds(seconds, found)
    fields["duration"] = str(asked) if isinstance(master.input.get("duration"), str) else asked
    return fields


def _offered(found: InputSchema, name: str, value: object) -> object:
    """The master's value where the endpoint offers it; a take that opens on a picture takes the
    picture's own ratio (`auto`) when the master's ratio is not one of the endpoint's."""
    listed = found.values(name)
    if not listed or value in listed:
        return value
    return "auto" if name == "aspect_ratio" and "auto" in listed else value


def _is_listed(found: InputSchema, name: str, value: object) -> bool:
    listed = found.values(name)
    return not listed or value in listed


def _whole_seconds(seconds: float, found: InputSchema | None) -> int:
    """The least whole number of seconds the endpoint offers that holds the insert."""
    wanted = math.ceil(seconds - 1e-9)
    listed = () if found is None else found.values("duration")
    numbers = sorted(int(each) for each in listed if isinstance(each, str) and each.isdigit())
    return next((each for each in numbers if each >= wanted), wanted)


def _prompt(moment: Moment, action: str, prop: str, reaction: str) -> str:
    if moment.subject is None:
        return action
    return (reaction if moment.kind == "reaction" else prop).format(subject=moment.subject)


def _still(cutin: Cutin, schemas: PlanSchemas) -> Json:
    master, moment = cutin.master, cutin.moment
    prompt = _prompt(moment, _STILL_ACTION, _STILL_PROP, _STILL_REACTION)
    settings = edit_settings(master.input, schemas)
    request: Json = {
        "id": f"{cutin.id}-still",
        "kind": "image",
        "endpoint": EDIT_ENDPOINT,
        "input": {
            "prompt": prompt,
            "image_urls": [f"@frame:{master.id}:{moment.file_s:.2f}"],
            **settings.fields,
            "num_images": 1,
        },
        "depends_on": [master.id],
    }
    if master.out is not None:
        request["out"] = "media/frames"
    return request


def _take(cutin: Cutin, endpoint: str, schemas: PlanSchemas) -> Json:
    master, moment = cutin.master, cutin.moment
    prompt = _prompt(moment, _TAKE_ACTION, _TAKE_PROP, _TAKE_REACTION)
    fields = take_input(master, endpoint, prompt, f"@ref:{cutin.id}-still", cutin.seconds, schemas)
    asked = float(str(fields["duration"]))
    request: Json = {
        "id": cutin.id,
        "kind": "video",
        "endpoint": endpoint,
        "input": fields,
        "depends_on": [f"{cutin.id}-still"],
        "expect": {"duration_s": asked},
        "links": {"shot_id": cutin.id},
        "insert": {
            "over": cutin.shot,
            "at_s": round(moment.at_s, 3),
            "seconds": cutin.seconds,
        },
    }
    if master.out is not None:
        request["out"] = posixpath.join(posixpath.dirname(master.out), cutin.id)
    return request


def _price(
    still: Json, take: Json, estimator: Estimator
) -> tuple[tuple[Estimate, Estimate] | None, str | None]:
    """The two calls priced; neither counts where one cannot be priced."""
    try:
        one = estimator.estimate(str(still["endpoint"]), _input(still))
        two = estimator.estimate(str(take["endpoint"]), _input(take))
    except UnpricedError as error:
        LOG.warning("a cut-in cannot be priced: %s", error)
        return None, f"cannot be priced: {error}"
    return (one, two), None


def _input(request: Mapping[str, object]) -> Mapping[str, object]:
    body = request["input"]
    assert isinstance(body, Mapping)
    return body
