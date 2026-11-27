"""The scripted Messages API plays its steps in order and says only what a log may hold."""

from __future__ import annotations

import http.client
import json
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import cast

import pytest
from live_claude import scripted_model
from live_claude.scripted_model import (
    CHUNK_CHARS,
    FINAL_TEXT,
    Json,
    ScriptedApi,
    Step,
    first_user_lengths,
    handler_for,
    load_script,
    resolve_tool,
    step_of,
    stream_events,
    system_chars,
    tool_names,
    tool_result_count,
)

SCRIPT_PATH = Path(scripted_model.__file__)
SUBMIT = "mcp__plugin_fal-media_fal__submit_job"
SEARCH = "mcp__plugin_fal-media_fal__search_models"
OFFERED = [SEARCH, SUBMIT]
PROMPT = "violet harbour at dusk with a single red kite"
CALLS = [
    Step(tool="search_models", arguments={"query": "video"}),
    Step(tool="submit_job", arguments={"endpoint_id": "x", "input": {"prompt": PROMPT}}),
]


def tool_result(number: int) -> Json:
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{number}"}]}


def request(
    played: int = 0, tools: list[str] | None = None, stream: bool = False, system: object = "sys"
) -> Json:
    """What Claude Code sends after `played` tool results; `tools` None means the usual two."""
    names = OFFERED if tools is None else tools
    messages: list[Json] = [{"role": "user", "content": [{"type": "text", "text": PROMPT}]}]
    for number in range(played):
        messages += [{"role": "assistant", "content": []}, tool_result(number)]
    return {
        "model": "claude-haiku-test",
        "messages": messages,
        "tools": [{"name": name, "input_schema": {}} for name in names],
        "system": system,
        "stream": stream,
    }


def api_in(tmp_path: Path, steps: list[Step]) -> ScriptedApi:
    return ScriptedApi(steps, tmp_path / "api.jsonl")


def content_of(message: Json) -> list[Json]:
    return cast(list[Json], message["content"])


