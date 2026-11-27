"""The suite starts each scenario once, saves the runs it is asked to, and stops at a bad one."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude.fake_claude import FakeSpec
from live_claude.live_runner import IsolationBreach, LiveRunner, SessionRejected
from live_claude.live_suite import LiveSuite, SuiteHalted
from live_claude.run_record import RunSpec, load_bundle
from live_claude.spend_book import SpendBook, SpendLimitReached
from live_claude.stream_samples import (
    SERVER,
    STUB_TOOLS,
    clean_session,
    init_event,
    lines_of,
    result_event,
)

SPEC = RunSpec("a-free", "do the thing")
OTHER = RunSpec("b-billable", "do the other thing")

Suite = Callable[..., LiveSuite]


@pytest.fixture
def suite_for(make_runner: Callable[..., LiveRunner]) -> Suite:
    def build(
        fake: FakeSpec, export: Path | None = None, masks: dict[str, str] | None = None
    ) -> LiveSuite:
        return LiveSuite(make_runner(fake), export, masks)

    return build


class TestRunning:
    def test_a_run_gives_its_record(self, suite_for: Suite) -> None:
        record = suite_for(FakeSpec(clean_session())).run(SPEC)

        assert (record.spec.name, record.cost_usd) == ("a-free", 0.004)

    def test_each_scenario_can_be_run_in_turn(self, suite_for: Suite, spend: SpendBook) -> None:
        suite = suite_for(FakeSpec(clean_session()))

        names = [suite.run(spec).spec.name for spec in (SPEC, OTHER)]

        assert (names, len(spend.rows())) == (["a-free", "b-billable"], 2)


class TestSaving:
    def test_a_run_is_saved_as_a_fixture_the_replays_can_load(
        self, suite_for: Suite, tmp_path: Path
    ) -> None:
        suite = suite_for(FakeSpec(clean_session()), export=tmp_path / "fixtures")

        record = suite.run(SPEC)
        replay = load_bundle(tmp_path / "fixtures" / "a-free.json", tmp_path / "replay")

        assert (replay.kinds(), replay.cost_usd) == (record.kinds(), record.cost_usd)
        assert replay.session.init == record.session.init

    def test_a_mask_keeps_the_folders_of_the_run_out_of_the_fixture(
        self, suite_for: Suite, runs_root: Path, tmp_path: Path
    ) -> None:
        fake = FakeSpec(clean_session(), show_context=True)
        suite = suite_for(fake, tmp_path / "fixtures", {str(runs_root): "/runs"})

        suite.run(SPEC)
        text = (tmp_path / "fixtures" / "a-free.json").read_text()

        assert str(runs_root) not in text
        assert "/runs/01-a-free/work" in text

    def test_nothing_is_saved_when_no_folder_is_given(
        self, suite_for: Suite, tmp_path: Path
    ) -> None:
        suite_for(FakeSpec(clean_session())).run(SPEC)

        assert not (tmp_path / "fixtures").exists()


class TestHalting:
    def test_a_foreign_tool_stops_the_suite_before_the_next_session(
        self, suite_for: Suite, spend: SpendBook
    ) -> None:
        stranger = lines_of(init_event(tools=(*STUB_TOOLS, "Bash")), result_event())
        suite = suite_for(FakeSpec(stranger, hold=30))

        with pytest.raises(IsolationBreach, match="Bash"):
            suite.run(SPEC)
        with pytest.raises(SuiteHalted, match=r"a-free: .*Bash"):
            suite.run(OTHER)

        assert len(spend.rows()) == 1

    def test_the_run_that_stopped_it_is_named_in_the_message(self, suite_for: Suite) -> None:
        stranger = lines_of(init_event(tools=(*STUB_TOOLS, "Bash")), result_event())
        suite = suite_for(FakeSpec(stranger, hold=30))
        with pytest.raises(IsolationBreach):
            suite.run(SPEC)

        with pytest.raises(SuiteHalted, match="b-billable was not started"):
            suite.run(OTHER)

    def test_a_session_whose_stub_was_not_up_yet_stops_it_too(
        self, suite_for: Suite, spend: SpendBook
    ) -> None:
        pending = lines_of(init_event(servers=((SERVER, "pending"),)))
        suite = suite_for(FakeSpec(pending, hold=30))

        with pytest.raises(SessionRejected, match="pending"):
            suite.run(SPEC)
        with pytest.raises(SuiteHalted):
            suite.run(OTHER)

        assert len(spend.rows()) == 1

    def test_a_run_over_its_budget_stops_it(self, suite_for: Suite, spend: SpendBook) -> None:
        suite = suite_for(FakeSpec(clean_session(cost=0.6)))

        with pytest.raises(SpendLimitReached):
            suite.run(SPEC)
        with pytest.raises(SuiteHalted):
            suite.run(OTHER)

        assert len(spend.rows()) == 1

    def test_a_copy_that_could_reach_fal_stops_it(
        self, suite_for: Suite, monkeypatch: pytest.MonkeyPatch, spend: SpendBook
    ) -> None:
        monkeypatch.setattr("live_claude.live_runner.mcp_config_problems", lambda _: ["a key"])
        suite = suite_for(FakeSpec(clean_session()))

        with pytest.raises(Exception, match="not keyless"):
            suite.run(SPEC)
        with pytest.raises(SuiteHalted):
            suite.run(OTHER)

        assert spend.rows() == []

    def test_a_damaged_ledger_does_not_stop_the_other_scenarios(
        self, suite_for: Suite, spend: SpendBook
    ) -> None:
        damaged = FakeSpec(clean_session(), ledger_lines=('{"v":1,"kind":"weird","t":1}',))
        suite = suite_for(damaged)

        with pytest.raises(ValueError, match="not a ledger event kind"):
            suite.run(SPEC)
        with pytest.raises(ValueError, match="not a ledger event kind"):
            suite.run(OTHER)

        assert len(spend.rows()) == 2
