"""The table of fal MCP tools: the shipped file, the lookup by name, and the refusals."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fal_tool_docs import MISSING, document, row, with_source, with_tool
from falkit.config import STALE_AFTER_DAYS, TOOLS_PATH
from falkit.errors import FalError
from falkit.tools import TOOL_CLASSES, ToolDataError, ToolTable, short_name

# The classes of the plugin design, 2026-10-18, with the names written in the public fal documents.
FREE = {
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
}
# Read-only tools of the server, as its own descriptions name them (2026-11-15).
FREE |= {
    "browse_models",
    "get_generation_defaults",
    "get_job_recipe",
    "get_submission",
    "inspect_images",
    "library_read",
    "library_search",
    "list_accounts",
    "list_model_sets",
    "open_library",
    "prepare_deliverables",
    "prepare_media_transform",
    "prepare_media_workflow",
    "read_guidance",
    "resolve_model_inputs",
    "show_media",
    "verify_upload",
}
PLATFORM_READ = {
    "fetch_model_requests",
    "get_usage",
    "list_namespaces",
    "search_operations",
    "describe_operation",
    "invoke_operation",
}

# The grouped writers of the user's fal library, as the server's descriptions name them, 2026-11-15.
LIBRARY = {
    "library_create",
    "library_delete",
    "library_favorite",
    "library_link",
    "library_update",
}


FileMaker = Callable[[str, bytes | str], Path]


@pytest.fixture(scope="module")
def shipped() -> ToolTable:
    return ToolTable.load()


class TestShippedFile:
    @pytest.mark.parametrize(
        ("tool_class", "names"),
        [
            ("free", FREE),
            ("platform_read", PLATFORM_READ),
            ("billable", {"run_model", "submit_job", "submit_jobs"}),
            ("upload", {"upload_file"}),
            ("account", {"select_account"}),
            ("library", LIBRARY),
            ("blocked", {"send_feedback"}),
        ],
    )
    def test_each_class_holds_the_tools_the_design_names(
        self, shipped: ToolTable, tool_class: str, names: set[str]
    ) -> None:
        assert set(shipped.names(tool_class)) == names  # type: ignore[arg-type]

    def test_no_tool_is_in_two_classes_and_every_class_is_used(self, shipped: ToolTable) -> None:
        rows = shipped.rows()

        assert len({row.name for row in rows}) == len(rows)
        assert {row.tool_class for row in rows} == set(TOOL_CLASSES)

    def test_every_row_names_its_page_and_the_day_it_was_read(self, shipped: ToolTable) -> None:
        assert [
            (
                row.name,
                urlsplit(row.source.url).netloc.endswith("fal.ai"),
                row.verified_on.year >= 2026,
            )
            for row in shipped.rows()
        ] == [(row.name, True, True) for row in shipped.rows()]

    def test_the_batch_tool_is_priced_like_a_single_submit(self, shipped: ToolTable) -> None:
        found = shipped.lookup("mcp__plugin_fal-media_fal__submit_jobs")

        assert found is not None
        assert (found.tool_class, found.source.key, found.verified_on.isoformat()) == (
            "billable",
            "server",
            "2026-11-28",
        )
        assert "UNTESTED" in found.note

    def test_feedback_to_fal_is_blocked_with_what_to_do_instead(self, shipped: ToolTable) -> None:
        found = shipped.lookup("mcp__fal__send_feedback")

        assert found is not None
        assert "for the user to send" in found.reason

    def test_the_shipped_file_is_the_one_the_config_points_to(self) -> None:
        assert TOOLS_PATH.name == "tools.json"
        assert TOOLS_PATH.parent.name == "data"


class TestShortName:
    @pytest.mark.parametrize(
        ("name", "short"),
        [
            ("mcp__plugin_fal-media_fal__run_model", "run_model"),
            ("mcp__fal__submit_job", "submit_job"),
            ("run_model", "run_model"),
            ("mcp__fal__", ""),
            ("mcp__a__b__c", "c"),
            ("a_b", "a_b"),
        ],
    )
    def test_it_is_what_follows_the_last_double_underscore(self, name: str, short: str) -> None:
        assert short_name(name) == short

    @pytest.mark.parametrize("name", ["", "   ", None, 5])
    def test_a_name_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match=r"tool_name must be a non-empty text"):
            short_name(name)  # type: ignore[arg-type]


class TestLookup:
    @pytest.mark.parametrize(
        ("name", "tool_class"),
        [
            ("mcp__plugin_fal-media_fal__run_model", "billable"),
            ("mcp__fal__submit_job", "billable"),
            ("mcp__fal-ai__check_job", "free"),
            ("mcp__fal__wait_for_jobs", "free"),
            ("mcp__fal__search_guidance", "free"),
            ("mcp__plugin_other_fal__upload_file", "upload"),
            ("mcp__fal__select_account", "account"),
            ("mcp__plugin_fal-media_fal__library_delete", "library"),
            ("mcp__fal__invoke_operation", "platform_read"),
            ("mcp__fal__submit_jobs", "billable"),
            ("run_model", "billable"),
        ],
    )
    def test_the_class_follows_the_tool_name_whatever_the_server_is_called(
        self, shipped: ToolTable, name: str, tool_class: str
    ) -> None:
        found = shipped.lookup(name)

        assert found is not None
        assert found.tool_class == tool_class

    @pytest.mark.parametrize(
        "name",
        [
            "mcp__fal__wait_for_jobs_now",
            "mcp__fal__list_teams",
            "mcp__fal__search_guidance_now",
            "mcp__fal__Run_Model",
            "mcp__fal__run_model ",
            "mcp__fal__run_model_v2",
            "mcp__fal__list_apps",
            "mcp__fal__",
            "mcp__fal__run_model__x",
        ],
    )
    def test_a_tool_with_no_row_is_not_found_so_the_guard_denies_it(
        self, shipped: ToolTable, name: str
    ) -> None:
        assert shipped.lookup(name) is None


class TestSources:
    def test_a_row_points_to_the_page_it_names_among_several(self) -> None:
        body = with_source(
            "landing", {"url": "https://example.com/landing", "title": "The landing"}
        )
        tools = dict(body["tools"])  # type: ignore[call-overload]
        tools["select_account"] = row(source="landing", **{"class": "account"})
        table = ToolTable.parse(document(sources=body["sources"], tools=tools))

        found = table.lookup("select_account")
        other = table.lookup("search_models")

        assert found is not None
        assert other is not None
        assert (found.source.key, found.source.url, found.source.title) == (
            "landing",
            "https://example.com/landing",
            "The landing",
        )
        assert (other.source.key, other.source.url) == ("docs", "https://example.com/mcp")

    @pytest.mark.parametrize(
        ("tool", "key"),
        [
            ("search_models", "docs"),
            ("run_model", "docs"),
            ("select_account", "landing"),
            ("submit_jobs", "server"),
            ("get_usage", "platform"),
            ("wait_for_jobs", "server"),
        ],
    )
    def test_the_shipped_rows_name_the_page_each_tool_was_seen_on(
        self, shipped: ToolTable, tool: str, key: str
    ) -> None:
        found = shipped.lookup(tool)

        assert found is not None
        assert found.source.key == key


class TestStaleRows:
    def table(self) -> ToolTable:
        return ToolTable.parse(document())

    def test_a_row_is_stale_only_after_the_limit_of_days(self) -> None:
        on_the_day = date.fromordinal(date(2026, 10, 24).toordinal() + STALE_AFTER_DAYS)
        after = date.fromordinal(on_the_day.toordinal() + 1)

        assert self.table().stale_rows(on_the_day) == ()
        assert [row.name for row in self.table().stale_rows(after)] == [
            "search_models",
            "run_model",
        ]

    def test_a_row_is_as_old_as_the_days_since_it_was_read(self) -> None:
        found = self.table().lookup("search_models")

        assert found is not None
        assert found.age_days(date(2026, 10, 27)) == 3


BROKEN = [
    pytest.param([], "tools data: the file: must be an object, got []", id="a list"),
    pytest.param(None, "the file: must be an object, got None", id="null"),
    pytest.param(document(tools=MISSING), "the file: lacks tools", id="no tools"),
    pytest.param(document(sources=MISSING), "the file: lacks sources", id="no sources"),
    pytest.param(document(extra=1), "the file: has unexpected extra", id="extra key"),
    pytest.param(document(schema_version=2), "schema_version: must be 1, got 2", id="version 2"),
    pytest.param(document(schema_version=True), "schema_version: must be 1, got True", id="true"),
    pytest.param(document(schema_version="1"), "schema_version: must be 1, got '1'", id="text"),
    pytest.param(document(tools={}), "tools: must name at least one tool", id="empty tools"),
    pytest.param(document(tools=[]), "tools: must be an object", id="tools list"),
    pytest.param(document(sources={}), "sources: must name at least one page", id="no pages"),
    pytest.param(document(sources=[]), "sources: must be an object", id="sources list"),
    pytest.param(
        with_source("docs", {"url": "https://example.com"}),
        "sources/docs: lacks title",
        id="source without title",
    ),
    pytest.param(
        with_source("docs", {"url": "http://example.com", "title": "t"}),
        "sources/docs/url: must be an https address without spaces",
        id="source over http",
    ),
    pytest.param(
        with_source("docs", {"url": "https://example.com", "title": " "}),
        "sources/docs/title: must be a non-empty text",
        id="source blank title",
    ),
    pytest.param(with_source("docs", "x"), "sources/docs: must be an object", id="source text"),
    pytest.param(with_tool("Bad", row()), "tools/Bad: is not a usable tool name", id="capital"),
    pytest.param(with_tool("9lives", row()), "tools/9lives: is not a usable tool name", id="digit"),
    pytest.param(with_tool("a-b", row()), "tools/a-b: is not a usable tool name", id="hyphen"),
    pytest.param(with_tool("t", "x"), "tools/t: must be an object", id="row text"),
    pytest.param(with_tool("t", row(**{"class": MISSING})), "tools/t: lacks class", id="no class"),
    pytest.param(with_tool("t", row(note=MISSING)), "tools/t: lacks note", id="no note"),
    pytest.param(with_tool("t", row(color=1)), "tools/t: has unexpected color", id="row extra"),
    pytest.param(
        with_tool("t", row(**{"class": "paid"})),
        "tools/t/class: must be one of free, platform_read, billable, upload, account, library, "
        "blocked",
        id="unknown class",
    ),
    pytest.param(
        with_tool("t", row(source="elsewhere")),
        "tools/t/source: names 'elsewhere', which is not in sources",
        id="unknown source",
    ),
    pytest.param(
        with_tool("t", row(verified_on="24.10.2026")),
        "tools/t/verified_on: must be a date written YYYY-MM-DD",
        id="bad date",
    ),
    pytest.param(
        with_tool("t", row(note="")),
        "tools/t/note: must be a non-empty text",
        id="blank note",
    ),
    pytest.param(
        with_tool("t", row(**{"class": "blocked"})),
        "tools/t: a blocked tool needs a reason, and no other tool takes one",
        id="blocked without reason",
    ),
    pytest.param(
        with_tool("t", row(reason="because")),
        "tools/t: a blocked tool needs a reason, and no other tool takes one",
        id="reason on a free tool",
    ),
    pytest.param(
        with_tool("t", row(**{"class": "blocked", "reason": " "})),
        "tools/t/reason: must be a non-empty text",
        id="blank reason",
    ),
]


class TestRefusals:
    @pytest.mark.parametrize(("body", "message"), BROKEN)
    def test_a_file_that_breaks_the_format_is_refused_with_the_place(
        self, body: object, message: str
    ) -> None:
        with pytest.raises(ToolDataError) as caught:
            ToolTable.parse(body)

        assert message in str(caught.value)

    def test_the_refusal_is_a_fal_error(self) -> None:
        assert issubclass(ToolDataError, FalError)

    def test_the_origin_of_the_file_leads_the_message(self) -> None:
        with pytest.raises(ToolDataError, match=r"^my\.json: the file: must be an object"):
            ToolTable.parse([], "my.json")


class TestLoad:
    def test_a_valid_file_is_read_from_the_path(self, make_file: FileMaker) -> None:
        path = make_file("tools.json", json.dumps(document()))

        table = ToolTable.load(path)

        assert [row.name for row in table.rows()] == ["search_models", "run_model"]

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            ("{", "is not valid JSON"),
            ('{"a": 1, "a": 2}', "appears twice"),
            ('{"a": NaN}', "is not a finite JSON number"),
            ("[1, 2", "tools data"),
        ],
    )
    def test_text_that_is_not_strict_json_is_refused_as_tools_data(
        self, make_file: FileMaker, content: str, message: str
    ) -> None:
        path = make_file("tools.json", content)

        with pytest.raises(ToolDataError, match=message):
            ToolTable.load(path)

    def test_a_file_that_breaks_the_format_is_refused_with_its_path(
        self, make_file: FileMaker
    ) -> None:
        path = make_file("tools.json", json.dumps(document(schema_version=2)))

        with pytest.raises(ToolDataError) as caught:
            ToolTable.load(path)

        assert str(caught.value).startswith(f"{path}: schema_version: must be 1")

    def test_a_missing_file_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ToolDataError, match=r"tools data"):
            ToolTable.load(tmp_path / "absent.json")

    def test_the_error_of_the_reader_is_not_lost(self, tmp_path: Path) -> None:
        with pytest.raises(ToolDataError) as caught:
            ToolTable.load(tmp_path / "absent.json")

        assert isinstance(caught.value.__cause__, FileNotFoundError)
