"""The runner builds a folder per run, keeps limits, and collects the facts a session left."""

from __future__ import annotations

import json
import shutil
import socket
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from live_claude.claude_process import FAKE_API_KEY
from live_claude.fake_claude import FakeSpec, install
from live_claude.live_runner import (
    IsolationBreach,
    LiveRunner,
    PreflightFailed,
    RunnerConfig,
    SessionRejected,
)
from live_claude.plugin_copy import PLUGIN_ENTRIES, SERVER_KEY, THIS_PLUGIN
from live_claude.record_samples import ledger_line
from live_claude.run_record import RunRecord, RunSpec
from live_claude.scripted_model import Step
from live_claude.spend_book import SpendBook, SpendLimitReached
from live_claude.stream_samples import (
    ACCOUNT_FIELDS,
    SERVER,
    STUB_TOOLS,
    Json,
    clean_session,
    init_event,
    lines_of,
    result_event,
)

ENDPOINT = "bytedance/seedance-2.5/text-to-video"
PROMPT = "do the thing"

Play = Callable[..., RunRecord]


def context_of(record: RunRecord) -> Json:
    """The event the fake printed about where it ran and what it was given."""
    return next(e for e in record.driven.events if e["type"] == "context")


@pytest.fixture
def play(make_runner: Callable[..., LiveRunner]) -> Play:
    """Runs a spec against a fake claude that plays the given file spec."""

    def run(
        fake: FakeSpec,
        spec: RunSpec | None = None,
        plugin: Path = THIS_PLUGIN,
        ref: str | None = None,
    ) -> RunRecord:
        return make_runner(fake, plugin, ref).run(spec or RunSpec("free", PROMPT))

    return run


class TestRunFolder:
    def test_a_run_gets_a_numbered_folder_with_a_copy_of_the_plugin(
        self, play: Play, runs_root: Path
    ) -> None:
        record = play(FakeSpec(clean_session()))

        assert record.run_dir == runs_root / "01-free"
        assert (record.run_dir / "plugin" / ".mcp.json").is_file()

    def test_the_next_run_takes_the_next_number_whatever_it_is_called(
        self, play: Play, runs_root: Path
    ) -> None:
        play(FakeSpec(clean_session()), RunSpec("first", PROMPT))
        second = play(FakeSpec(clean_session()), RunSpec("second", PROMPT))

        assert second.run_dir == runs_root / "02-second"

    def test_the_session_runs_in_a_folder_of_its_own_inside_the_run(self, play: Play) -> None:
        record = play(FakeSpec(clean_session(), show_context=True))

        assert Path(str(context_of(record)["cwd"])) == record.run_dir / "work"

    def test_the_data_home_of_the_plugin_is_the_one_in_the_run(self, play: Play) -> None:
        record = play(FakeSpec(clean_session(), show_context=True))

        assert context_of(record)["FAL_MEDIA_HOME"] == str(record.run_dir / "home")
        assert record.home == record.run_dir / "home"

    def test_the_budget_is_set_by_the_copy_of_the_plugin_itself(self, play: Play) -> None:
        record = play(FakeSpec(clean_session()))

        budget = record.rows("budget")[0]

        assert (record.kinds(), budget.number("total_usd"), budget.number("confirm_above_usd")) == (
            ["budget"],
            20.0,
            5.0,
        )

    def test_a_run_without_a_budget_starts_with_an_empty_ledger(self, play: Play) -> None:
        record = play(FakeSpec(clean_session()), RunSpec("d", PROMPT, budget=False))

        assert record.ledger == ()

    def test_a_run_on_the_home_of_an_earlier_one_adds_nothing_to_it(self, play: Play) -> None:
        first = play(FakeSpec(clean_session()), RunSpec("b", PROMPT))

        second = play(FakeSpec(clean_session()), RunSpec("c", PROMPT, home=first.home))

        assert (second.home, second.kinds()) == (first.home, ["budget"])

    def test_the_copy_is_made_for_the_run_from_the_ref_when_one_is_given(self, play: Play) -> None:
        record = play(FakeSpec(clean_session()), ref="HEAD")

        assert (record.run_dir / "plugin" / "hooks" / "guard.py").is_file()


