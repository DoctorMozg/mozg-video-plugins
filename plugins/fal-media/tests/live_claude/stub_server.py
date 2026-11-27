"""The live tests' stand-in for the fal MCP server: stdio, canned bodies, no network.

Its bodies copy the shapes of tests/fal_post_docs.py; the guard, not the stub, judges arguments.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

Json = dict[str, object]

SERVER_NAME = "fal-stub"
FALLBACK_PROTOCOL = "2025-06-18"
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
# A logged argument is cut here, so a base64 body cannot swell the log of a run.
LOG_STRING_LIMIT = 300

CLIP_URL = "https://v3.fal.media/files/zebra/clip.mp4"
VOICE_URL = "https://v3.fal.media/files/zebra/voice.mp3"
UPLOAD_URL = "https://v3.fal.media/files/zebra/upload.png"
VIDEO_ENDPOINT = "bytedance/seedance-2.5/text-to-video"
SPEECH_ENDPOINT = "fal-ai/elevenlabs/tts/turbo-v2.5"


@dataclass(frozen=True)
class ToolSpec:
    """One tool as the server lists it: a name, a line of help and the shape of its input."""

    name: str
    description: str
    properties: Mapping[str, Json]
    required: tuple[str, ...] = ()

    def listing(self) -> Json:
        schema: Json = {"type": "object", "properties": dict(self.properties)}
        if self.required:
            schema["required"] = list(self.required)
        return {"name": self.name, "description": self.description, "inputSchema": schema}


def _text(help_text: str) -> Json:
    return {"type": "string", "description": help_text}


_ENDPOINT = _text("fal endpoint id, e.g. fal-ai/flux/dev")
_RUN_FIELDS: dict[str, Json] = {
    "endpoint_id": _ENDPOINT,
    "input": {"type": "object", "description": "input of the model"},
    "expiration_seconds": {"type": "integer", "minimum": 1},
    "store_payload": {"type": "boolean"},
}
_REQUEST_FIELDS: dict[str, Json] = {"endpoint_id": _ENDPOINT, "request_id": _text("queued request")}

# Names and fields follow the fal MCP docs read on 2026-10-24; select_account and submit_jobs have
# no published schema, so theirs are guesses.
TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "search_models",
        "Search the model catalog.",
        {
            "query": _text("search text"),
            "category": _text("model category"),
            "limit": {"type": "integer", "default": 20, "maximum": 100},
            "cursor": _text("page cursor"),
        },
    ),
    ToolSpec(
        "get_model_schema",
        "Input and output schema of a model.",
        {"endpoint_id": _ENDPOINT},
        ("endpoint_id",),
    ),
    ToolSpec(
        "get_pricing",
        "Price details of one endpoint or up to 50, comma-separated.",
        {"endpoint_id": _ENDPOINT},
        ("endpoint_id",),
    ),
    ToolSpec(
        "search_docs", "Search the fal documentation.", {"query": _text("search text")}, ("query",)
    ),
    ToolSpec(
        "recommend_model",
        "Candidate models for a task.",
        {"task": _text("what to make")},
        ("task",),
    ),
    ToolSpec(
        "run_model", "Run a model and wait up to 45 s.", _RUN_FIELDS, ("endpoint_id", "input")
    ),
    ToolSpec(
        "submit_job", "Queue a model run and return at once.", _RUN_FIELDS, ("endpoint_id", "input")
    ),
    ToolSpec(
        "check_job",
        "Status of a queued request.",
        {**_REQUEST_FIELDS, "status_url": _text("status url")},
        ("endpoint_id", "request_id"),
    ),
    ToolSpec(
        "get_job_result",
        "Output of a finished request.",
        {**_REQUEST_FIELDS, "response_url": _text("response url")},
        ("endpoint_id", "request_id"),
    ),
    ToolSpec(
        "cancel_job",
        "Cancel a queued or running request.",
        {**_REQUEST_FIELDS, "cancel_url": _text("cancel url")},
        ("endpoint_id", "request_id"),
    ),
    ToolSpec(
        "upload_file",
        "Stage a file by url, base64 data or a prepared upload.",
        {
            "prepare_upload": {"type": "boolean"},
            "file_name": _text("name of the file"),
            "file_size": {"type": "integer", "minimum": 1},
            "url": _text("public url to copy"),
            "data": _text("base64 body, under 1 MB"),
        },
    ),
    ToolSpec("select_account", "Choose the account fal bills.", {"account": _text("account name")}),
    ToolSpec(
        "submit_jobs",
        "Queue up to 8 requests at once.",
        {"jobs": {"type": "array", "maxItems": 8, "items": {"type": "object"}}},
        ("jobs",),
    ),
)
TOOL_NAMES = tuple(tool.name for tool in TOOLS)


def queue_links(request_id: str, endpoint: str) -> dict[str, str]:
    """The three urls fal gives a queued request, in the form its docs show."""
    base = f"https://queue.fal.run/{endpoint}/requests/{request_id}"
    return {"status_url": f"{base}/status", "response_url": base, "cancel_url": f"{base}/cancel"}


def submit_body(request_id: str, endpoint: str, payload: object) -> Json:
    """What a submit answers at once: the request id, the urls and the recipe of the call."""
    recipe: Json = {"endpoint_id": endpoint, "input": payload}
    return {"request_id": request_id, **queue_links(request_id, endpoint), "recipe": recipe}


def done_body(endpoint: str, payload: object) -> Json:
    """What run_model answers when the job finished within the call."""
    recipe: Json = {"endpoint_id": endpoint, "input": payload}
    return {"status": "completed", "result": {"audio": {"url": VOICE_URL}}, "recipe": recipe}


DEFAULT_ECHO = "violet harbour at dusk with a single red kite"


def policy_error_body(
    message: str = "The content could not be processed", echo: str = DEFAULT_ECHO
) -> Json:
    """The 422 body of fal for a refused prompt, with the `input` echo its docs show."""
    detail: Json = {
        "loc": ["body", "prompt"],
        "msg": message,
        "type": "content_policy_violation",
        "url": "https://docs.fal.ai/errors#content_policy_violation",
        "input": echo,
    }
    return {"detail": [detail]}


def _policy_text(arguments: Mapping[str, object]) -> str:
    """A refused prompt; fal echoes the offending value, so the call's own prompt comes back."""
    given = arguments.get("input")
    prompt = given.get("prompt") if isinstance(given, dict) else None
    return json.dumps(policy_error_body(echo=prompt if isinstance(prompt, str) else DEFAULT_ECHO))