def log_rows(tmp_path: Path) -> list[Json]:
    text = (tmp_path / "api.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def parse_events(raw: bytes) -> list[tuple[str, Json]]:
    events = []
    for block in raw.decode().strip().split("\n\n"):
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def partial_pieces(events: Iterable[tuple[str, Json]]) -> list[str]:
    """The pieces of tool input a stream carries, in order."""
    return [
        str(cast(Json, data["delta"])["partial_json"])
        for name, data in events
        if name == "content_block_delta"
    ]


def post(port: int, path: str, body: str) -> tuple[int, str, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", path, body, {"Content-Type": "application/json"})
        answer = connection.getresponse()
        return answer.status, answer.getheader("Content-Type") or "", answer.read()
    finally:
        connection.close()


@dataclass
class RunningApi:
    """The fake API as a process of its own: where it listens, and how to stop it."""

    process: subprocess.Popen[str]
    port: int

    def stop(self) -> tuple[int, str]:
        self.process.send_signal(signal.SIGTERM)
        _, stderr = self.process.communicate(timeout=15)
        return self.process.returncode, stderr


@pytest.fixture
def served(tmp_path: Path) -> Iterator[Callable[[list[Step]], int]]:
    """Starts the fake API on a free port in this process and returns how to start another."""
    servers: list[ThreadingHTTPServer] = []

    def start(steps: list[Step]) -> int:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(api_in(tmp_path, steps)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_port

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def running(tmp_path: Path) -> Iterator[RunningApi]:
    script = tmp_path / "script.json"
    script.write_text(json.dumps([{"tool": "search_models", "input": {}}]))
    port_file = tmp_path / "port"
    command = [sys.executable, "-I", str(SCRIPT_PATH), "--script", str(script)]
    command += ["--log", str(tmp_path / "api.jsonl"), "--port-file", str(port_file)]
    process = subprocess.Popen(command, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 15
    while not port_file.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    api = RunningApi(process, int(port_file.read_text()))
    yield api
    if process.poll() is None:
        api.stop()


class TestScriptFile:
    def test_a_script_holds_tool_steps_and_text_steps(self, tmp_path: Path) -> None:
        path = tmp_path / "script.json"
        path.write_text(json.dumps([{"tool": "a", "input": {"x": 1}}, {"text": "bye"}]))

        assert load_script(path) == [Step(tool="a", arguments={"x": 1}), Step(text="bye")]

    @pytest.mark.parametrize(
        "document",
        [
            '{"tool": "a"}',
            "[1]",
            '[{"nothing": 1}]',
            '[{"tool": 5}]',
            '[{"tool": "a", "input": []}]',
        ],
    )
    def test_a_script_that_is_not_a_list_of_steps_is_refused(
        self, tmp_path: Path, document: str
    ) -> None:
        path = tmp_path / "script.json"
        path.write_text(document)

        with pytest.raises(ValueError, match=r"step|list"):
            load_script(path)

    def test_a_tool_step_without_an_input_calls_with_nothing(self) -> None:
        assert step_of({"tool": "check_job"}, 0).arguments == {}


class TestReadingARequest:
    def test_the_offered_tools_are_the_names_in_the_request(self) -> None:
        assert tool_names(request()) == OFFERED

    @pytest.mark.parametrize("body", [{}, {"tools": "x"}, {"tools": [1, {"name": 5}, {}]}])
    def test_a_request_without_usable_tools_offers_none(self, body: Json) -> None:
        assert tool_names(body) == []

    @pytest.mark.parametrize(
        ("wanted", "found"),
        [
            ("submit_job", SUBMIT),
            (SUBMIT, SUBMIT),
            ("jobs", None),
            ("make_coffee", None),
        ],
    )
    def test_a_short_name_is_matched_on_the_end_of_an_offered_one(
        self, wanted: str, found: str | None
    ) -> None:
        assert resolve_tool(wanted, OFFERED) == found

    def test_a_short_name_offered_twice_is_not_guessed(self) -> None:
        assert resolve_tool("submit_job", ["mcp__a__submit_job", "mcp__b__submit_job"]) is None

    @pytest.mark.parametrize("played", [0, 1, 3])
    def test_the_tool_results_are_counted_over_the_whole_conversation(self, played: int) -> None:
        assert tool_result_count(request(played)) == played

    def test_a_text_prompt_in_a_plain_string_has_its_length(self) -> None:
        assert first_user_lengths({"messages": [{"role": "user", "content": PROMPT}]}) == [
            len(PROMPT)
        ]

    def test_a_prompt_in_blocks_has_one_length_per_block(self) -> None:
        body = {"messages": [{"role": "user", "content": [{"text": "ab"}, {"text": "cde"}]}]}

        assert first_user_lengths(body) == [2, 3]

    @pytest.mark.parametrize(
        ("system", "size"),
        [("abc", 3), ([{"text": "ab"}, {"text": "cd"}, "x"], 4), (None, 0)],
    )
    def test_the_system_prompt_is_measured_in_either_form(self, system: object, size: int) -> None:
        assert system_chars({"system": system}) == size


class TestStreamEvents:
    def test_a_text_message_streams_start_text_stop_and_end(self, tmp_path: Path) -> None:
        _, message = api_in(tmp_path, []).respond("/v1/messages", request())

        names = [name for name, _ in stream_events(message)]

        assert names == [
            "message_start",
            "content_block_start",
            "content_block_delta",
            "content_block_stop",
            "message_delta",
            "message_stop",
        ]

    def test_a_tool_call_streams_its_input_as_json_pieces_that_join_back(
        self, tmp_path: Path
    ) -> None:
        big = {"data": "A" * (CHUNK_CHARS * 3 + 5)}
        _, message = api_in(tmp_path, [Step(tool="submit_job", arguments=big)]).respond(
            "/v1/messages", request()
        )

        pieces = partial_pieces(stream_events(message))

        assert len(pieces) == 4
        assert json.loads("".join(pieces)) == big
        assert max(len(piece) for piece in pieces) <= CHUNK_CHARS

    def test_the_stop_reason_of_a_tool_call_is_tool_use(self, tmp_path: Path) -> None:
        _, message = api_in(tmp_path, CALLS).respond("/v1/messages", request())

        end = dict(stream_events(message))["message_delta"]

        assert cast(Json, end["delta"])["stop_reason"] == "tool_use"


class TestPlayingTheScript:
    def test_step_n_is_played_after_n_tool_results(self, tmp_path: Path) -> None:
        api = api_in(tmp_path, CALLS)

        first = content_of(api.respond("/v1/messages", request(0))[1])[0]
        second = content_of(api.respond("/v1/messages", request(1))[1])[0]

        assert (first["name"], second["name"]) == (SEARCH, SUBMIT)
        assert second["input"] == CALLS[1].arguments

    def test_after_the_last_step_the_model_says_done_and_stops(self, tmp_path: Path) -> None:
        _, message = api_in(tmp_path, CALLS).respond("/v1/messages", request(2))

        assert content_of(message) == [{"type": "text", "text": FINAL_TEXT}]
        assert message["stop_reason"] == "end_turn"

    def test_a_tool_the_request_does_not_offer_is_not_called_and_is_logged(
        self, tmp_path: Path
    ) -> None:
        api = api_in(tmp_path, CALLS)

        _, message = api.respond("/v1/messages", request(1, tools=[SEARCH]))

        assert content_of(message)[0]["type"] == "text"
        assert log_rows(tmp_path)[-1]["outcome"] == "tool 'submit_job' is not offered"

    def test_a_request_without_tools_is_a_side_request_and_uses_no_step(
        self, tmp_path: Path
    ) -> None:
        api = api_in(tmp_path, CALLS)

        api.respond("/v1/messages", request(0, tools=[]))
        _, message = api.respond("/v1/messages", request(0))

        assert content_of(message)[0]["name"] == SEARCH
        assert log_rows(tmp_path)[0]["outcome"] == "side_request"

    def test_every_call_gets_its_own_tool_use_id(self, tmp_path: Path) -> None:
        api = api_in(tmp_path, CALLS)

        first = content_of(api.respond("/v1/messages", request(0))[1])[0]["id"]
        second = content_of(api.respond("/v1/messages", request(1))[1])[0]["id"]

        assert first != second

    def test_two_servers_never_hand_out_the_same_tool_use_id(self, tmp_path: Path) -> None:
        one = content_of(api_in(tmp_path, CALLS).respond("/v1/messages", request(0))[1])[0]
        other = content_of(api_in(tmp_path, CALLS).respond("/v1/messages", request(0))[1])[0]

        assert one["id"] != other["id"]

    def test_the_model_name_of_the_request_is_echoed(self, tmp_path: Path) -> None:
        _, message = api_in(tmp_path, CALLS).respond("/v1/messages", request())

        assert message["model"] == "claude-haiku-test"

    def test_a_token_count_is_answered_and_an_unknown_path_is_not_found(
        self, tmp_path: Path
    ) -> None:
        api = api_in(tmp_path, CALLS)

        assert api.respond("/v1/messages/count_tokens", {})[0] == 200
        assert api.respond("/v1/models", {})[0] == 404


class TestWhatTheLogHolds:
    def test_the_log_names_tools_and_sizes_and_never_the_prompt(self, tmp_path: Path) -> None:
        api = api_in(tmp_path, CALLS)
        api.respond("/v1/messages", request(0))
        api.respond("/v1/messages", request(1))

        text = (tmp_path / "api.jsonl").read_text(encoding="utf-8")

        assert PROMPT not in text
        assert log_rows(tmp_path)[0]["tools"] == OFFERED
        assert log_rows(tmp_path)[0]["first_user"] == [len(PROMPT)]

    def test_the_log_shows_which_step_ran_and_which_tool_was_called(self, tmp_path: Path) -> None:
        api = api_in(tmp_path, CALLS)
        api.respond("/v1/messages", request(1))

        row = log_rows(tmp_path)[0]

        assert (row["outcome"], row["tool"], row["tool_results"]) == ("call", SUBMIT, 1)


class TestOverHttp:
    def test_a_streaming_request_gets_server_sent_events(
        self, served: Callable[[list[Step]], int]
    ) -> None:
        status, kind, raw = post(
            served(CALLS), "/v1/messages?beta=true", json.dumps(request(stream=True))
        )

        events = parse_events(raw)

        assert (status, kind.split(";")[0]) == (200, "text/event-stream")
        assert events[0][0] == "message_start"
        assert events[-1][0] == "message_stop"

    def test_a_plain_request_gets_one_json_message(
        self, served: Callable[[list[Step]], int]
    ) -> None:
        status, kind, raw = post(served(CALLS), "/v1/messages", json.dumps(request()))

        assert (status, kind) == (200, "application/json")
        assert json.loads(raw)["content"][0]["name"] == SEARCH

    def test_a_body_that_is_not_json_is_a_bad_request(
        self, served: Callable[[list[Step]], int]
    ) -> None:
        assert post(served(CALLS), "/v1/messages", "{nope")[0] == 400

    def test_an_unknown_path_is_not_found(self, served: Callable[[list[Step]], int]) -> None:
        assert post(served(CALLS), "/v1/other", "{}")[0] == 404

    def test_a_big_argument_survives_the_stream(self, served: Callable[[list[Step]], int]) -> None:
        big = {"data": "B" * 120_000}
        port = served([Step(tool="submit_job", arguments=big)])

        _, _, raw = post(port, "/v1/messages", json.dumps(request(stream=True)))

        assert json.loads("".join(partial_pieces(parse_events(raw)))) == big


class TestAsAProcess:
    def test_the_process_serves_the_script_over_its_port(self, running: RunningApi) -> None:
        status, _, raw = post(running.port, "/v1/messages", json.dumps(request()))

        assert status == 200
        assert json.loads(raw)["content"][0]["name"] == SEARCH

    def test_the_process_ends_cleanly_on_sigterm(self, running: RunningApi) -> None:
        assert running.stop() == (0, "")
