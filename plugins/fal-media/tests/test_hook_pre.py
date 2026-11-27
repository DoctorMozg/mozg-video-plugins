"""The PreToolUse engine for tools that spend nothing: classes, accounts, uploads, unknown tools."""

from __future__ import annotations

import logging

import pytest
from fal_hook_docs import VIDEO, tool_call
from fal_ledger_docs import (
    NOON,
    PutRaw,
    denied_rules,
    rows_of,
)
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard, answer_by_table
from falkit.ledger import Ledger
from falkit.tools import ToolTable

FREE_TOOLS = [
    "search_models",
    "get_model_schema",
    "get_pricing",
    "search_docs",
    "recommend_model",
    "check_job",
    "wait_for_jobs",
    "get_job_result",
    "cancel_job",
    "estimate_cost",
    "check_account_status",
    "search_guidance",
    "search_request_history",
]
PLATFORM_TOOLS = [
    "fetch_model_requests",
    "get_usage",
    "list_namespaces",
    "search_operations",
    "describe_operation",
    "invoke_operation",
]
# The tools that write the user's fal library, as the server described them on 2026-11-15.
LIBRARY_TOOLS = [
    "library_create",
    "library_delete",
    "library_favorite",
    "library_link",
    "library_update",
]
# Names seen on the landing page or the Platform page that the plugin has not audited.
# Names the server does not list (2026-11-15), shaped like the ones it does.
UNAUDITED_TOOLS = [
    "list_teams",
    "browse_apps",
    "upload_attachment",
    "verify_download",
    "prepare_media_batch",
    "list_apps",
    "fetch_requests",
    "Run_Model",
    "run_model_v2",
    "a_new_tool",
]