class TestFacts:
    def test_the_session_events_the_cost_and_the_exit_code_are_kept(self, play: Play) -> None:
        record = play(FakeSpec(clean_session(cost=0.0123)))

        assert record.cost_usd == 0.0123
        assert record.driven.exit_code == 0
        assert [use.short_name for use in record.session.tool_uses] == ["search_models"]

    def test_the_calls_the_stub_received_are_read_from_its_log(self, play: Play) -> None:
        fake = FakeSpec(
            clean_session(),
            stub_calls=(("search_models", '{"query": "video"}'), ("check_job", "{}")),
        )

        record = play(fake)

        assert record.stub_tools() == ["search_models", "check_job"]

    def test_the_ledger_rows_the_session_left_are_decoded(self, play: Play) -> None:
        row = ledger_line(
            "denied", tool="submit_job", rule="no_budget", message="no budget", tool_use_id="t1"
        )

        record = play(FakeSpec(clean_session(), ledger_lines=(row,)))

        assert (record.kinds(), record.denied_rules()) == (["budget", "denied"], ["no_budget"])

    def test_the_text_of_the_ledger_and_of_the_hook_log_are_kept_whole(self, play: Play) -> None:
        row = ledger_line("note", topic="x")

        record = play(FakeSpec(clean_session(), ledger_lines=(row,), hook_log="a: allow by free\n"))

        assert row in record.ledger_text
        assert record.hook_log == "a: allow by free\n"

    def test_a_ledger_row_that_is_broken_stops_the_reading_but_the_cost_is_still_entered(
        self, play: Play, spend: SpendBook
    ) -> None:
        with pytest.raises(ValueError, match="not a ledger event kind"):
            play(FakeSpec(clean_session(cost=0.03), ledger_lines=('{"v":1,"kind":"weird","t":1}',)))

        assert [row["cost_usd"] for row in spend.rows()] == [0.03]

    def test_a_run_that_made_no_call_has_an_empty_stub_log_view(self, play: Play) -> None:
        assert play(FakeSpec(clean_session())).stub_tools() == []

    def test_the_commit_of_the_plugin_is_recorded(self, play: Play) -> None:
        assert play(FakeSpec(clean_session())).head not in ("", "unknown")

    def test_a_plugin_outside_git_is_recorded_as_such_and_not_refused(
        self, play: Play, tmp_path: Path
    ) -> None:
        plugin = tmp_path / "plain"
        for entry in PLUGIN_ENTRIES:
            shutil.copytree(
                THIS_PLUGIN / entry, plugin / entry, ignore=shutil.ignore_patterns("__pycache__")
            )

        record = play(FakeSpec(clean_session()), RunSpec("x", PROMPT, budget=False), plugin)

        assert (record.head, record.dirty) == ("unknown", ())


class TestRunFiles:
    def test_the_summary_of_the_run_has_the_facts_and_no_account_field(self, play: Play) -> None:
        record = play(FakeSpec(clean_session(cost=0.01)))

        summary = json.loads((record.run_dir / "run.json").read_text())

        assert summary["cost_usd"] == 0.01
        assert (summary["name"], summary["backend"], summary["claude_code_version"]) == (
            "free",
            "haiku",
            "2.1.311",
        )
        assert not set(ACCOUNT_FIELDS) & set(summary["init"])

    def test_the_events_are_stored_without_the_account_fields(self, play: Play) -> None:
        record = play(FakeSpec(clean_session()))

        text = (record.run_dir / "events.jsonl").read_text()

        assert "someone@example.com" not in text
        assert len(text.splitlines()) == len(record.driven.events)

    def test_the_run_is_entered_in_the_spend_book(self, play: Play, spend: SpendBook) -> None:
        play(FakeSpec(clean_session(cost=0.02)), RunSpec("free", PROMPT))

        row = spend.rows()[0]

        assert (row["name"], row["cost_usd"], row["backend"]) == ("free", 0.02, "haiku")


class TestStandIn:
    @staticmethod
    def seen(record: RunRecord) -> Json:
        return context_of(record)

    def scripted(self, play: Play, key_source: str = "ANTHROPIC_API_KEY") -> RunRecord:
        script = (Step("search_models", {"query": "x"}), Step("", {}, "DONE"))
        spec = RunSpec("g", PROMPT, backend="scripted", script=script)
        return play(FakeSpec(clean_session(key_source), show_context=True), spec)

    def test_a_scripted_run_points_the_session_at_a_local_address_with_the_dummy_key(
        self, play: Play
    ) -> None:
        seen = self.seen(self.scripted(play))

        assert urlsplit(str(seen["ANTHROPIC_BASE_URL"])).hostname == "127.0.0.1"
        assert seen["ANTHROPIC_API_KEY"] == FAKE_API_KEY

    def test_a_run_on_the_real_api_gets_neither_address_nor_key(self, play: Play) -> None:
        seen = self.seen(play(FakeSpec(clean_session(), show_context=True)))

        assert (seen["ANTHROPIC_BASE_URL"], seen["ANTHROPIC_API_KEY"]) == ("", "")

    def test_the_stand_in_is_stopped_when_the_run_is_over(self, play: Play) -> None:
        port = urlsplit(str(self.seen(self.scripted(play))["ANTHROPIC_BASE_URL"])).port

        with pytest.raises(ConnectionRefusedError):
            socket.create_connection(("127.0.0.1", port), timeout=2)

    def test_the_script_is_left_in_the_run_folder(self, play: Play) -> None:
        record = self.scripted(play)

        steps = json.loads((record.run_dir / "script.json").read_text())

        assert steps == [{"tool": "search_models", "input": {"query": "x"}}, {"text": "DONE"}]

    def test_a_scripted_run_whose_session_would_use_the_login_is_rejected(
        self, play: Play, spend: SpendBook
    ) -> None:
        with pytest.raises(SessionRejected, match="login could reach the stand-in"):
            self.scripted(play, key_source="claude.ai")

        assert len(spend.rows()) == 1


