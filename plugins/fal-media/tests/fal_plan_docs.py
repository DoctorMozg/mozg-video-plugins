"""Builders of plan documents and plan files for the plan tests: one valid toy plan to vary."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path

from fal_fetch_docs import FakeRunner
from fal_ledger_docs import event, reserved, state_of
from fal_plan_schema_docs import MemorySchemas, object_schema
from falkit.billable_request import read_marker
from falkit.estimate import Estimator
from falkit.ledger_events import Event
from falkit.media_links import MediaResolver
from falkit.models import Models
from falkit.plan_checks import PlanChecker
from falkit.plan_input import MARKER_FIELD, SeedRange, episode_scope, marker_seed
from falkit.plan_loader import parse_plan, read_plan
from falkit.plan_media import PUBLIC_NOTICE, MediaChecker
from falkit.plan_model import Plan, Step
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import PlanStatus, status_as_sent
from falkit.request_hash import input_sha256
from falkit.schemas import PinnedSchemas

Json = dict[str, object]
MakeFile = Callable[[str, bytes | str], Path]

CLIP = "bytedance/seedance-2.5/text-to-video"
FROM_IMAGES = "bytedance/seedance-2.5/reference-to-video"
IMAGE_TO_VIDEO = "bytedance/seedance-2.5/image-to-video"
PLATE = "google/nano-banana-2.1"
VOICE = "fal-ai/elevenlabs/tts/eleven-v3"
MUSIC = "fal-ai/elevenlabs/music"
SOUND = "fal-ai/stable-audio-25/text-to-audio"

# Only the harbour example names local media: its s03 continues from the tail of s02.
EXAMPLE_NOTES: dict[str, tuple[str, ...]] = {
    "harbour-morning": (PUBLIC_NOTICE,),
    "night-market": (PUBLIC_NOTICE, "prompts: 1 of 10 written by agents"),
}

# Marks a key that a test leaves out, as None is a value a test may want to put in.
ABSENT = object()


def without_absent(body: Json) -> Json:
    return {key: value for key, value in body.items() if value is not ABSENT}


def request(**changes: object) -> Json:
    """A video request with an id, a kind, an endpoint and an input; `changes` go over them."""
    body: Json = {"id": "clip", "kind": "video", "endpoint": CLIP, "input": {"duration": "4"}}
    return without_absent(body | changes)


def plate(**changes: object) -> Json:
    body: Json = {
        "id": "plate",
        "kind": "image",
        "endpoint": PLATE,
        "input": {"prompt": "a pier at dawn"},
    }
    return without_absent(body | changes)


def voice(**changes: object) -> Json:
    body: Json = {
        "id": "voice",
        "kind": "speech",
        "endpoint": VOICE,
        "input": {"text": "Good morning"},
    }
    return without_absent(body | changes)


# Prompt mode: music v2.5 takes `music_length_ms` only beside `prompt`.
BED_INPUT: Json = {"prompt": "a calm piano bed", "music_length_ms": 16000}


def bed(**changes: object) -> Json:
    body: Json = {"id": "bed", "kind": "music", "endpoint": MUSIC, "input": dict(BED_INPUT)}
    return without_absent(body | changes)


def ambience(**changes: object) -> Json:
    body: Json = {
        "id": "ambience",
        "kind": "sound",
        "endpoint": SOUND,
        "input": {"prompt": "rain on a tin roof", "seconds_total": 30},
    }
    return without_absent(body | changes)


def clip_from(*targets: str, **changes: object) -> Json:
    """A clip that takes the output of the named requests as its reference images."""
    body = request(
        id="shot",
        endpoint=FROM_IMAGES,
        input={"duration": "4", "image_urls": [f"@ref:{name}" for name in targets]},
        depends_on=list(targets),
    )
    return without_absent(body | changes)


def linked(name: str, *needs: str, by: str = "both") -> Json:
    """An image request that waits for `needs` through depends_on, `@ref:` strings, or both."""
    body: Json = {"id": name, "kind": "image", "endpoint": PLATE, "input": {"prompt": name}}
    if by != "depends_on" and needs:
        body["input"] = {"prompt": name, "image_urls": [f"@ref:{target}" for target in needs]}
    if by != "ref" and needs:
        body["depends_on"] = list(needs)
    return body


def plan(*requests: object, **changes: object) -> Json:
    body: Json = {
        "contract_version": "0.1.0",
        "plan_id": "demo",
        "project": "demo",
        "requests": list(requests) or [request()],
    }
    return without_absent(body | changes)


def vertical_plan() -> Json:
    """A 9:16 plan: a plate, a clip made from it that takes only `auto`, and a clip from text."""
    shot = request(
        id="shot",
        endpoint=IMAGE_TO_VIDEO,
        input={"image_url": "@ref:plate", "prompt": "waves"},
        depends_on=["plate"],
    )
    wide = request(id="wide", input={"prompt": "a harbour"})
    return plan(plate(), shot, wide, defaults={"aspect_ratio": "9:16"})


def write_plan(make_file: MakeFile, document: object, name: str = "plan.json") -> Path:
    return make_file(name, json.dumps(document))


def parsed(document: object) -> Plan:
    """The plan of a document that fits the contract; a fault fails the test that built it."""
    result = parse_plan(document)
    assert result.problems == ()
    assert result.plan is not None
    return result.plan


def plan_of(*requests: Json, **changes: object) -> Plan:
    return parsed(plan(*requests, **changes))


def step_of(**changes: object) -> Step:
    """The one step of a plan whose only request is the video request varied by `changes`."""
    return plan_of(request(**changes)).steps[0]


@cache
def shipped_models() -> Models:
    return Models.load()


def shipped_estimator() -> Estimator:
    """Prices with the data the plugin ships, on a fixed day so no row goes stale mid-run."""
    return Estimator(shipped_models(), lambda: date(2026, 10, 24))


def _loose_document(marked: bool) -> dict[str, object]:
    names = ["resolution", "aspect_ratio", "generate_audio", *([MARKER_FIELD] if marked else [])]
    return object_schema({name: {} for name in names}, open_ended=True)


@cache
def _loose_documents() -> dict[str, dict[str, object]]:
    """Per priced endpoint, a schema that takes any field; the marker field where fal has it."""
    pinned = PinnedSchemas()
    return {
        endpoint: _loose_document(pinned.input_schema(endpoint).has_field(MARKER_FIELD))
        for endpoint in shipped_models().endpoints()
    }


def loose_schemas() -> MemorySchemas:
    """Schemas for the tests that are not about inputs: they take any field a plan test uses."""
    return MemorySchemas(_loose_documents())


def no_media() -> MediaChecker:
    """A media checker that fails the test the moment it starts a process."""
    return MediaChecker(shipped_models(), FakeRunner())


def shipped_checker() -> PlanChecker:
    """The checker on the shipped prices and the loose schemas."""
    schemas = PlanSchemas(loose_schemas())
    return PlanChecker(shipped_models(), shipped_estimator(), schemas, no_media())


def pinned_checker() -> PlanChecker:
    """The checker on the shipped prices and the pinned schemas the plugin ships."""
    schemas = PlanSchemas(PinnedSchemas())
    return PlanChecker(shipped_models(), shipped_estimator(), schemas, no_media())


def problems_in(document: Plan) -> tuple[str, ...]:
    """What `falkit plan check` finds in a plan that fits the contract, on the loose schemas."""
    return shipped_checker().review(document).problems


FILE_URL = "https://v3.fal.media/files/out.mp4"
LINK = "https://v3.fal.media/files/plate.png"
OTHER_LINK = "https://v3.fal.media/files/retake.png"
# What the requests `plate()` and `request()` send, the video one with its first marker.
PIER: Json = {"prompt": "a pier at dawn"}
DEMO_SCOPE = episode_scope("demo")


def demo_marker(owner: str, take: int, plan_id: str = "demo") -> str:
    """The marker of take `take` of request `owner`, scoped as falkit scopes it for a plan id."""
    return f"{owner}.{episode_scope(plan_id)}-a{take}"


CLIP_A1: Json = {"duration": "4", "end_user_id": demo_marker("clip", 1)}
CLIP_A2: Json = {"duration": "4", "end_user_id": demo_marker("clip", 2)}
# What the input check says of an image request that has no prompt, and what a standing makes of it.
NO_PROMPT = "input/prompt is required, but missing"
NO_PROMPT_STANDING = f"its input has 1 problem(s), the first: {NO_PROMPT}"

# The rows that follow the reservation of a call in each state it can end in.
_STAGES: Mapping[str, tuple[str, ...]] = {
    "reserved": (),
    "pending": ("pending",),
    "completed": ("pending", "completed"),
    "fetched": ("pending", "completed", "fetched"),
    "verified": ("pending", "completed", "fetched", "verified"),
    "cancelled": ("pending", "cancelled"),
    "orphaned": ("orphaned",),
    "released": ("released",),
    "failed": ("failed",),
    "refused": ("refused",),
}
CALL_STATES = tuple(_STAGES)


def demo_seed(owner: str, take: int) -> int:
    """The seed marker of take `take` of request `owner` in the plan `plan()` makes."""
    return marker_seed(f"{owner}.{DEMO_SCOPE}", take, SeedRange())


def demo_marked(payload: Mapping[str, object]) -> Mapping[str, object]:
    """The payload with its `<id>-aN` marker scoped as falkit does for the plan `plan()` makes."""
    marker = payload.get(MARKER_FIELD)
    if not isinstance(marker, str) or "-a" not in marker:
        return payload
    owner, _, take = marker.rpartition("-a")
    if not take.isdigit() or not owner or re.search(r"\.[0-9a-f]{6}$", owner):
        return payload
    return {**payload, MARKER_FIELD: demo_marker(owner, int(take))}


@dataclass(frozen=True)
class Call:
    """A billable call as the ledger holds it: what was sent, and how far the job got."""

    tool_use_id: str
    endpoint: str
    payload: Mapping[str, object]
    state: str = "verified"
    started: float = 100.0
    url: str | None = FILE_URL
    file_url: str | None = None
    charged_usd: float = 1.0
    reserved_usd: float = 2.0
    asked: bool = False
    # Where the fetched file lies and the hash of its bytes, for a request that a tail is cut from.
    file_path: str = "out"
    file_sha256: str | None = None
    # The error a failed or refused call filed, over the plain one of the test ledger.
    error: Mapping[str, object] | None = None
    # True for a call written before markers carried the scope of their plan.
    legacy: bool = False
    # Further pictures of a call that made several: (path, sha256, link) each, after the first.
    more_files: tuple[tuple[str, str, str], ...] = ()
    # What ffprobe measured in the fetched file, as fetch records it.
    probe: Mapping[str, object] | None = None

    def rows(self) -> list[Event]:
        """The rows the hooks would have filed for the call, in order."""
        sent = self.payload if self.legacy else demo_marked(self.payload)
        marker = read_marker(sent)
        first = reserved(
            self.tool_use_id,
            self.started,
            endpoint=self.endpoint,
            input_sha256=input_sha256(sent),
            usd_reserved=self.reserved_usd,
            asked=self.asked or None,
            **({"marker": marker} if marker is not None else {}),
        )
        later = [
            event(kind, self.started + after, tool_use_id=self.tool_use_id, **self._fields(kind))
            for after, kind in enumerate(_STAGES[self.state], 1)
        ]
        return [first, *later]

    def _file(self, url: str) -> Json:
        record: Json = {"path": self.file_path, "url": url}
        if self.file_sha256 is not None:
            record["sha256"] = self.file_sha256
        if self.probe is not None:
            record["probe"] = dict(self.probe)
        return record

    def _urls(self) -> list[Json]:
        first: list[Json] = [] if self.url is None else [{"path": "out", "url": self.url}]
        return first + [{"path": path, "url": url} for path, _, url in self.more_files]

    def _files(self, fetched: str | None) -> list[Json]:
        first = [] if fetched is None else [self._file(fetched)]
        return first + [
            {"path": path, "sha256": digest, "url": url} for path, digest, url in self.more_files
        ]

    def _fields(self, kind: str) -> Json:
        """A call with no link at all has a result that names no file."""
        fetched = self.file_url or self.url
        failure: Json = {} if self.error is None else {"error": dict(self.error)}
        fields: Mapping[str, Json] = {
            "pending": {"request_id": f"req-{self.tool_use_id}"},
            "completed": {"urls": self._urls()},
            "fetched": {"files": self._files(fetched)},
            "verified": {"usd_charged": self.charged_usd},
            "failed": failure,
            "refused": failure,
        }
        return dict(fields.get(kind, {}))


def shot_payload(link: str, take: int = 1) -> Json:
    """What the request `clip_from("plate")` sends when `plate` gave this link."""
    return {"duration": "4", "image_urls": [link], "end_user_id": demo_marker("shot", take)}


def rows_of(*calls: Call) -> list[Event]:
    return [row for call in calls for row in call.rows()]


@cache
def shipped_schemas() -> PlanSchemas:
    """The pinned schemas the plugin ships, read once for every test that matches a plan."""
    return PlanSchemas(PinnedSchemas())


def marker_in(plan_file: Path, step_id: str) -> str:
    """The marker the plan file puts on the first take of a request."""
    status = status_as_sent(read_plan(plan_file), state_of(), shipped_schemas())
    item = status.status_of(step_id)
    assert item is not None
    assert isinstance(item.next_marker, str)
    return item.next_marker


def status_for(
    document: Plan,
    *calls: Call,
    input_problems: Mapping[str, tuple[str, ...]] | None = None,
    media: MediaResolver | None = None,
) -> PlanStatus:
    """The plan read against a ledger that holds exactly these calls, and the given wrong inputs."""
    status = status_as_sent(document, state_of(*rows_of(*calls)), shipped_schemas(), media)
    return replace(status, input_problems=input_problems or {})
