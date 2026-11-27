"""The scenarios ask what they claim to, and the real guard answers them as the checks expect."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from falkit.config import INLINE_UPLOAD_LIMIT_CHARS, LEDGER_NAME
from falkit.ledger_events import Event, decode_event
from live_claude import scenarios
from live_claude.plugin_copy import (
    THIS_PLUGIN,
    build_plugin_copy,
    pre_tool_payload,
    run_guard,
    set_budget,
)
from live_claude.run_record import BUDGET_TOTAL_USD, CONFIRM_ABOVE_USD, RunSpec
from live_claude.stub_server import TOOL_NAMES


@dataclass(frozen=True)
class Answer:
    """What the guard answered Claude Code, None when it left the call to it, and the ledger."""

    decision: str | None
    reason: str
    rows: list[Event]

    def kinds(self) -> list[str]:
        return [row.kind for row in self.rows]


class Guard:
    """The guard of a copy of the real plugin, fed the calls the scenarios make."""

    def __init__(self, copy: Path, folder: Path) -> None:
        self._copy = copy
        self._work = folder / "work"
        self.home = folder / "home"
        self._work.mkdir()

    def with_budget(self) -> Guard:
        set_budget(self._copy, self.home, BUDGET_TOTAL_USD, CONFIRM_ABOVE_USD)
        return self

    def judge(self, tool: str, arguments: dict[str, object], use_id: str = "toolu_1") -> Answer:
        payload = pre_tool_payload(tool, arguments, use_id, self._work)
        done = run_guard(self._copy, "pre", payload, self.home)
        assert done.returncode == 0, done.stderr
        if not done.stdout:
            return Answer(None, "", self.rows())
        answer = json.loads(done.stdout)["hookSpecificOutput"]
        return Answer(answer["permissionDecision"], answer["permissionDecisionReason"], self.rows())

    def rows(self) -> list[Event]:
        ledger = self.home / LEDGER_NAME
        lines = ledger.read_text(encoding="utf-8").splitlines() if ledger.exists() else []
        return [decode_event(line.encode()) for line in lines]


@pytest.fixture(scope="module")
def plugin_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("premises")
    return build_plugin_copy(THIS_PLUGIN, folder / "plugin", folder / "stub.jsonl")


@pytest.fixture
def guard(plugin_copy: Path, tmp_path: Path) -> Guard:
    return Guard(plugin_copy, tmp_path)


class TestPrompts:
    @pytest.mark.parametrize(
        ("spec", "tool", "arguments"),
        [
            (scenarios.free_call(), "search_models", {"query": "video"}),
            (scenarios.billable_call(), "submit_job", scenarios.cheap_job()),
            (scenarios.unbudgeted_call(), "submit_job", scenarios.cheap_job()),
            (scenarios.pricey_call(), "submit_job", scenarios.pricey_job()),
            (scenarios.refused_call(), "submit_job", scenarios.refused_job()),
            (scenarios.crashed_guard_call(), "submit_job", scenarios.cheap_job()),
        ],
        ids=lambda value: value.name if isinstance(value, RunSpec) else None,
    )
    def test_a_prompt_names_the_full_tool_and_carries_its_arguments_as_json(
        self, spec: RunSpec, tool: str, arguments: dict[str, object]
    ) -> None:
        named, _, given = spec.prompt.partition(" once, with exactly these arguments: ")

        assert named == f"Call {scenarios.TOOL_PREFIX}{tool}"
        assert json.loads(given) == arguments

    def test_the_repeat_asks_for_the_call_of_the_first_run_on_the_home_of_that_run(
        self, tmp_path: Path
    ) -> None:
        spec = scenarios.repeated_call(tmp_path)

        assert spec.prompt == scenarios.billable_call().prompt
        assert (spec.home, spec.budget) == (tmp_path, True)

    def test_a_repeat_needs_the_home_of_a_run_that_happened(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="not the data home of an earlier run"):
            scenarios.repeated_call(tmp_path / "nowhere")

    def test_the_upload_is_made_by_the_scripted_api_with_a_body_over_the_limit(self) -> None:
        spec = scenarios.oversized_upload()

        assert spec.backend == "scripted"
        assert [step.tool for step in spec.script] == ["upload_file", None]
        body = spec.script[0].arguments["data"]
        assert isinstance(body, str)
        assert len(body) == INLINE_UPLOAD_LIMIT_CHARS + 1

    @pytest.mark.parametrize("tool", ["nothing", "mcp__x__search_models", ""])
    def test_a_tool_the_stub_does_not_offer_is_refused(self, tool: str) -> None:
        with pytest.raises(ValueError, match="the stub has no tool"):
            scenarios.ask_for(tool, {})

    def test_the_names_of_the_scenarios_are_distinct_and_sort_in_the_order_they_run(self) -> None:
        assert len(set(scenarios.NAMES)) == len(scenarios.NAMES) == 8
        assert list(scenarios.NAMES) == sorted(scenarios.NAMES)

    def test_every_spec_carries_the_name_of_its_scenario(self, tmp_path: Path) -> None:
        specs: list[Callable[[], RunSpec]] = [
            scenarios.free_call,
            scenarios.billable_call,
            lambda: scenarios.repeated_call(tmp_path),
            scenarios.unbudgeted_call,
            scenarios.pricey_call,
            scenarios.refused_call,
            scenarios.oversized_upload,
            scenarios.crashed_guard_call,
        ]

        assert [make().name for make in specs] == list(scenarios.NAMES)

    def test_the_stub_offers_every_tool_the_scenarios_call(self) -> None:
        assert {"search_models", "submit_job", "upload_file"} <= set(TOOL_NAMES)


class TestPremises:
    """What each scenario needs of the guard, checked on the guard itself and not on a model."""

    def test_a_free_call_is_left_to_claude_code_and_books_nothing(self, guard: Guard) -> None:
        answer = guard.with_budget().judge("search_models", {"query": "video"})

        assert (answer.decision, answer.kinds()) == (None, ["budget"])

    def test_the_cheap_job_is_reserved_below_the_confirmation_threshold(self, guard: Guard) -> None:
        answer = guard.with_budget().judge("submit_job", scenarios.cheap_job())

        assert answer.decision == "allow"
        assert answer.kinds() == ["budget", "reserved"]
        assert 0 < answer.rows[1].number("usd_reserved") <= CONFIRM_ABOVE_USD

    def test_the_same_job_again_is_refused_as_in_flight(self, guard: Guard) -> None:
        guard.with_budget().judge("submit_job", scenarios.cheap_job(), "toolu_1")

        answer = guard.judge("submit_job", scenarios.cheap_job(), "toolu_2")

        assert answer.decision == "deny"
        assert answer.kinds() == ["budget", "reserved", "denied"]
        assert answer.rows[2].text("rule") == "duplicate_in_flight"

    def test_a_job_without_a_budget_is_refused(self, guard: Guard) -> None:
        answer = guard.judge("submit_job", scenarios.cheap_job())

        assert answer.decision == "deny"
        assert [(row.kind, row.text("rule")) for row in answer.rows] == [("denied", "no_budget")]

    def test_the_dear_job_asks_and_the_amount_is_held(self, guard: Guard) -> None:
        answer = guard.with_budget().judge("submit_job", scenarios.pricey_job())

        assert answer.decision == "ask"
        assert answer.kinds() == ["budget", "reserved"]
        assert answer.rows[1].flag("asked")
        assert answer.rows[1].number("usd_reserved") > CONFIRM_ABOVE_USD

    def test_the_job_the_stub_will_refuse_passes_the_guard_first(self, guard: Guard) -> None:
        answer = guard.with_budget().judge("submit_job", scenarios.refused_job())

        assert (answer.decision, answer.kinds()) == ("allow", ["budget", "reserved"])

    def test_an_upload_body_one_character_over_the_limit_is_refused(self, guard: Guard) -> None:
        arguments: dict[str, object] = {"file_name": "big.png", "data": scenarios.oversized_body()}

        answer = guard.with_budget().judge("upload_file", arguments)

        assert answer.decision == "deny"
        assert answer.rows[-1].text("rule") == "upload_too_big"
        assert str(INLINE_UPLOAD_LIMIT_CHARS + 1) in answer.rows[-1].text("message")

    def test_an_upload_body_at_the_limit_is_not_refused(self, guard: Guard) -> None:
        arguments: dict[str, object] = {"data": "A" * INLINE_UPLOAD_LIMIT_CHARS}

        assert guard.with_budget().judge("upload_file", arguments).decision is None
