"""`falkit plan candidates`: the user's count of candidate takes, kept for one plan file."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fal_ledger_docs import event, state_of
from fal_ledger_docs import rows_of as ledger_rows
from fal_plan_cli_docs import command as command  # the fixtures
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import run
from fal_plan_docs import MakeFile, clip_from, plan, plate, write_plan
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger
from falkit.ledger_entry import DEFAULT_CANDIDATES, Candidates
from falkit.ledger_events import Event
from falkit.ledger_state import CANDIDATES_TOPIC, LedgerState
from falkit.plan_candidates import CandidateCount, candidate_count
from falkit.plan_cli import PlanCommand

SHA = "a" * 64
OTHER_SHA = "b" * 64
KEYED = plan(plate(), clip_from("plate", key="opening"))


ROW: dict[str, object] = {"plan_id": "demo", "plan_sha256": SHA, "keys": ["shot"], "n": 3}


def candidates_row(n: int = 3, t: float = 1000.0, **changes: object) -> Event:
    return event("note", t, topic=CANDIDATES_TOPIC, **(ROW | {"n": n} | changes))


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def keyed_plan(make_file: MakeFile) -> Path:
    return write_plan(make_file, KEYED)


class TestTheRow:
    def test_the_state_keeps_it_by_plan_id(self) -> None:
        state = state_of(candidates_row(t=1000.0))

        assert state.candidates_of("demo") == Candidates("demo", SHA, ("shot",), 3, 1000.0)
        assert state.candidates_of("other") is None

    def test_the_latest_row_of_a_plan_replaces_the_earlier_one(self) -> None:
        state = state_of(candidates_row(3), candidates_row(1, t=2000.0, plan_sha256=OTHER_SHA))

        assert state.candidates_of("demo") == Candidates("demo", OTHER_SHA, ("shot",), 1, 2000.0)

    @pytest.mark.parametrize(
        "spoiled",
        [{"n": 4}, {"n": 0}, {"n": True}, {"n": 2.5}, {"plan_sha256": "abc"}, {"keys": []}],
    )
    def test_a_row_it_cannot_use_is_an_anomaly_and_sets_nothing(
        self, spoiled: dict[str, object]
    ) -> None:
        spoiled_row = event("note", 2000.0, topic=CANDIDATES_TOPIC, **(ROW | spoiled))

        state = state_of(candidates_row(2), spoiled_row)

        assert state.candidates_of("demo") == Candidates("demo", SHA, ("shot",), 2, 1000.0)
        assert state.anomalies[0].startswith("a candidates row cannot be used")

    def test_it_survives_the_record_of_the_state(self) -> None:
        state = state_of(candidates_row())

        again = LedgerState.from_record(json.loads(json.dumps(state.as_record())))

        assert again.candidates_of("demo") == state.candidates_of("demo")

    def test_a_merged_snapshot_takes_the_home_ledgers_own(self) -> None:
        own, other = state_of(candidates_row(3)), state_of(candidates_row(1, plan_id="else"))

        merged = LedgerState.merged([own, other])

        assert merged.candidates_of("demo") == own.candidates_of("demo")
        assert merged.candidates_of("else") is None


class TestTheCount:
    def test_without_a_row_each_key_request_gets_the_default(self) -> None:
        assert candidate_count(LedgerState(), "demo", SHA) == CandidateCount(DEFAULT_CANDIDATES)
        assert DEFAULT_CANDIDATES == 2

    def test_a_row_for_these_bytes_sets_it(self) -> None:
        state = state_of(candidates_row(1))

        assert candidate_count(state, "demo", SHA).n == 1

    def test_a_changed_plan_reads_no_candidates_row_and_the_default_holds(self) -> None:
        state = state_of(candidates_row(3))

        found = candidate_count(state, "demo", OTHER_SHA)

        assert found == CandidateCount(DEFAULT_CANDIDATES, void=state.candidates_of("demo"))

    def test_a_hash_that_is_no_sha256_is_refused(self) -> None:
        with pytest.raises(ValueError, match="plan_sha256"):
            candidate_count(LedgerState(), "demo", "plan.json")


class TestTheCommand:
    def test_it_writes_one_row_with_the_plan_its_hash_its_key_requests_and_n(
        self, command: PlanCommand, keyed_plan: Path, ledger: Ledger
    ) -> None:
        result = run(command, "candidates", str(keyed_plan), "--n", "3")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[0] == (
            f"candidates set: 3 takes of each key request of plan demo "
            f"(sha256 {sha_of(keyed_plan)[:12]}): shot"
        )
        row = ledger_rows(ledger.path)[-1]
        assert (row.kind, dict(row.fields)) == (
            "note",
            {
                "topic": CANDIDATES_TOPIC,
                "plan_id": "demo",
                "plan_sha256": sha_of(keyed_plan),
                "keys": ["shot"],
                "n": 3,
            },
        )

    def test_the_row_survives_a_reload_of_the_ledger(
        self, command: PlanCommand, keyed_plan: Path, fal_home: Path
    ) -> None:
        run(command, "candidates", str(keyed_plan), "--n", "1")

        state = Ledger(fal_home).snapshot()

        assert candidate_count(state, "demo", sha_of(keyed_plan)).n == 1

    def test_a_change_of_the_plan_file_voids_it(
        self, command: PlanCommand, keyed_plan: Path, ledger: Ledger
    ) -> None:
        run(command, "candidates", str(keyed_plan), "--n", "3")
        keyed_plan.write_text(json.dumps(KEYED, indent=2))

        found = candidate_count(ledger.snapshot(), "demo", sha_of(keyed_plan))

        assert (found.n, found.row) == (DEFAULT_CANDIDATES, None)
        assert found.void is not None
        assert found.void.n == 3

    def test_one_take_opts_out_and_a_second_row_says_what_it_replaces(
        self, command: PlanCommand, keyed_plan: Path
    ) -> None:
        run(command, "candidates", str(keyed_plan), "--n", "3")

        lines = run(command, "candidates", str(keyed_plan), "--n", "1").out.splitlines()

        assert lines[1:3] == [
            "no candidate is made, so no pick is offered",
            "replaces: 3 takes of each",
        ]

    def test_a_plan_with_no_key_request_is_refused_and_nothing_is_written(
        self, command: PlanCommand, make_file: MakeFile, ledger: Ledger
    ) -> None:
        unkeyed = write_plan(make_file, plan(plate(), clip_from("plate")))

        result = run(command, "candidates", str(unkeyed), "--n", "2")

        assert result.status == EXIT_REFUSED
        assert "plan demo has no key request" in result.err
        assert ledger_rows(ledger.path) == []

    @pytest.mark.parametrize("n", ["0", "4", "two"])
    def test_a_count_outside_one_to_three_is_a_usage_error(
        self, command: PlanCommand, keyed_plan: Path, n: str
    ) -> None:
        with pytest.raises(SystemExit):
            run(command, "candidates", str(keyed_plan), "--n", n)