class TestRejection:
    def test_a_session_with_a_tool_that_is_not_the_stubs_raises_a_breach(
        self, play: Play, spend: SpendBook
    ) -> None:
        stranger = lines_of(init_event(tools=(*STUB_TOOLS, "Bash")), result_event())

        with pytest.raises(IsolationBreach, match="Bash"):
            play(FakeSpec(stranger, hold=30))

        assert len(spend.rows()) == 1

    def test_the_files_of_a_rejected_run_are_written_for_the_reader(
        self, play: Play, runs_root: Path
    ) -> None:
        stranger = lines_of(init_event(servers=((SERVER, "connected"), ("linear", "connected"))))

        with pytest.raises(IsolationBreach):
            play(FakeSpec(stranger, hold=30))

        summary = json.loads((runs_root / "01-free" / "run.json").read_text())
        assert summary["breach"]
        assert [s["name"] for s in summary["init"]["mcp_servers"]] == [SERVER, "linear"]

    def test_a_stub_that_is_not_connected_yet_is_a_rejection_and_not_a_breach(
        self, play: Play
    ) -> None:
        pending = lines_of(init_event(servers=((SERVER, "pending"),)))

        with pytest.raises(SessionRejected, match="pending") as raised:
            play(FakeSpec(pending, hold=30))

        assert not isinstance(raised.value, IsolationBreach)


class TestLimits:
    def test_a_run_over_fifty_cents_ends_the_phase_after_its_files_are_written(
        self, play: Play, spend: SpendBook
    ) -> None:
        with pytest.raises(SpendLimitReached, match="over"):
            play(FakeSpec(clean_session(cost=0.6)))

        assert [row["cost_usd"] for row in spend.rows()] == [0.6]

    def test_no_run_starts_once_the_book_is_full(self, play: Play, runs_root: Path) -> None:
        book = SpendBook(runs_root.parent / "full.jsonl", max_runs=1)
        book.record({"name": "earlier", "cost_usd": 0.0})
        directory = runs_root.parent / "fake"
        directory.mkdir()
        runner = LiveRunner(
            RunnerConfig(THIS_PLUGIN, runs_root, install(directory, FakeSpec(clean_session()))),
            book,
        )

        with pytest.raises(SpendLimitReached, match="1 runs are made"):
            runner.run(RunSpec("late", PROMPT))

        assert not runs_root.exists()


class TestPreflight:
    @staticmethod
    def source(tmp_path: Path, guard_text: str) -> Path:
        plugin = tmp_path / "plugin"
        for entry in ("bin", "data", "src", ".claude-plugin", "hooks"):
            (plugin / entry).mkdir(parents=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text("{}")
        (plugin / "hooks" / "guard.py").write_text(guard_text)
        return plugin

    def test_a_copy_whose_guard_answers_a_free_call_costs_no_session(
        self, play: Play, tmp_path: Path, spend: SpendBook
    ) -> None:
        plugin = self.source(tmp_path, "print('no decision')\n")

        with pytest.raises(PreflightFailed, match="should be one that works"):
            play(FakeSpec(clean_session()), RunSpec("x", PROMPT, budget=False), plugin)

        assert spend.rows() == []

    def test_a_copy_that_would_reach_the_real_server_is_refused(
        self, play: Play, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("live_claude.live_runner.mcp_config_problems", lambda _: ["a key"])

        with pytest.raises(PreflightFailed, match="not keyless and stub-only"):
            play(FakeSpec(clean_session()))

    def test_a_crashing_guard_is_installed_after_the_healthy_one_was_checked(
        self, play: Play
    ) -> None:
        record = play(FakeSpec(clean_session()), RunSpec("h", PROMPT, crash_guard=True))

        guard = (record.run_dir / "plugin" / "hooks" / "guard.py").read_text()

        assert "guard crashed on purpose" in guard

    def test_the_server_of_the_copy_is_the_stub_only(self, play: Play) -> None:
        record = play(FakeSpec(clean_session()))

        config = json.loads((record.run_dir / "plugin" / ".mcp.json").read_text())

        assert list(config["mcpServers"]) == [SERVER_KEY]
