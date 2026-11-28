"""Calls, replies and a tool table for the batch submit tool of the fal server."""

from __future__ import annotations

import json
from dataclasses import replace

from fal_hook_docs import SPEECH, VIDEO, tool_call
from falkit.config import TOOLS_PATH
from falkit.hook_io import ToolCall
from falkit.tools import ToolTable


def batch_table() -> ToolTable:
    """The shipped tools, with submit_jobs in the class the guard prices."""
    document = json.loads(TOOLS_PATH.read_text(encoding="utf-8"))
    document["tools"]["submit_jobs"] = {
        "class": "billable",
        "source": "server",
        "verified_on": "2026-11-28",
        "note": "Starts 1 to 8 jobs; each is held as its own call.",
    }
    return ToolTable.parse(document)


def video_item(index: int, **fields: object) -> dict[str, object]:
    """A 4 s clip at 720p ($2.10 worst case) whose prompt differs by index."""
    payload: dict[str, object] = {
        "prompt": f"a quiet street {index}",
        "duration": 4,
        "resolution": "720p",
    }
    payload.update(fields)
    return {"index": index, "endpoint_id": VIDEO, "input": payload}


def speech_item(index: int) -> dict[str, object]:
    """1000 characters of speech: $0.105 worst case."""
    return {"index": index, "endpoint_id": SPEECH, "input": {"text": f"{index}" * 1000}}


def batch_call(requests: object, tool_use_id: str = "toolu_b", mode: str = "default") -> ToolCall:
    """A submit_jobs call; `requests` is whatever the model sent, well formed or not."""
    call = tool_call("submit_jobs", {"requests": requests}, tool_use_id)
    return replace(call, permission_mode=mode)


def accepted_item(index: int, request_id: str, endpoint: str = VIDEO) -> dict[str, object]:
    """A result item with the job handles of an accepted request, from fal's tool description."""
    base = f"https://queue.fal.run/{endpoint}/requests/{request_id}"
    return {
        "index": index,
        "endpoint_id": endpoint,
        "request_id": request_id,
        "status_url": f"{base}/status",
        "response_url": base,
    }


def rejected_item(index: int, error: str = "the input is not valid") -> dict[str, object]:
    """A definite rejection; the field names are UNTESTED guesses from the tool description."""
    return {"index": index, "endpoint_id": VIDEO, "status": "rejected", "error": error}


def uncertain_item(index: int) -> dict[str, object]:
    """An item whose fate the server could not tell; UNTESTED shape."""
    return {"index": index, "endpoint_id": VIDEO, "status": "uncertain"}


def batch_reply(*items: dict[str, object]) -> dict[str, object]:
    """What submit_jobs answers: one result for each request, in no promised order."""
    return {"results": list(items)}