# What a failing tool answers with, by the kind the run asks for; it sees the arguments of the call.
FAILURES: dict[str, Callable[[Mapping[str, object]], str]] = {
    "policy": _policy_text,
    "server": lambda _: "500 Internal Server Error",
}


def clipped_arguments(value: object, limit: int = LOG_STRING_LIMIT) -> object:
    """The arguments as logged: every text longer than `limit` cut, with its length kept."""
    if isinstance(value, str) and len(value) > limit:
        return f"{value[:limit]}...[{len(value)} chars]"
    if isinstance(value, dict):
        return {key: clipped_arguments(item, limit) for key, item in value.items()}
    if isinstance(value, list):
        return [clipped_arguments(item, limit) for item in value]
    return value


def error_reply(request_id: object, code: int, message: str) -> Json:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


@dataclass
class StubServer:
    """Answers MCP messages one by one; `failures` maps a tool to the kind of failure it returns."""

    log_path: Path
    failures: Mapping[str, str] = field(default_factory=dict)
    clock: Callable[[], float] = time.time
    _submitted: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        unknown = sorted(set(self.failures) - set(TOOL_NAMES))
        if unknown:
            raise ValueError(f"cannot fail tools the stub does not offer: {', '.join(unknown)}")
        kinds = sorted(set(self.failures.values()) - set(FAILURES))
        if kinds:
            raise ValueError(
                f"unknown failure kinds {', '.join(kinds)}; known: {', '.join(FAILURES)}"
            )

    def serve(self, source: TextIO, sink: TextIO) -> int:
        """Reads messages until the client closes its end; a bad line gets an error, not a stop."""
        for line in source:
            if not line.strip():
                continue
            reply = self.handle_line(line)
            if reply is not None:
                sink.write(json.dumps(reply) + "\n")
                sink.flush()
        return 0

    def handle_line(self, line: str) -> Json | None:
        try:
            message = json.loads(line)
        except ValueError:
            self._log({"method": None, "outcome": "parse_error"})
            return error_reply(None, PARSE_ERROR, "the line is not valid JSON")
        if not isinstance(message, dict):
            self._log({"method": None, "outcome": "invalid_request"})
            return error_reply(None, INVALID_REQUEST, "a JSON-RPC message must be an object")
        return self._handle(message)

    def _handle(self, message: Json) -> Json | None:
        method = message.get("method")
        if not isinstance(method, str):
            # A client answering a request of ours; the stub sends none.
            self._log({"method": None, "outcome": "ignored"})
            return None
        request_id = message.get("id")
        params = message.get("params")
        arguments = params if isinstance(params, dict) else {}
        if "id" not in message:
            self._log({"method": method, "outcome": "notification"})
            return None
        handlers: dict[str, Callable[[Json], tuple[Json | None, Json]]] = {
            "initialize": self._initialize,
            "ping": lambda _: ({}, {"outcome": "ok"}),
            "tools/list": lambda _: (
                {"tools": [tool.listing() for tool in TOOLS]},
                {"outcome": "ok"},
            ),
            "tools/call": self._call,
        }
        handler = handlers.get(method)
        if handler is None:
            self._log({"method": method, "id": request_id, "outcome": "method_not_found"})
            return error_reply(request_id, METHOD_NOT_FOUND, f"method {method!r} is not offered")
        result, record = handler(arguments)
        self._log({"method": method, "id": request_id, **record})
        if result is None:
            return error_reply(request_id, INVALID_PARAMS, str(record.get("outcome")))
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _initialize(self, params: Json) -> tuple[Json | None, Json]:
        asked = params.get("protocolVersion")
        version = asked if isinstance(asked, str) else FALLBACK_PROTOCOL
        client = params.get("clientInfo")
        result: Json = {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": "1"},
        }
        return result, {"outcome": "ok", "protocol": version, "client": client}

    def _call(self, params: Json) -> tuple[Json | None, Json]:
        name = params.get("name")
        given = params.get("arguments")
        arguments: Json = given if isinstance(given, dict) else {}
        record: Json = {"tool": name, "arguments": clipped_arguments(arguments)}
        if not isinstance(name, str) or name not in TOOL_NAMES:
            return None, {**record, "outcome": f"unknown tool {name!r}"}
        if name in self.failures:
            failure = FAILURES[self.failures[name]](arguments)
            return self._failed(failure), {**record, "outcome": "error"}
        return self._answered(self._body(name, arguments)), {**record, "outcome": "ok"}

    @staticmethod
    def _answered(body: object) -> Json:
        return {"content": [{"type": "text", "text": json.dumps(body)}]}

    @staticmethod
    def _failed(text: str) -> Json:
        return {"content": [{"type": "text", "text": text}], "isError": True}

    def _body(self, name: str, arguments: Json) -> object:
        endpoint = arguments.get("endpoint_id")
        endpoint_id = endpoint if isinstance(endpoint, str) else VIDEO_ENDPOINT
        if name == "submit_job":
            self._submitted += 1
            request_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SERVER_NAME}/{self._submitted}"))
            return submit_body(request_id, endpoint_id, arguments.get("input"))
        bodies: dict[str, Callable[[], object]] = {
            "search_models": lambda: {
                "models": [
                    {
                        "endpoint_id": VIDEO_ENDPOINT,
                        "name": "Seedance 2.5 Text to Video",
                        "category": "text-to-video",
                        "description": "Text to video with sound.",
                    },
                    {
                        "endpoint_id": SPEECH_ENDPOINT,
                        "name": "ElevenLabs Turbo v2.5",
                        "category": "text-to-speech",
                        "description": "Fast speech.",
                    },
                ],
                "total_shown": 2,
                "has_more": False,
            },
            "get_model_schema": lambda: {
                "endpoint_id": endpoint_id,
                "input_schema": {"type": "object"},
            },
            "get_pricing": lambda: {"prices": [{"endpoint_id": endpoint_id, "unit_price": 0.1}]},
            "search_docs": lambda: {
                "results": [{"title": "Queue", "url": "https://docs.fal.ai/queue"}]
            },
            "recommend_model": lambda: {"candidates": [{"endpoint_id": VIDEO_ENDPOINT}]},
            "run_model": lambda: done_body(endpoint_id, arguments.get("input")),
            "check_job": lambda: {"status": "COMPLETED"},
            "get_job_result": lambda: {"video": {"url": CLIP_URL}, "seed": 42},
            "cancel_job": lambda: {"status": "CANCELLATION_REQUESTED"},
            "upload_file": lambda: {"cdn_url": UPLOAD_URL},
            "select_account": lambda: {"selected": arguments.get("account")},
            "submit_jobs": lambda: {"error": "the stub runs no batches"},
        }
        return bodies[name]()

    def _log(self, record: Json) -> None:
        line = json.dumps({"t": round(self.clock(), 3), **record})
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _failure(text: str) -> tuple[str, str]:
    tool, separator, kind = text.partition("=")
    if not separator or kind not in FAILURES:
        raise argparse.ArgumentTypeError(
            f"expected TOOL=KIND with KIND one of {', '.join(FAILURES)}"
        )
    return tool, kind


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--log", type=Path, required=True, help="file that gets one line per message"
    )
    parser.add_argument("--fail", type=_failure, action="append", default=[], metavar="TOOL=KIND")
    options = parser.parse_args(argv)
    options.log.parent.mkdir(parents=True, exist_ok=True)
    return StubServer(options.log, dict(options.fail)).serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
