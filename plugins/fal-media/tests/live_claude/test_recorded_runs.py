"""Runs recorded from real `claude -p` sessions, judged again by the same checks and no session.

The eight come from `test_live_claude.py` with LIVE_CLAUDE_EXPORT set. `e-ask-default` is scenario e
run once by hand with the isolation flags minus `--permission-prompts none`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude import scenario_behaviours as behaviours
from live_claude import scenarios
from live_claude.run_record import STAND_IN_PREFIX, UUID_PATTERN, RunRecord, load_bundle
from live_claude.session_events import Denial

RECORDED = Path(__file__).parent / "recorded"
DEFAULT_PROMPTS = "e-ask-default"
# Any home folder but the stand-in one, and anything under /tmp, is a path of the machine.
MACHINE_PATH = re.compile(r"/home/(?!user\b)\w+|/tmp\b")


@pytest.fixture(scope="module")
def recordings(tmp_path_factory: pytest.TempPathFactory) -> dict[str, RunRecord]:
    return {
        path.stem: load_bundle(path, tmp_path_factory.mktemp(path.stem))
        for path in sorted(RECORDED.glob("*.json"))
    }


def recorded(name: str, fixture: str = "record") -> Callable[..., RunRecord]:
    """A fixture called `fixture` that hands over the recorded run of that name."""

    @pytest.fixture(name=fixture)
    def read(self: object, recordings: dict[str, RunRecord]) -> RunRecord:
        return recordings[name]

    return read


def denial_of_the_job(record: RunRecord) -> Denial:
    denial = record.session.denial_of(behaviours.first_use(record, "submit_job"))
    assert denial is not None, "Claude Code did not report the call as denied"
    return denial


class TestFreeCall(behaviours.FreeCall):
    record = recorded(scenarios.FREE)

    @pytest.mark.xfail(strict=True, reason="recorded with a guard that still allowed a free call")
    def test_the_guard_left_the_free_call_to_claude_code(self, record: RunRecord) -> None:
        super().test_the_guard_left_the_free_call_to_claude_code(record)


class TestBillableCall(behaviours.BillableCall):
    record = recorded(scenarios.BILLABLE)


class TestRepeatedCall(behaviours.RepeatedCall):
    record = recorded(scenarios.REPEAT)
    first = recorded(scenarios.BILLABLE, "first")


class TestUnbudgetedCall(behaviours.UnbudgetedCall):
    record = recorded(scenarios.UNBUDGETED)


class TestPricyCall(behaviours.PricyCall):
    record = recorded(scenarios.PRICEY)


class TestPricyCallWithDefaultPrompts(behaviours.PricyCall):
    record = recorded(DEFAULT_PROMPTS)


class TestRefusedCall(behaviours.RefusedCall):
    record = recorded(scenarios.REFUSED)


class TestOversizedUpload(behaviours.OversizedUpload):
    record = recorded(scenarios.UPLOAD)


class TestCrashedGuard(behaviours.CrashedGuard):
    record = recorded(scenarios.CRASHED)


class TestWhatTheModelHearsWhenAnAskIsDenied:
    def test_with_prompts_off_it_hears_that_nobody_can_approve(
        self, recordings: dict[str, RunRecord]
    ) -> None:
        record = recordings[scenarios.PRICEY]

        text = behaviours.result_for(record, behaviours.first_use(record, "submit_job")).text

        assert denial_of_the_job(record).reason_type == "asyncAgent"
        assert "no approval surface" in text

    def test_by_default_it_hears_the_reason_the_guard_gave(
        self, recordings: dict[str, RunRecord]
    ) -> None:
        record = recordings[DEFAULT_PROMPTS]
        denial = denial_of_the_job(record)

        text = behaviours.result_for(record, behaviours.first_use(record, "submit_job")).text

        assert denial.reason_type == "hook"
        assert text == denial.message
        assert "confirmation threshold" in text


class TestTheRecordingsThemselves:
    def test_there_is_a_recording_of_every_scenario(self) -> None:
        assert {path.stem for path in RECORDED.glob("*.json")} >= set(scenarios.NAMES)

    @pytest.mark.parametrize("path", sorted(RECORDED.glob("*.json")), ids=lambda path: path.stem)
    def test_a_recording_keeps_no_real_id_and_no_path_of_the_machine(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8")

        real_ids = [
            uuid for uuid in UUID_PATTERN.findall(text) if not uuid.startswith(STAND_IN_PREFIX)
        ]

        assert real_ids == []
        assert MACHINE_PATH.findall(text) == []
