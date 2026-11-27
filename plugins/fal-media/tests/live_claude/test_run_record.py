"""A record gives the facts of a run, and a run folder or a stored fixture gives back the same."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from live_claude import record_samples as samples
from live_claude import scenario_behaviours as behaviours
from live_claude import scenarios
from live_claude.run_record import (
    STAND_IN_PREFIX,
    UUID_PATTERN,
    RunRecord,
    bundle_of,
    load_bundle,
    load_run,
    save_bundle,
    write_bundle,
)
from live_claude.stream_samples import ACCOUNT_FIELDS, SESSION_ID

# What the init event says of the user; none of it may reach a file that is kept.
ACCOUNT_VALUES = (
    str(ACCOUNT_FIELDS["session_id"]),
    str(ACCOUNT_FIELDS["cwd"]),
    str(ACCOUNT_FIELDS["uuid"]),
    "someone@example.com",
    "/home/someone/.claude/memory",
)
ANOTHER_ID = "5b5b5b5b-1111-4222-8333-444444444444"


def record_of(name: str, folder: Path) -> RunRecord:
    return samples.sample(name).record(folder)


def stored_and_loaded(record: RunRecord, folder: Path) -> RunRecord:
    """The record after a round trip through the files of a bundle."""
    write_bundle(bundle_of(record), folder)
    return load_run(folder)


class TestViews:
    def test_rows_and_kinds_follow_the_ledger(self, tmp_path: Path) -> None:
        record = record_of(scenarios.PRICEY, tmp_path)

        assert record.kinds() == ["budget", "reserved"]
        assert [row.kind for row in record.rows("reserved")] == ["reserved"]
        assert record.rows("pending") == []

    def test_denied_rules_are_the_rule_of_each_refusal(self, tmp_path: Path) -> None:
        assert record_of(scenarios.REPEAT, tmp_path).denied_rules() == ["duplicate_in_flight"]

    @pytest.mark.parametrize(
        ("name", "tools"),
        [
            (scenarios.BILLABLE, ["submit_job"]),
            (scenarios.UNBUDGETED, []),
            (scenarios.FREE, ["search_models"]),
        ],
    )
    def test_the_stub_tools_are_its_calls_and_not_its_handshake(
        self, name: str, tools: list[str], tmp_path: Path
    ) -> None:
        assert record_of(name, tmp_path).stub_tools() == tools

    def test_uses_and_results_are_those_of_the_session(self, tmp_path: Path) -> None:
        record = record_of(scenarios.FREE, tmp_path)

        assert len(record.uses("search_models")) == 1
        assert record.uses("submit_job") == []
        assert record.result_of("search_models") is not None
        assert record.result_of("submit_job") is None

    def test_the_decisions_are_what_the_guard_printed_to_claude_code(self, tmp_path: Path) -> None:
        assert record_of(scenarios.PRICEY, tmp_path).pre_decisions("submit_job") == ["ask"]

    def test_a_session_without_a_result_event_cost_nothing(self, tmp_path: Path) -> None:
        sample = samples.sample(scenarios.FREE)
        cut = replace(sample, facts=replace(sample.facts, events=sample.facts.events[:-1]))

        assert cut.record(tmp_path).cost_usd == 0.0


class TestSummary:
    def test_it_says_what_was_asked_and_how_it_went(self, tmp_path: Path) -> None:
        summary = record_of(scenarios.REFUSED, tmp_path).summary("HEAD")

        assert summary["name"] == scenarios.REFUSED
        assert summary["prompt"] == scenarios.refused_call().prompt
        assert summary["failures"] == {"submit_job": "policy"}
        assert (summary["ref"], summary["head"], summary["backend"]) == ("HEAD", "1234abc", "haiku")
        assert summary["ledger_kinds"] == ["budget", "reserved", "refused"]
        assert summary["stub_tools"] == ["submit_job"]

    def test_the_settings_of_a_run_are_kept(self, tmp_path: Path) -> None:
        assert record_of(scenarios.UNBUDGETED, tmp_path / "a").summary()["budget"] is False
        assert record_of(scenarios.CRASHED, tmp_path / "b").summary()["crash_guard"] is True

    def test_it_holds_no_account_field_and_can_be_written_as_json(self, tmp_path: Path) -> None:
        text = json.dumps(record_of(scenarios.FREE, tmp_path).summary())

        assert not [value for value in ACCOUNT_VALUES if value in text]


class TestLoadingARunFolder:
    @pytest.mark.parametrize("name", scenarios.NAMES)
    def test_a_run_is_judged_the_same_after_it_is_stored_and_loaded(
        self, name: str, tmp_path: Path
    ) -> None:
        loaded = stored_and_loaded(record_of(name, tmp_path / "a"), tmp_path / "b")
        first = stored_and_loaded(record_of(scenarios.BILLABLE, tmp_path / "c"), tmp_path / "d")

        assert behaviours.failing_checks(name, loaded, first) == []

    def test_the_facts_survive_the_round_trip(self, tmp_path: Path) -> None:
        record = record_of(scenarios.REFUSED, tmp_path / "a")

        loaded = stored_and_loaded(record, tmp_path / "b")

        assert loaded.kinds() == record.kinds()
        assert loaded.stub_tools() == record.stub_tools()
        assert loaded.hook_log == record.hook_log
        assert loaded.cost_usd == record.cost_usd
        assert loaded.session.hooks == record.session.hooks
        assert loaded.session.init == record.session.init
        assert (loaded.spec.name, loaded.spec.failures) == (
            scenarios.REFUSED,
            {"submit_job": "policy"},
        )
        assert (loaded.head, loaded.driven.exit_code) == ("1234abc", 0)

    def test_a_home_outside_the_run_folder_is_read_where_it_is(self, tmp_path: Path) -> None:
        record = record_of(scenarios.BILLABLE, tmp_path / "a")
        run_dir = tmp_path / "b"
        write_bundle(bundle_of(record), run_dir)
        summary = json.loads((run_dir / "run.json").read_text())
        summary["home"] = str(record.home)
        (run_dir / "run.json").write_text(json.dumps(summary))
        (run_dir / "home" / "ledger.jsonl").unlink()

        assert load_run(run_dir).kinds() == ["budget", "reserved", "pending"]

    def test_a_folder_without_a_summary_is_not_a_finished_run(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="not a finished run"):
            load_run(tmp_path)

    def test_a_summary_with_an_unknown_backend_is_refused(self, tmp_path: Path) -> None:
        write_bundle(bundle_of(record_of(scenarios.FREE, tmp_path / "a")), tmp_path / "b")
        summary = json.loads((tmp_path / "b" / "run.json").read_text())
        summary["backend"] = "gpt"
        (tmp_path / "b" / "run.json").write_text(json.dumps(summary))

        with pytest.raises(ValueError, match="backend must be one of haiku, scripted"):
            load_run(tmp_path / "b")

    def test_a_summary_without_a_name_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "run.json").write_text('{"backend": "haiku"}')

        with pytest.raises(ValueError, match="no 'name'"):
            load_run(tmp_path)

    def test_a_run_that_left_no_files_but_its_summary_loads_as_an_empty_one(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "run.json").write_text('{"name": "x", "backend": "haiku"}')

        record = load_run(tmp_path)

        assert (record.kinds(), record.stub_tools(), record.hook_log) == ([], [], "")
        assert record.session.init is None


class TestBundles:
    def test_a_mask_replaces_a_path_in_every_file(self, tmp_path: Path) -> None:
        record = record_of(scenarios.BILLABLE, tmp_path)

        files = bundle_of(record, {samples.WORK: "/masked"})

        assert samples.WORK in record.ledger_text
        assert not [name for name, text in files.items() if samples.WORK in text]
        assert "/masked" in files["home/ledger.jsonl"]

    def test_a_file_with_nothing_in_it_is_left_out(self, tmp_path: Path) -> None:
        files = bundle_of(record_of(scenarios.CRASHED, tmp_path))

        assert "home/hook.log" not in files
        assert "api.jsonl" not in files
        assert {"run.json", "events.jsonl", "stub.jsonl", "home/ledger.jsonl"} <= set(files)

    def test_the_summary_in_a_bundle_points_at_the_home_inside_it(self, tmp_path: Path) -> None:
        files = bundle_of(record_of(scenarios.FREE, tmp_path))

        assert json.loads(files["run.json"])["home"] == "home"

    @pytest.mark.parametrize("name", ["/etc/passwd", "../outside", "a/../../outside"])
    def test_a_file_outside_the_run_folder_is_refused(self, name: str, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="inside the run folder"):
            write_bundle({name: "x"}, tmp_path / "run")

        assert not (tmp_path / "outside").exists()

    def test_a_fixture_file_gives_back_the_record_it_was_made_from(self, tmp_path: Path) -> None:
        record = record_of(scenarios.PRICEY, tmp_path / "a")
        fixture = tmp_path / "fixtures" / "pricey.json"

        save_bundle(bundle_of(record), fixture)
        loaded = load_bundle(fixture, tmp_path / "b")

        assert (loaded.kinds(), loaded.pre_decisions("submit_job")) == (record.kinds(), ["ask"])

    @pytest.mark.parametrize(
        "document", ["[]", '{"files": []}', '{"files": {"run.json": 3}}', '{"other": {}}']
    )
    def test_a_fixture_that_is_not_a_bundle_is_refused(self, document: str, tmp_path: Path) -> None:
        fixture = tmp_path / "bad.json"
        fixture.write_text(document)

        with pytest.raises(ValueError, match="must hold"):
            load_bundle(fixture, tmp_path / "run")


class TestAnonymisedBundles:
    def test_the_id_of_the_session_is_in_no_file_of_a_bundle(self, tmp_path: Path) -> None:
        record = record_of(scenarios.BILLABLE, tmp_path)

        files = bundle_of(record)

        assert SESSION_ID in record.ledger_text
        assert not [name for name, text in files.items() if SESSION_ID in text]

    def test_every_uuid_left_in_a_bundle_is_a_stand_in(self, tmp_path: Path) -> None:
        files = bundle_of(record_of(scenarios.BILLABLE, tmp_path))

        found = {uuid for text in files.values() for uuid in UUID_PATTERN.findall(text)}

        assert found
        assert all(uuid.startswith(STAND_IN_PREFIX) for uuid in found)

    def test_the_ledger_and_the_events_still_name_the_same_session(self, tmp_path: Path) -> None:
        files = bundle_of(record_of(scenarios.BILLABLE, tmp_path))

        in_ledger = {
            json.loads(line).get("session") for line in files["home/ledger.jsonl"].splitlines()
        }
        in_events = {
            json.loads(line).get("session_id") for line in files["events.jsonl"].splitlines()
        }

        assert (in_ledger & in_events) - {None}

    def test_one_id_gets_one_stand_in_and_two_ids_get_two(self, tmp_path: Path) -> None:
        log = f"{ANOTHER_ID} {SESSION_ID} {ANOTHER_ID}\n"
        record = replace(record_of(scenarios.FREE, tmp_path), hook_log=log)

        first, second, third = bundle_of(record)["home/hook.log"].split()

        assert first == third != second
        assert UUID_PATTERN.fullmatch(first)
        assert UUID_PATTERN.fullmatch(second)

    def test_the_ids_of_tool_calls_are_kept_because_the_checks_match_them(
        self, tmp_path: Path
    ) -> None:
        files = bundle_of(record_of(scenarios.BILLABLE, tmp_path))

        assert samples.FIRST in files["home/ledger.jsonl"]
        assert samples.FIRST in files["events.jsonl"]
