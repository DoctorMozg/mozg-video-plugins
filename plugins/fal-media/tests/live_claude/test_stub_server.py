"""The stub fal server answers MCP like the real one: handshake, tools, bodies, failures, log."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from fal_post_docs import CLIP_URL, REQUEST_ID, done_reply, policy_error, queue_links, submit_reply
from falkit.hook_errors import describe
from falkit.hook_results import read_reply
from falkit.tools import ToolTable
from live_claude import stub_server
from live_claude.stub_server import (
    TOOL_NAMES,
    TOOLS,
    VIDEO_ENDPOINT,
    Json,
    StubServer,
    policy_error_body,
    submit_body,
)

MakeStub = Callable[..., StubServer]
STUB_PATH = Path(stub_server.__file__)
VIDEO_CALL: Json = {"endpoint_id": VIDEO_ENDPOINT, "input": {"prompt": "a red kite"}}
NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "asyncio", "select", "socketserver", "ftplib"}
INITIALIZE: Json = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}},
}
INITIALIZED: Json = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST: Json = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
SUBMIT: Json = {
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {"name": "submit_job", "arguments": VIDEO_CALL},
}
HANDSHAKE = [INITIALIZE, INITIALIZED, LIST, SUBMIT]


def rpc(stub: StubServer, method: str, params: Json | None = None) -> Json:
    message: Json = {"jsonrpc": "2.0", "id": 7, "method": method}
    if params is not None:
        message["params"] = params
    reply = stub.handle_line(json.dumps(message))
    assert reply is not None, f"{method} got no reply"
    return reply


def call(stub: StubServer, tool: str, arguments: Json | None = None) -> Json:
    return rpc(stub, "tools/call", {"name": tool, "arguments": arguments or {}})


def feed(stub: StubServer, *lines: Json | str) -> None:
    for line in lines:
        stub.handle_line(line if isinstance(line, str) else json.dumps(line))


def result_of(reply: Json) -> Json:
    return cast(Json, reply["result"])


def error_code(reply: Json | None) -> object:
    assert reply is not None
    return cast(Json, reply["error"])["code"]


def text_of(reply: Json) -> str:
    content = cast(list[Json], result_of(reply)["content"])
    return cast(str, content[0]["text"])


def blocks_of(reply: Json) -> list[dict[str, str]]:
    """The text of a reply as the Post hook receives it from Claude Code: a list of blocks."""
    return [{"type": "text", "text": text_of(reply)}]


def log_rows(path: Path) -> list[Json]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def required_but_unlisted() -> list[str]:
    """The fields some listed tool requires without describing them."""
    return [
        f"{tool.name}.{name}"
        for tool in TOOLS
        for name in tool.required
        if name not in tool.properties
    ]


def imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "").split(".")[0])
    return roots


def run_stub(tmp_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    log = tmp_path / "deep" / "stub.jsonl"
    return subprocess.run(
        [sys.executable, "-I", str(STUB_PATH), "--log", str(log), *extra],
        input="".join(json.dumps(message) + "\n" for message in HANDSHAKE),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


class TestHandshake:
    @pytest.mark.parametrize("version", ["2024-11-05", "2025-06-18", "2025-11-25"])
    def test_initialize_answers_with_the_version_the_client_asked_for(
        self, stub: StubServer, version: str
    ) -> None:
        reply = rpc(stub, "initialize", {"protocolVersion": version})

        assert result_of(reply)["protocolVersion"] == version

    def test_initialize_without_a_version_falls_back_to_a_known_one(self, stub: StubServer) -> None:
        reply = rpc(stub, "initialize", {})

        assert result_of(reply)["protocolVersion"] == stub_server.FALLBACK_PROTOCOL

    def test_the_stub_declares_tools_and_nothing_else(self, stub: StubServer) -> None:
        capabilities = result_of(rpc(stub, "initialize", {}))["capabilities"]

        assert capabilities == {"tools": {"listChanged": False}}

    def test_a_notification_gets_no_reply(self, stub: StubServer) -> None:
        assert stub.handle_line(json.dumps(INITIALIZED)) is None

    def test_a_ping_is_answered_with_an_empty_result(self, stub: StubServer) -> None:
        assert result_of(rpc(stub, "ping")) == {}


class TestToolListing:
    @pytest.fixture
    def listed(self, stub: StubServer) -> list[Json]:
        return cast(list[Json], result_of(rpc(stub, "tools/list"))["tools"])

    def test_the_stub_offers_each_tool_once(self, listed: list[Json]) -> None:
        assert [tool["name"] for tool in listed] == list(TOOL_NAMES)

    @pytest.mark.parametrize("name", TOOL_NAMES)
    def test_every_offered_tool_is_one_the_plugin_has_audited(self, name: str) -> None:
        assert ToolTable.load().lookup(name) is not None

    def test_every_schema_is_an_object(self, listed: list[Json]) -> None:
        assert {cast(Json, tool["inputSchema"])["type"] for tool in listed} == {"object"}

    def test_every_required_field_is_described(self) -> None:
        assert required_but_unlisted() == []

    @pytest.mark.parametrize("name", ["run_model", "submit_job"])
    def test_a_billable_tool_requires_an_endpoint_and_an_input(
        self, listed: list[Json], name: str
    ) -> None:
        schema = cast(Json, next(tool for tool in listed if tool["name"] == name)["inputSchema"])

        assert schema["required"] == ["endpoint_id", "input"]

    @pytest.mark.parametrize(
        "name", ["search_models", "submit_job", "check_job", "upload_file", "select_account"]
    )
    def test_the_tools_of_the_scenarios_are_offered(self, name: str) -> None:
        assert name in TOOL_NAMES


class TestBodies:
    def test_a_submit_answers_with_the_fields_the_unit_tests_use(self, stub: StubServer) -> None:
        body = json.loads(text_of(call(stub, "submit_job", VIDEO_CALL)))

        assert set(body) == set(submit_reply())

    def test_the_post_hook_finds_the_request_and_its_urls_in_a_submit(
        self, stub: StubServer
    ) -> None:
        reply = read_reply(blocks_of(call(stub, "submit_job", VIDEO_CALL)))

        assert reply.request_id is not None
        links = queue_links(reply.request_id, VIDEO_ENDPOINT)
        assert (reply.status_url, reply.response_url, reply.cancel_url) == (
            links["status_url"],
            links["response_url"],
            links["cancel_url"],
        )

    def test_the_request_id_has_the_shape_of_the_unit_test_one(self, stub: StubServer) -> None:
        reply = read_reply(blocks_of(call(stub, "submit_job", VIDEO_CALL)))

        assert reply.request_id is not None
        assert len(reply.request_id) == len(REQUEST_ID)

    def test_two_submits_get_different_request_ids(self, stub: StubServer) -> None:
        first = read_reply(blocks_of(call(stub, "submit_job", VIDEO_CALL)))
        second = read_reply(blocks_of(call(stub, "submit_job", VIDEO_CALL)))

        assert first.request_id != second.request_id

    def test_the_recipe_echoes_the_input_of_the_call(self, stub: StubServer) -> None:
        body = json.loads(text_of(call(stub, "submit_job", VIDEO_CALL)))

        assert body["recipe"] == {"endpoint_id": VIDEO_ENDPOINT, "input": VIDEO_CALL["input"]}

    def test_run_model_answers_like_a_finished_synchronous_run(self, stub: StubServer) -> None:
        body = json.loads(text_of(call(stub, "run_model", VIDEO_CALL)))

        assert (set(body), body["status"]) == (set(done_reply()), "completed")

    def test_check_job_reports_completed(self, stub: StubServer) -> None:
        assert read_reply(blocks_of(call(stub, "check_job"))).completed

    def test_get_job_result_carries_the_video_link(self, stub: StubServer) -> None:
        reply = read_reply(blocks_of(call(stub, "get_job_result")))

        assert [link.url for link in reply.links] == [CLIP_URL]

    @pytest.mark.parametrize("name", TOOL_NAMES)
    def test_every_tool_answers_a_json_object_and_no_error(
        self, stub: StubServer, name: str
    ) -> None:
        reply = call(stub, name, VIDEO_CALL)

        assert "isError" not in result_of(reply)
        assert isinstance(json.loads(text_of(reply)), dict)

    def test_the_policy_body_is_the_one_the_unit_tests_use(self) -> None:
        assert policy_error_body() == policy_error()

    def test_submit_body_has_the_keys_of_the_unit_test_reply(self) -> None:
        body = submit_body(REQUEST_ID, VIDEO_ENDPOINT, {"prompt": "x"})

        assert body.keys() == submit_reply().keys()


class TestFailures:
    @pytest.mark.parametrize(
        ("kind", "classified"), [("policy", "content_policy"), ("server", "server")]
    )
    def test_a_failing_tool_answers_with_an_error_the_hook_can_classify(
        self, make_stub: MakeStub, kind: str, classified: str
    ) -> None:
        reply = call(make_stub(submit_job=kind), "submit_job", VIDEO_CALL)

        assert result_of(reply)["isError"] is True
        assert describe(text_of(reply)).kind == classified

    def test_a_refused_prompt_comes_back_in_the_input_echo_like_fal_does(
        self, make_stub: MakeStub
    ) -> None:
        asked: Json = {"endpoint_id": VIDEO_ENDPOINT, "input": {"prompt": "kite 4711 over the bay"}}

        reply = call(make_stub(submit_job="policy"), "submit_job", asked)

        assert json.loads(text_of(reply))["detail"][0]["input"] == "kite 4711 over the bay"

    def test_a_refusal_of_a_call_without_a_prompt_echoes_the_fixture_text(
        self, make_stub: MakeStub
    ) -> None:
        reply = call(make_stub(submit_job="policy"), "submit_job", {"input": {"duration": "4"}})

        assert json.loads(text_of(reply)) == policy_error_body()

    def test_only_the_named_tool_fails(self, make_stub: MakeStub) -> None:
        reply = call(make_stub(submit_job="server"), "search_models")

        assert "isError" not in result_of(reply)

    def test_a_tool_the_stub_does_not_offer_cannot_be_made_to_fail(
        self, make_stub: MakeStub
    ) -> None:
        with pytest.raises(ValueError, match="cannot fail tools"):
            make_stub(make_coffee="server")

    def test_a_failure_kind_the_stub_does_not_know_is_refused(self, make_stub: MakeStub) -> None:
        with pytest.raises(ValueError, match="unknown failure kinds boom"):
            make_stub(submit_job="boom")


class TestProtocolErrors:
    def test_an_unknown_method_is_refused_with_method_not_found(self, stub: StubServer) -> None:
        assert error_code(rpc(stub, "resources/list")) == stub_server.METHOD_NOT_FOUND

    def test_an_unknown_tool_is_refused_with_invalid_params(self, stub: StubServer) -> None:
        assert error_code(call(stub, "make_coffee")) == stub_server.INVALID_PARAMS

    def test_a_line_that_is_not_json_gets_a_parse_error_with_a_null_id(
        self, stub: StubServer
    ) -> None:
        reply = stub.handle_line("{nope")

        assert error_code(reply) == stub_server.PARSE_ERROR
        assert reply is not None
        assert reply["id"] is None

    def test_a_json_value_that_is_not_an_object_is_an_invalid_request(
        self, stub: StubServer
    ) -> None:
        assert error_code(stub.handle_line("[1, 2]")) == stub_server.INVALID_REQUEST

    def test_an_answer_from_the_client_is_ignored(self, stub: StubServer) -> None:
        assert stub.handle_line(json.dumps({"jsonrpc": "2.0", "id": 5, "result": {}})) is None


class TestLog:
    def test_a_call_is_logged_with_its_tool_and_arguments(
        self, stub: StubServer, stub_log: Path
    ) -> None:
        call(stub, "submit_job", VIDEO_CALL)

        row = log_rows(stub_log)[-1]

        assert (row["method"], row["tool"], row["arguments"], row["outcome"]) == (
            "tools/call",
            "submit_job",
            VIDEO_CALL,
            "ok",
        )

    def test_a_failed_call_is_logged_as_an_error(self, make_stub: MakeStub, stub_log: Path) -> None:
        call(make_stub(submit_job="server"), "submit_job", VIDEO_CALL)

        assert log_rows(stub_log)[-1]["outcome"] == "error"

    def test_a_long_text_is_cut_and_its_length_kept(self, stub: StubServer, stub_log: Path) -> None:
        call(stub, "upload_file", {"data": "A" * 1000, "nested": [{"deep": "B" * 301}]})

        arguments = cast(Json, log_rows(stub_log)[-1]["arguments"])

        assert arguments["data"] == "A" * stub_server.LOG_STRING_LIMIT + "...[1000 chars]"
        assert arguments["nested"] == [{"deep": "B" * 300 + "...[301 chars]"}]

    def test_every_kind_of_message_leaves_a_row(self, stub: StubServer, stub_log: Path) -> None:
        feed(stub, *HANDSHAKE, {"jsonrpc": "2.0", "id": 4, "method": "nope"}, "{nope")

        outcomes = [row["outcome"] for row in log_rows(stub_log)]

        assert outcomes == ["ok", "notification", "ok", "ok", "method_not_found", "parse_error"]

    def test_rows_carry_the_time_of_the_clock(self, stub: StubServer, stub_log: Path) -> None:
        rpc(stub, "ping")

        assert log_rows(stub_log)[0]["t"] == 1000.0


class TestProcess:
    def test_a_real_process_speaks_over_its_pipes_and_stops_when_stdin_closes(
        self, tmp_path: Path
    ) -> None:
        done = run_stub(tmp_path)

        replies = [json.loads(line) for line in done.stdout.splitlines()]

        assert (done.returncode, [reply["id"] for reply in replies]) == (0, [1, 2, 3])
        assert done.stderr == ""

    def test_the_process_makes_the_folder_of_its_log(self, tmp_path: Path) -> None:
        run_stub(tmp_path)

        methods = [row["method"] for row in log_rows(tmp_path / "deep" / "stub.jsonl")]

        assert methods == ["initialize", "notifications/initialized", "tools/list", "tools/call"]

    def test_a_failure_flag_is_applied_by_the_process(self, tmp_path: Path) -> None:
        done = run_stub(tmp_path, "--fail", "submit_job=policy")

        assert json.loads(done.stdout.splitlines()[-1])["result"]["isError"] is True

    def test_an_unknown_failure_kind_is_refused_before_serving(self, tmp_path: Path) -> None:
        done = run_stub(tmp_path, "--fail", "submit_job=weird")

        assert (done.returncode, done.stdout) == (2, "")
        assert "KIND one of policy, server" in done.stderr


class TestNoNetwork:
    def test_the_stub_imports_the_standard_library_only(self) -> None:
        assert imported_roots(STUB_PATH) <= set(sys.stdlib_module_names)

    def test_the_stub_imports_no_module_that_opens_a_socket(self) -> None:
        assert imported_roots(STUB_PATH) & NETWORK_MODULES == set()