class TestSpendsNothing:
    @pytest.mark.parametrize("tool", FREE_TOOLS + PLATFORM_TOOLS)
    def test_a_read_only_tool_is_left_to_the_permission_flow_without_opening_the_ledger(
        self, guard: PreGuard, ledger: Ledger, tool: str
    ) -> None:
        verdict = guard.judge(tool_call(tool, {"endpoint_id": VIDEO}))

        assert verdict.decision is None
        assert verdict.reason == f"{tool} spends nothing"
        assert not ledger.path.exists()

    @pytest.mark.parametrize("tool", FREE_TOOLS)
    def test_a_free_tool_is_named_free_in_the_rule(self, guard: PreGuard, tool: str) -> None:
        assert guard.judge(tool_call(tool)).rule == "free"

    def test_waiting_for_existing_jobs_is_not_judged_whatever_their_number_and_leaves_no_row(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        jobs = [{"endpoint_id": VIDEO, "request_id": f"r{number}"} for number in range(32)]

        verdict = guard.judge(tool_call("wait_for_jobs", {"jobs": jobs}))

        assert (verdict.decision, verdict.rule) == (None, "free")
        assert not ledger.path.exists()

    @pytest.mark.parametrize("tool", PLATFORM_TOOLS)
    def test_a_platform_tool_is_named_so_in_the_rule(self, guard: PreGuard, tool: str) -> None:
        assert guard.judge(tool_call(tool)).rule == "platform_read"

    def test_the_same_tool_of_a_differently_named_server_is_judged_alike(
        self, guard: PreGuard
    ) -> None:
        call = tool_call("check_job")
        other = type(call)("mcp__fal__check_job", "toolu_2", {}, server_name="fal")

        assert guard.judge(other) == guard.judge(call)

    def test_a_free_tool_is_not_denied_when_the_ledger_is_damaged(
        self, guard: PreGuard, put_raw: PutRaw
    ) -> None:
        put_raw(b"garbage\n")

        assert guard.judge(tool_call("get_job_result")).decision is None


class TestLogging:
    @pytest.mark.parametrize(
        ("call", "line"),
        [
            (tool_call("check_job"), "check_job: no decision by free"),
            (tool_call("select_account"), "select_account: ask by account"),
            (tool_call("library_delete"), "library_delete: ask by library"),
            (tool_call("wait_for_jobs"), "wait_for_jobs: no decision by free"),
            (tool_call("list_apps"), "list_apps: deny by unaudited"),
        ],
    )
    def test_every_verdict_is_logged_with_the_tool_and_the_rule(
        self, guard: PreGuard, caplog: pytest.LogCaptureFixture, call: ToolCall, line: str
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.hook_pre")

        guard.judge(call)

        assert [record.getMessage() for record in caplog.records] == [line]

    def test_a_tool_name_cannot_forge_a_second_log_line_or_flood_the_log(
        self, guard: PreGuard, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.hook_pre")

        guard.judge(tool_call("run\nINFO forged: allow by free " + "x" * 500))

        [message] = [record.getMessage() for record in caplog.records]
        assert "\n" not in message
        assert message.startswith("run INFO forged: allow by free xxx")
        assert message.endswith("...: deny by unaudited")
        assert len(message) < 300


class TestTheTableAlone:
    @pytest.mark.parametrize("tool", ["check_job", "get_usage", "select_account", "library_update"])
    def test_it_answers_a_class_that_reserves_nothing_and_records_nothing(
        self, guard: PreGuard, tool: str
    ) -> None:
        call = tool_call(tool)

        assert answer_by_table(ToolTable.load(), call) == guard.judge(call)

    @pytest.mark.parametrize("tool", ["submit_job", "run_model", "upload_file", "submit_jobs", "x"])
    def test_it_leaves_to_the_guard_what_may_reserve_or_record(self, tool: str) -> None:
        assert answer_by_table(ToolTable.load(), tool_call(tool)) is None


class TestAccount:
    def test_changing_the_billed_account_is_asked_not_allowed(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(tool_call("select_account", {"account": "team"}))

        assert (verdict.decision, verdict.rule) == ("ask", "account")
        assert verdict.reason == (
            "select_account changes the account that fal bills. Allow it only if that is meant."
        )
        assert not ledger.path.exists()


class TestLibrary:
    @pytest.mark.parametrize("tool", LIBRARY_TOOLS)
    def test_a_write_to_the_users_library_is_asked_and_leaves_no_row(
        self, guard: PreGuard, ledger: Ledger, tool: str
    ) -> None:
        verdict = guard.judge(tool_call(tool, {"id": "asset-1"}))

        assert (verdict.decision, verdict.rule) == ("ask", "library")
        assert verdict.reason == (
            f"{tool} writes the user's fal library (assets, tags, collections or entities). "
            "Allow it only if the user asked for that."
        )
        assert not ledger.path.exists()

    def test_it_is_asked_even_when_the_ledger_is_damaged(
        self, guard: PreGuard, put_raw: PutRaw
    ) -> None:
        put_raw(b"garbage\n")

        assert guard.judge(tool_call("library_delete", {"id": "asset-1"})).decision == "ask"


class TestBlocked:
    def test_a_batch_submit_is_denied_with_what_to_do_instead(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(tool_call("submit_jobs", {"requests": []}, "toolu_9"))

        assert (verdict.decision, verdict.rule) == ("deny", "blocked")
        assert "Nothing was sent. Send them one by one" in verdict.reason
        [row] = rows_of(ledger.path)
        assert (row.kind, row.text("tool"), row.text("rule")) == (
            "denied",
            "submit_jobs",
            "blocked",
        )
        assert row.text("tool_use_id") == "toolu_9"
        assert row.text("message") == verdict.reason


class TestUnaudited:
    @pytest.mark.parametrize("tool", UNAUDITED_TOOLS)
    def test_a_tool_with_no_row_is_denied_and_the_denial_is_recorded(
        self, guard: PreGuard, ledger: Ledger, tool: str
    ) -> None:
        verdict = guard.judge(tool_call(tool, {"anything": 1}))

        assert (verdict.decision, verdict.rule) == ("deny", "unaudited")
        assert f"The fal tool {tool!r} is not audited" in verdict.reason
        assert "falkit doctor" in verdict.reason
        assert denied_rules(ledger.path) == ["unaudited"]

    def test_the_denied_row_names_the_tool_and_the_call(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(tool_call("list_apps", None, "toolu_7"))

        [row] = rows_of(ledger.path)
        assert (row.text("tool"), row.text("tool_use_id"), row.t) == (
            "list_apps",
            "toolu_7",
            NOON,
        )

    def test_a_name_that_ends_in_the_separator_is_denied_under_its_whole_name(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        call = tool_call("")

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "unaudited")
        assert f"The fal tool {call.tool_name!r} is not audited" in verdict.reason
        assert [row.text("tool") for row in rows_of(ledger.path)] == [call.tool_name]

    def test_the_recorded_message_is_cut_but_the_one_returned_is_whole(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(tool_call("x" * 500))

        [row] = rows_of(ledger.path)
        assert len(row.text("message")) == 400
        assert row.text("message").endswith("...")
        assert "x" * 500 in verdict.reason

    def test_the_denial_stands_when_the_ledger_cannot_be_written(
        self, locked_out_guard: PreGuard, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.hook_pre")

        verdict = locked_out_guard.judge(tool_call("list_apps"))

        assert (verdict.decision, verdict.rule) == ("deny", "unaudited")
        assert [record.getMessage() for record in caplog.records] == [
            "cannot record the refusal unaudited: "
            "the ledger lock x was held by another process for 5 s"
        ]


class TestUpload:
    @pytest.mark.parametrize(
        "arguments",
        [
            {"prepare_upload": True, "file_name": "a.png", "file_size": 10},
            {"url": "https://example.com/a.png"},
            {"data": "aGVsbG8="},
            {"data": "x" * 100_000},
            {"prepare_upload": True, "url": "https://example.com/a.png"},
            {"prepare_upload": False, "url": "https://example.com/a.png"},
        ],
        ids=["prepared", "url", "small data", "data at the limit", "both", "url, no prepare"],
    )
    def test_a_prepared_upload_a_url_or_small_data_is_left_to_the_permission_flow(
        self, guard: PreGuard, ledger: Ledger, arguments: dict[str, object]
    ) -> None:
        verdict = guard.judge(tool_call("upload_file", arguments))

        assert (verdict.decision, verdict.rule) == (None, "upload")
        assert not ledger.path.exists()

    def test_base64_over_the_limit_is_denied_and_points_to_a_prepared_upload(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(tool_call("upload_file", {"data": "x" * 100_001}))

        assert (verdict.decision, verdict.rule) == ("deny", "upload_too_big")
        assert "100001 characters" in verdict.reason
        assert denied_rules(ledger.path) == ["upload_too_big"]

    def test_the_advice_names_the_steps_and_the_address_to_pass_on(self, guard: PreGuard) -> None:
        verdict = guard.judge(tool_call("upload_file", {"data": "x" * 100_001}))

        assert verdict.reason.endswith(
            "Call upload_file with prepare_upload true, file_name and file_size instead, send the "
            "file with `falkit upload PATH --url UPLOAD_URL --file-url FILE_URL`, and pass "
            "the file_url of that answer to the model."
        )
        assert "the URL it prints" not in verdict.reason

    def test_a_prepared_upload_flag_does_not_excuse_a_huge_inline_body(
        self, guard: PreGuard
    ) -> None:
        verdict = guard.judge(
            tool_call("upload_file", {"prepare_upload": True, "data": "x" * 100_001})
        )

        assert verdict.rule == "upload_too_big"

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"prepare_upload": "true"},
            {"prepare_upload": False},
            {"prepare_upload": 1},
            {"url": ""},
            {"url": "   "},
            {"url": 5},
            {"data": ""},
            {"data": 5},
            {"file_name": "a.png", "file_size": 10},
        ],
        ids=[
            "nothing",
            "prepare as text",
            "prepare false",
            "prepare as number",
            "empty url",
            "blank url",
            "url as number",
            "empty data",
            "data as number",
            "file name only",
        ],
    )
    def test_a_call_that_names_no_source_is_denied(
        self, guard: PreGuard, ledger: Ledger, arguments: dict[str, object]
    ) -> None:
        verdict = guard.judge(tool_call("upload_file", arguments))

        assert (verdict.decision, verdict.rule) == ("deny", "upload_unclear")
        assert verdict.reason == (
            "upload_file needs prepare_upload (for a local file), a public url, or small "
            "base64 data."
        )
        assert denied_rules(ledger.path) == ["upload_unclear"]
