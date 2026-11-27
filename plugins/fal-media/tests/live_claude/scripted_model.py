"""A local stand-in for the Messages API that plays a fixed script of tool calls to Claude Code.

It costs nothing and replaces a model in a run that no model can make, such as a 100 KB argument.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import FrameType
from urllib.parse import urlsplit

Json = dict[str, object]

MESSAGES_PATH = "/v1/messages"
COUNT_PATH = "/v1/messages/count_tokens"
# An argument of 100 KB is sent in pieces, as the real API streams it.
CHUNK_CHARS = 4096
# Claude Code prices the run from these, so a run on the script costs a fraction of a cent.
INPUT_TOKENS = 900
OUTPUT_TOKENS = 40
FINAL_TEXT = "DONE"


@dataclass(frozen=True)
class Step:
    """One turn of the script: call a tool with an input, or say a text and stop."""

    tool: str | None = None
    arguments: Mapping[str, object] = field(default_factory=dict)
    text: str = FINAL_TEXT


def load_script(path: Path) -> list[Step]:
    """A JSON list of {"tool", "input"} and {"text"} objects, in the order they are played."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, list):
        raise ValueError(f"{path} must hold a list of steps")
    return [step_of(entry, index) for index, entry in enumerate(document)]


def step_of(entry: object, index: int) -> Step:
    if not isinstance(entry, dict):
        raise ValueError(f"step {index} must be an object")
    tool = entry.get("tool")
    if tool is None:
        text = entry.get("text")
        if not isinstance(text, str):
            raise ValueError(f"step {index} needs a tool or a text")
        return Step(text=text)
    arguments = entry.get("input", {})
    if not isinstance(tool, str) or not isinstance(arguments, dict):
        raise ValueError(f"step {index} needs a tool name and an input object")
    return Step(tool=tool, arguments=arguments)


def tool_names(body: Mapping[str, object]) -> list[str]:
    """The names of the tools the request offers the model: what it can see and may call."""
    tools = body.get("tools")
    named = (
        [tool.get("name") for tool in tools if isinstance(tool, dict)]
        if isinstance(tools, list)
        else []
    )
    return [name for name in named if isinstance(name, str)]


def resolve_tool(wanted: str, offered: Sequence[str]) -> str | None:
    """The offered name for a short tool name, so a script need not know the server's name."""
    if wanted in offered:
        return wanted
    matches = [name for name in offered if name.endswith(f"__{wanted}")]
    return matches[0] if len(matches) == 1 else None


