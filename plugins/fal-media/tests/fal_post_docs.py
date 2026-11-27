"""Answers of fal's tools, and the Post payloads built on them, for the tests of the Post hooks."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from fal_hook_docs import SPEECH, VIDEO, real_payload, tool_call
from fal_ledger_docs import entry_of, event, reserved, rows_of, state_of
from falkit.hook_io import HookPayload, ToolCall
from falkit.ledger_entry import Entry
from falkit.ledger_events import Event

REQUEST_ID = "764cabcf-b745-4b3e-ae38-1200304cf45b"
OTHER_REQUEST_ID = "0c1d2e3f-aaaa-4bbb-8ccc-ddddeeeeffff"
CLIP_URL = "https://v3.fal.media/files/zebra/clip.mp4"
VOICE_URL = "https://v3.fal.media/files/zebra/voice.mp3"
# Typed into a call, echoed back by the server, and never to be found in a row of the ledger.
SECRET_PROMPT = "violet harbour at dusk with a single red kite"


def queue_links(request_id: str = REQUEST_ID, endpoint: str = VIDEO) -> dict[str, str]:
    """The three urls fal gives a queued request, in the form its docs show."""
    base = f"https://queue.fal.run/{endpoint}/requests/{request_id}"
    return {"status_url": f"{base}/status", "response_url": base, "cancel_url": f"{base}/cancel"}


STATUS_URL = queue_links()["status_url"]
RESPONSE_URL = queue_links()["response_url"]
CANCEL_URL = queue_links()["cancel_url"]


def submit_reply(
    request_id: str = REQUEST_ID, endpoint: str = VIDEO, **fields: object
) -> dict[str, object]:
    """What a submit answers at once: the request id, the urls, and the recipe of the call."""
    reply: dict[str, object] = {
        "request_id": request_id,
        **queue_links(request_id, endpoint),
        "recipe": {"endpoint_id": endpoint, "input": {"prompt": SECRET_PROMPT}},
    }
    reply.update(fields)
    return reply


def status_reply(status: str, **fields: object) -> dict[str, object]:
    """What a status check answers."""
    return {"status": status, **fields}


def clip_result() -> dict[str, object]:
    """The output of a finished video job: one file and a seed."""
    return {"video": {"url": CLIP_URL}, "seed": 42}


def voice_result() -> dict[str, object]:
    return {"audio": {"url": VOICE_URL}}


def done_reply(result: dict[str, object] | None = None, **fields: object) -> dict[str, object]:
    """What `run_model` answers when the job finished within the call."""
    body: dict[str, object] = {
        "status": "completed",
        "result": voice_result() if result is None else result,
        "recipe": {"endpoint_id": SPEECH, "input": {"text": SECRET_PROMPT}},
    }
    body.update(fields)
    return body


def policy_error(
    message: str = "The content could not be processed",
    *,
    loc: Sequence[str | int] = ("body", "prompt"),
    categories: Sequence[str] | None = None,
) -> dict[str, object]:
    """The error list of fal for a refused prompt, with the `input` echo it carries."""
    item: dict[str, object] = {
        "loc": list(loc),
        "msg": message,
        "type": "content_policy_violation",
        "url": "https://docs.fal.ai/errors#content_policy_violation",
        "input": SECRET_PROMPT,
    }
    if categories is not None:
        item["categories"] = list(categories)
    return {"detail": [item]}


def as_blocks(body: object) -> list[dict[str, str]]:
    """A body as a tool without an output schema hands it on: text blocks (probe, 2.1.302)."""
    return [{"type": "text", "text": json.dumps(body)}]


def as_string(body: object) -> str:
    """A body as a tool with an output schema hands it on: a JSON string (probe, 2.1.302)."""
    return json.dumps(body, separators=(",", ":"))


def as_structured(body: object) -> dict[str, object]:
    """A body as an MCP result with structured content: the text and the object, side by side."""
    return {"content": as_blocks(body), "structuredContent": body}


def as_plain(body: object) -> object:
    """A body handed on as it is, an object and not text."""
    return body


def recorded_response(name: str) -> object:
    """The `tool_response` of a payload recorded from Claude Code 2.1.302."""
    return json.loads(real_payload(name))["tool_response"]


def after(call: ToolCall, response: object) -> HookPayload:
    """The PostToolUse input of a call that returned `response`."""
    return HookPayload("PostToolUse", call, response=response, duration_ms=12.0)


def answered(call: ToolCall, body: object) -> HookPayload:
    """The PostToolUse input of a call that answered with a JSON body, in blocks."""
    return after(call, as_blocks(body))


def failed(call: ToolCall, error: str | None, interrupted: bool = False) -> HookPayload:
    """The PostToolUseFailure input of a call that reported an error."""
    return HookPayload(
        "PostToolUseFailure", call, error=error, is_interrupt=interrupted, duration_ms=3.0
    )


def poll(
    tool: str,
    tool_use_id: str = "toolu_2",
    request_id: object = REQUEST_ID,
    **extra: object,
) -> ToolCall:
    """A call of `check_job`, `get_job_result` or `cancel_job` on the toy video endpoint.

    A request id of None leaves the field out; any other value goes in as it is.
    """
    fields: dict[str, object] = {"endpoint_id": VIDEO}
    if request_id is not None:
        fields["request_id"] = request_id
    fields.update(extra)
    return tool_call(tool, fields, tool_use_id)


def held(tool_use_id: str = "toolu_1", t: float = 100.0, **fields: object) -> Event:
    """The reservation the Pre hook wrote for a $2.10 video submit."""
    base: dict[str, object] = {"tool": "submit_job", "endpoint": VIDEO, "usd_reserved": 2.1}
    return reserved(tool_use_id, t, **{**base, **fields})


def held_speech(tool_use_id: str = "toolu_1", t: float = 100.0, **fields: object) -> Event:
    """The reservation for a synchronous speech run that costs $0.105 at worst."""
    base: dict[str, object] = {"tool": "run_model", "endpoint": SPEECH, "usd_reserved": 0.105}
    return reserved(tool_use_id, t, **{**base, **fields})


def queued(tool_use_id: str = "toolu_1", request_id: str = REQUEST_ID) -> list[Event]:
    """A video submit whose reply named the job: the reservation and the pending row."""
    links = queue_links(request_id)
    pending = event("pending", 101.0, tool_use_id=tool_use_id, request_id=request_id, **links)
    return [held(tool_use_id), pending]


def waited_job(
    status: str = "completed",
    request_id: str = REQUEST_ID,
    endpoint: str = VIDEO,
    **fields: object,
) -> dict[str, object]:
    """One job of a `wait_for_jobs` reply, in the shape of a recorded one (a completed job).

    The other statuses are built on that shape and not recorded: only the keys the hook reads are
    set, and a failed job's error key is UNTESTED against live fal.
    """
    base = f"https://queue.fal.run/fal-ai/toy/requests/{request_id}"
    job: dict[str, object] = {
        "index": 0,
        "endpoint_id": endpoint,
        "request_id": request_id,
        "status_url": f"{base}/status",
        "response_url": base,
        "queue_status": status.upper(),
        "cancel_url": f"{base}/cancel",
        "status": status,
        "terminal": False,
        "result": None,
        "media": [],
        "has_result": False,
    }
    if status == "completed":
        job.update(terminal=True, result=voice_result(), has_result=True)
    job.update(fields)
    return job


def waited_reply(*jobs: dict[str, object]) -> dict[str, object]:
    """What `wait_for_jobs` answers: the jobs, the group status and the hints around them."""
    done = all(job["terminal"] for job in jobs)
    return {
        "status": "resolved" if done else "pending",
        "all_terminal": done,
        "needs_attention": False,
        "waited_ms": 22_614,
        "jobs": list(jobs),
        "hint": "Keep caller indexes and original handles across groups.",
    }


def kinds(path: Path) -> list[str]:
    return [row.kind for row in rows_of(path)]


def rows_like(path: Path, kind: str) -> list[Event]:
    return [row for row in rows_of(path) if row.kind == kind]


def entry_at(path: Path, tool_use_id: str = "toolu_1") -> Entry:
    """The call as the rows of the file add up."""
    return entry_of(state_of(*rows_of(path)), tool_use_id)
