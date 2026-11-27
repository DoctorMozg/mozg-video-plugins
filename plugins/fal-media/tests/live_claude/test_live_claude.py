"""Real `claude -p` sessions against the stub: Claude Code itself calls the hooks of the plugin.

Select with `-m live_claude`: needs a logged-in `claude`, makes eight haiku sessions for cents.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude import scenario_behaviours as behaviours
from live_claude import scenarios
from live_claude.claude_process import real_home
from live_claude.live_runner import LiveRunner, RunnerConfig
from live_claude.live_suite import LiveSuite
from live_claude.plugin_copy import THIS_PLUGIN
from live_claude.run_record import RunRecord
from live_claude.spend_book import SpendBook

pytestmark = pytest.mark.live_claude

# Where the runs and the spend book go; without them a temporary folder holds the runs.
RUNS_ENV = "LIVE_CLAUDE_RUNS"
SPEND_ENV = "LIVE_CLAUDE_SPEND"
# A folder that gets each run as one fixture file, for the offline replays.
EXPORT_ENV = "LIVE_CLAUDE_EXPORT"


@pytest.fixture(scope="module")
def suite(tmp_path_factory: pytest.TempPathFactory) -> LiveSuite:
    claude = shutil.which("claude")
    if claude is None:
        pytest.skip("the claude CLI is not on PATH")
    runs = Path(os.environ.get(RUNS_ENV) or tmp_path_factory.mktemp("live_claude_runs"))
    spend = SpendBook(Path(os.environ.get(SPEND_ENV) or runs / "spend.jsonl"))
    export = Path(os.environ[EXPORT_ENV]) if EXPORT_ENV in os.environ else None
    # The code of the commit is what the sessions run, not the work in progress beside it.
    config = RunnerConfig(THIS_PLUGIN, runs, Path(claude), ref="HEAD")
    masks = {str(runs): "/runs", str(real_home()): "/home/user"}
    return LiveSuite(LiveRunner(config, spend), export, masks)


@pytest.fixture(scope="module")
def free_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.free_call())


@pytest.fixture(scope="module")
def billable_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.billable_call())


@pytest.fixture(scope="module")
def repeated_run(suite: LiveSuite, billable_run: RunRecord) -> RunRecord:
    return suite.run(scenarios.repeated_call(billable_run.home))


@pytest.fixture(scope="module")
def unbudgeted_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.unbudgeted_call())


@pytest.fixture(scope="module")
def pricey_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.pricey_call())


@pytest.fixture(scope="module")
def refused_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.refused_call())


@pytest.fixture(scope="module")
def upload_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.oversized_upload())


@pytest.fixture(scope="module")
def crashed_run(suite: LiveSuite) -> RunRecord:
    return suite.run(scenarios.crashed_guard_call())


def run_of(fixture: str, name: str = "record") -> Callable[..., RunRecord]:
    """A fixture named `name` that hands over the record of a module-scoped run."""

    @pytest.fixture(name=name)
    def handed_over(self: object, request: pytest.FixtureRequest) -> RunRecord:
        record: RunRecord = request.getfixturevalue(fixture)
        return record

    return handed_over


class TestFreeCall(behaviours.FreeCall):
    record = run_of("free_run")


class TestBillableCall(behaviours.BillableCall):
    record = run_of("billable_run")


class TestRepeatedCall(behaviours.RepeatedCall):
    record = run_of("repeated_run")
    first = run_of("billable_run", "first")


class TestUnbudgetedCall(behaviours.UnbudgetedCall):
    record = run_of("unbudgeted_run")


class TestPricyCall(behaviours.PricyCall):
    record = run_of("pricey_run")


class TestRefusedCall(behaviours.RefusedCall):
    record = run_of("refused_run")


class TestOversizedUpload(behaviours.OversizedUpload):
    record = run_of("upload_run")


class TestCrashedGuard(behaviours.CrashedGuard):
    record = run_of("crashed_run")