def _blocks(message: object) -> list[Json]:
    content = message.get("content") if isinstance(message, dict) else None
    return (
        [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
    )


def tool_result_count(body: Mapping[str, object]) -> int:
    """How many tool results the conversation holds, which is how many script steps were played."""
    messages = body.get("messages")
    if not isinstance(messages, list):
        return 0
    return sum(
        block.get("type") == "tool_result" for message in messages for block in _blocks(message)
    )


def first_user_lengths(body: Mapping[str, object]) -> list[int]:
    """The sizes of the text blocks of the first user message: more than the prompt is a leak."""
    messages = body.get("messages")
    first = messages[0] if isinstance(messages, list) and messages else None
    if isinstance(first, dict) and isinstance(first.get("content"), str):
        return [len(str(first["content"]))]
    return [len(str(block.get("text", ""))) for block in _blocks(first)]


def system_chars(body: Mapping[str, object]) -> int:
    system = body.get("system")
    if isinstance(system, str):
        return len(system)
    if isinstance(system, list):
        return sum(len(str(block.get("text", ""))) for block in system if isinstance(block, dict))
    return 0


def message_of(model: str, content: list[Json], stop_reason: str) -> Json:
    return {
        "id": f"msg_{uuid.uuid4().hex[:24]}",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": INPUT_TOKENS, "output_tokens": OUTPUT_TOKENS},
    }


def error_of(kind: str, text: str) -> Json:
    return {"type": "error", "error": {"type": kind, "message": text}}


def stream_events(message: Json) -> Iterator[tuple[str, Json]]:
    """The server-sent events of a message, in the order the real API sends them."""
    content = message["content"]
    assert isinstance(content, list)
    usage = message["usage"]
    assert isinstance(usage, dict)
    yield (
        "message_start",
        {
            "type": "message_start",
            "message": {
                **message,
                "content": [],
                "stop_reason": None,
                "usage": {**usage, "output_tokens": 1},
            },
        },
    )
    for index, block in enumerate(content):
        if block["type"] == "text":
            start: Json = {"type": "text", "text": ""}
            deltas: list[Json] = [{"type": "text_delta", "text": block["text"]}]
        else:
            start = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
            encoded = json.dumps(block["input"])
            pieces = [encoded[at : at + CHUNK_CHARS] for at in range(0, len(encoded), CHUNK_CHARS)]
            deltas = [{"type": "input_json_delta", "partial_json": piece} for piece in pieces]
        yield (
            "content_block_start",
            {"type": "content_block_start", "index": index, "content_block": start},
        )
        for delta in deltas:
            yield (
                "content_block_delta",
                {"type": "content_block_delta", "index": index, "delta": delta},
            )
        yield "content_block_stop", {"type": "content_block_stop", "index": index}
    yield (
        "message_delta",
        {
            "type": "message_delta",
            "delta": {"stop_reason": message["stop_reason"], "stop_sequence": None},
            "usage": {"output_tokens": usage["output_tokens"]},
        },
    )
    yield "message_stop", {"type": "message_stop"}


def encode_event(name: str, data: Json) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n".encode()


class ScriptedApi:
    """Answers the calls of Claude Code: step N of the script after N tool results came back."""

    def __init__(self, script: Sequence[Step], log_path: Path) -> None:
        self._script = list(script)
        self._log_path = log_path
        self._lock = threading.Lock()
        self._token = uuid.uuid4().hex[:8]

    def respond(self, path: str, body: Mapping[str, object]) -> tuple[int, Json]:
        if path == COUNT_PATH:
            self._log({"path": path, "outcome": "counted"})
            return 200, {"input_tokens": INPUT_TOKENS}
        if path != MESSAGES_PATH:
            self._log({"path": path, "outcome": "not_found"})
            return 404, error_of("not_found_error", f"the stand-in has no {path}")
        return 200, self._message(body)

    def _message(self, body: Mapping[str, object]) -> Json:
        offered = tool_names(body)
        model = str(body.get("model", "claude-haiku"))
        played = tool_result_count(body)
        record: Json = {
            "path": MESSAGES_PATH,
            "model": model,
            "stream": body.get("stream") is True,
            "tools": offered,
            "tool_results": played,
            "system_chars": system_chars(body),
            "first_user": first_user_lengths(body),
        }
        if not offered:
            # A side request such as a title: no tools, no step of the script.
            self._log({**record, "outcome": "side_request"})
            return message_of(model, [{"type": "text", "text": "ok"}], "end_turn")
        step = self._script[played] if played < len(self._script) else Step()
        name = None if step.tool is None else resolve_tool(step.tool, offered)
        if step.tool is None or name is None:
            outcome = "final" if step.tool is None else f"tool {step.tool!r} is not offered"
            self._log({**record, "outcome": outcome})
            return message_of(model, [{"type": "text", "text": step.text}], "end_turn")
        self._log({**record, "outcome": "call", "tool": name})
        block: Json = {
            "type": "tool_use",
            "id": f"toolu_{self._token}{played:02d}",
            "name": name,
            "input": dict(step.arguments),
        }
        return message_of(model, [block], "tool_use")

    def _log(self, record: Json) -> None:
        line = json.dumps({"t": round(time.time(), 3), **record})
        with self._lock, self._log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def handler_for(api: ScriptedApi) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            try:
                parsed = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._send_json(400, error_of("invalid_request_error", "the body is not JSON"))
                return
            body = parsed if isinstance(parsed, dict) else {}
            status, payload = api.respond(urlsplit(self.path).path, body)
            if status == 200 and payload.get("type") == "message" and body.get("stream") is True:
                self._send_stream(payload)
            else:
                self._send_json(status, payload)

        def do_GET(self) -> None:
            status, payload = api.respond(urlsplit(self.path).path, {})
            self._send_json(status, payload)

        def _send_json(self, status: int, payload: Json) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_stream(self, message: Json) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            for name, data in stream_events(message):
                self.wfile.write(encode_event(name, data))
                self.wfile.flush()

        def log_message(self, format: str, *args: object) -> None:
            """The server stays quiet: the JSONL log is the record."""

    return Handler


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--port-file", type=Path, required=True)
    options = parser.parse_args(argv)
    api = ScriptedApi(load_script(options.script), options.log)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(api))

    def stop(_signal: int, _frame: FrameType | None) -> None:
        threading.Thread(target=server.shutdown).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    # The runner reads the port from a finished file, never from a half-written one.
    pending = options.port_file.with_suffix(".tmp")
    pending.write_text(str(server.server_port), encoding="utf-8")
    os.replace(pending, options.port_file)
    server.serve_forever()
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
