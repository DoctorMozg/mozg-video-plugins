"""The checks of every scenario pass on a run that behaved and fail on one that did not."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from live_claude import record_samples as samples
from live_claude import scenario_behaviours as behaviours
from live_claude import scenarios
from live_claude.record_samples import Facts, Sample
from live_claude.run_record import RunRecord
from live_claude.session_events import Json
from live_claude.stream_samples import PREFIX, STUB_TOOLS, decision_output, hook_event, init_event

Mutation = Callable[[Sample], Sample]


def replay_of(scenario: str, fixture: str = "record") -> Callable[[object, Path], RunRecord]:
    """A fixture that gives the run of a scenario as it should look."""

    @pytest.fixture(name=fixture)
    def replayed(self: object, tmp_path: Path) -> RunRecord:
        return samples.sample(scenario).record(tmp_path / scenario)

    return replayed


class TestFreeCall(behaviours.FreeCall):
    record = replay_of(scenarios.FREE)


class TestBillableCall(behaviours.BillableCall):
    record = replay_of(scenarios.BILLABLE)


class TestRepeatedCall(behaviours.RepeatedCall):
    record = replay_of(scenarios.REPEAT)
    first = replay_of(scenarios.BILLABLE, "first")


class TestUnbudgetedCall(behaviours.UnbudgetedCall):
    record = replay_of(scenarios.UNBUDGETED)


class TestPricyCall(behaviours.PricyCall):
    record = replay_of(scenarios.PRICEY)


class TestRefusedCall(behaviours.RefusedCall):
    record = replay_of(scenarios.REFUSED)


class TestOversizedUpload(behaviours.OversizedUpload):
    record = replay_of(scenarios.UPLOAD)


class TestCrashedGuard(behaviours.CrashedGuard):
    record = replay_of(scenarios.CRASHED)


def failing_checks(name: str, sample: Sample, folder: Path) -> list[str]:
    """The names of the checks of a scenario that a run does not pass."""
    record = sample.record(folder / "judged")
    first = samples.sample(scenarios.BILLABLE).record(folder / "first")
    return behaviours.failing_checks(name, record, first)


def edited(sample: Sample, change: Callable[[Facts], Facts]) -> Sample:
    return replace(sample, facts=change(sample.facts))


def ledger_rows(facts: Facts) -> list[Json]:
    return [json.loads(row) for row in facts.ledger]


def encoded(rows: list[Json]) -> tuple[str, ...]:
    return tuple(json.dumps(row, separators=(",", ":")) for row in rows)


def without_rows(kind: str) -> Mutation:
    def mutate(sample: Sample) -> Sample:
        kept = [row for row in ledger_rows(sample.facts) if row["kind"] != kind]
        return edited(sample, lambda facts: replace(facts, ledger=encoded(kept)))

    return mutate


def with_row(row: str) -> Mutation:
    return lambda sample: edited(sample, lambda f: replace(f, ledger=(*f.ledger, row)))


def with_field(kind: str, **changes: object) -> Mutation:
    def mutate(sample: Sample) -> Sample:
        rows = ledger_rows(sample.facts)
        for row in rows:
            if row["kind"] == kind:
                row.update(changes)
        return edited(sample, lambda facts: replace(facts, ledger=encoded(rows)))

    return mutate


def without_stub_calls(sample: Sample) -> Sample:
    kept = tuple(call for call in sample.facts.stub if call.get("method") != "tools/call")
    return edited(sample, lambda facts: replace(facts, stub=kept))


def with_stub_call(tool: str) -> Mutation:
    call = samples.stub_call(tool, {"query": "x"})
    return lambda sample: edited(sample, lambda f: replace(f, stub=(*f.stub, call)))


def without_hooks(event: str) -> Mutation:
    def mutate(sample: Sample) -> Sample:
        kept = tuple(e for e in sample.facts.events if e.get("hook_event") != event)
        return edited(sample, lambda facts: replace(facts, events=kept))

    return mutate


def with_answer(tool: str, decision: str) -> Mutation:
    """The guard answers `decision` instead of what it answered."""

    def mutate(sample: Sample) -> Sample:
        events = tuple(
            hook_event("PreToolUse", tool, decision_output(decision))
            if e.get("hook_name") == f"PreToolUse:{PREFIX}{tool}"
            else e
            for e in sample.facts.events
        )
        return edited(sample, lambda facts: replace(facts, events=events))

    return mutate


def with_pre_hook_exit(tool: str, exit_code: int, outcome: str) -> Mutation:
    def mutate(sample: Sample) -> Sample:
        events = tuple(
            hook_event("PreToolUse", tool, "", exit_code=exit_code, outcome=outcome)
            if e.get("hook_name") == f"PreToolUse:{PREFIX}{tool}"
            else e
            for e in sample.facts.events
        )
        return edited(sample, lambda facts: replace(facts, events=events))

    return mutate


def edit_events(sample: Sample, edit: Callable[[Json], None]) -> Sample:
    """The sample with every event changed in place by `edit`, on copies of them."""
    events = tuple(json.loads(json.dumps(event)) for event in sample.facts.events)
    for event in events:
        edit(event)
    return edited(sample, lambda facts: replace(facts, events=events))


def blocks_of(event: Json) -> list[Json]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def without_error_flags(sample: Sample) -> Sample:
    def edit(event: Json) -> None:
        for block in blocks_of(event):
            block.pop("is_error", None)

    return edit_events(sample, edit)


def with_other_arguments(sample: Sample) -> Sample:
    def edit(event: Json) -> None:
        for block in blocks_of(event):
            if block.get("type") == "tool_use":
                block["input"] = {"endpoint_id": "other"}

    return edit_events(sample, edit)


def without_refusal_list(sample: Sample) -> Sample:
    def edit(event: Json) -> None:
        if event.get("type") == "result":
            event["permission_denials"] = []

    return edit_events(sample, edit)


def with_other_stub_arguments(sample: Sample) -> Sample:
    calls = tuple(
        {**call, "arguments": {"other": 1}} if call.get("method") == "tools/call" else call
        for call in sample.facts.stub
    )
    return edited(sample, lambda facts: replace(facts, stub=calls))


def without_events(subtype: str) -> Mutation:
    def mutate(sample: Sample) -> Sample:
        kept = tuple(e for e in sample.facts.events if e.get("subtype") != subtype)
        return edited(sample, lambda facts: replace(facts, events=kept))

    return mutate


def with_log(extra: str) -> Mutation:
    return lambda sample: edited(sample, lambda f: replace(f, hook_log=f.hook_log + extra))


def without_log(sample: Sample) -> Sample:
    return edited(sample, lambda facts: replace(facts, hook_log=""))


def with_foreign_tool(sample: Sample) -> Sample:
    init = init_event(tools=(*STUB_TOOLS, "Bash"))
    return edited(sample, lambda f: replace(f, events=(init, *f.events[1:])))


SOME_ROW = samples.reserved_row(samples.SECOND, 1.0, "other")

# (scenario, what went wrong, how to make the good run go wrong, a check that must notice)
BAD_RUNS: list[tuple[str, str, Mutation, str]] = [
    (
        scenarios.REPEAT,
        "another call",
        with_other_arguments,
        "test_the_model_repeated_the_first_call_exactly",
    ),
    (
        scenarios.REPEAT,
        "no error",
        without_error_flags,
        "test_the_model_was_answered_with_errors",
    ),
    (
        scenarios.UNBUDGETED,
        "no error",
        without_error_flags,
        "test_the_model_was_answered_with_an_error",
    ),
    (
        scenarios.UPLOAD,
        "no size",
        with_field("denied", message="too big"),
        "test_the_refusal_names_the_size_that_was_over_the_limit",
    ),
    (
        scenarios.REFUSED,
        "other arguments",
        with_other_stub_arguments,
        "test_the_stub_was_called_once_with_the_arguments_the_model_gave",
    ),
    (
        scenarios.CRASHED,
        "not listed",
        without_refusal_list,
        "test_the_blocked_call_is_among_the_refused_ones",
    ),
    (
        scenarios.FREE,
        "asked",
        with_answer("search_models", "allow"),
        "test_the_guard_left_the_free_call_to_claude_code",
    ),
    (scenarios.FREE, "booked", with_row(SOME_ROW), "test_nothing_was_booked"),
    (scenarios.FREE, "no log", without_log, "test_the_guard_left_the_free_call_to_claude_code"),
    (scenarios.FREE, "foreign", with_foreign_tool, "test_only_the_stub_was_reachable"),
    (
        scenarios.FREE,
        "no guard",
        without_hooks("PreToolUse"),
        "test_claude_code_ran_the_guard_before_every_call",
    ),
    (
        scenarios.BILLABLE,
        "no job",
        without_rows("pending"),
        "test_the_post_hook_recorded_the_job_the_stub_queued",
    ),
    (
        scenarios.BILLABLE,
        "asked",
        with_field("reserved", asked=True),
        "test_the_guard_reserved_money_for_the_call_and_let_it_through",
    ),
    (
        scenarios.BILLABLE,
        "dear",
        with_field("reserved", usd_reserved=9.0),
        "test_the_guard_reserved_money_for_the_call_and_let_it_through",
    ),
    (
        scenarios.BILLABLE,
        "no stub",
        without_stub_calls,
        "test_the_stub_got_the_arguments_the_model_gave",
    ),
    (
        scenarios.BILLABLE,
        "other call",
        with_field("reserved", tool_use_id="toolu_zz"),
        "test_the_guard_reserved_money_for_the_call_and_let_it_through",
    ),
    (
        scenarios.BILLABLE,
        "other job",
        with_field("pending", request_id="elsewhere"),
        "test_the_post_hook_recorded_the_job_the_stub_queued",
    ),
    (
        scenarios.BILLABLE,
        "extra row",
        with_row(SOME_ROW),
        "test_the_ledger_holds_the_budget_the_reservation_and_the_job_and_no_more",
    ),
    (
        scenarios.REPEAT,
        "other rule",
        with_field("denied", rule="no_budget"),
        "test_the_guard_refused_the_repeat_as_still_in_flight",
    ),
    (
        scenarios.REPEAT,
        "second hold",
        with_row(SOME_ROW),
        "test_the_repeat_booked_no_second_reservation_and_never_reached_the_stub",
    ),
    (
        scenarios.REPEAT,
        "reached stub",
        with_stub_call("submit_job"),
        "test_the_repeat_booked_no_second_reservation_and_never_reached_the_stub",
    ),
    (
        scenarios.REPEAT,
        "allowed",
        with_answer("submit_job", "allow"),
        "test_the_guard_refused_the_repeat_as_still_in_flight",
    ),
    (
        scenarios.UNBUDGETED,
        "reserved",
        with_row(SOME_ROW),
        "test_nothing_was_booked_and_nothing_reached_the_stub",
    ),
    (
        scenarios.UNBUDGETED,
        "reached stub",
        with_stub_call("submit_job"),
        "test_nothing_was_booked_and_nothing_reached_the_stub",
    ),
    (
        scenarios.UNBUDGETED,
        "other rule",
        with_field("denied", rule="cap_total"),
        "test_the_guard_refused_the_call_for_want_of_a_budget",
    ),
    (
        scenarios.PRICEY,
        "allowed",
        with_answer("submit_job", "allow"),
        "test_the_guard_asked_and_claude_code_found_no_one_to_answer",
    ),
    (
        scenarios.PRICEY,
        "no denial",
        without_events("permission_denied"),
        "test_the_guard_asked_and_claude_code_found_no_one_to_answer",
    ),
    (
        scenarios.PRICEY,
        "released",
        with_field("reserved", asked=False),
        "test_the_amount_stays_held_after_the_question_went_unanswered",
    ),
    (scenarios.PRICEY, "ran", with_stub_call("submit_job"), "test_the_call_never_ran"),
    (
        scenarios.REFUSED,
        "no failure hook",
        without_hooks("PostToolUseFailure"),
        "test_the_failure_hook_ran_and_the_success_hook_did_not",
    ),
    (
        scenarios.REFUSED,
        "no refusal",
        without_rows("refused"),
        "test_the_ledger_holds_the_refusal_of_that_call",
    ),
    (
        scenarios.REFUSED,
        "other phase",
        with_field("refused", phase="result"),
        "test_the_ledger_holds_the_refusal_of_that_call",
    ),
    (
        scenarios.UPLOAD,
        "reached stub",
        with_stub_call("upload_file"),
        "test_the_body_reached_neither_the_stub_nor_the_ledger_nor_the_log",
    ),
    (
        scenarios.UPLOAD,
        "body logged",
        with_log("A" * 300),
        "test_the_body_reached_neither_the_stub_nor_the_ledger_nor_the_log",
    ),
    (
        scenarios.UPLOAD,
        "allowed",
        with_answer("upload_file", "allow"),
        "test_the_guard_refused_the_inline_body",
    ),
    (
        scenarios.CRASHED,
        "guard ran",
        with_pre_hook_exit("submit_job", 0, "success"),
        "test_claude_code_blocked_the_call_because_the_guard_failed",
    ),
    (
        scenarios.CRASHED,
        "reached stub",
        with_stub_call("submit_job"),
        "test_nothing_reached_the_stub_and_nothing_was_booked",
    ),
    (
        scenarios.CRASHED,
        "booked",
        with_row(SOME_ROW),
        "test_nothing_reached_the_stub_and_nothing_was_booked",
    ),
]


class TestTheChecksThemselves:
    @pytest.mark.parametrize("name", scenarios.NAMES)
    def test_a_run_that_behaved_passes_every_check_of_its_scenario(
        self, name: str, tmp_path: Path
    ) -> None:
        assert failing_checks(name, samples.sample(name), tmp_path) == []

    @pytest.mark.parametrize(
        ("name", "fault", "mutate", "noticed_by"),
        BAD_RUNS,
        ids=[f"{name}-{fault}" for name, fault, _, _ in BAD_RUNS],
    )
    def test_a_run_that_went_wrong_fails_the_check_that_is_about_it(
        self, name: str, fault: str, mutate: Mutation, noticed_by: str, tmp_path: Path
    ) -> None:
        assert noticed_by in failing_checks(name, mutate(samples.sample(name)), tmp_path)

    def test_every_scenario_has_a_class_of_checks_and_a_well_behaved_run(self) -> None:
        assert set(behaviours.GROUPS) == set(samples.SAMPLES) == set(scenarios.NAMES)

    def test_every_check_of_a_scenario_is_noticed_by_some_bad_run(self) -> None:
        noticed = {check for *_, check in BAD_RUNS}
        shared = set(behaviours.checks_of(behaviours.Common))
        own = {
            check for group in behaviours.GROUPS.values() for check in behaviours.checks_of(group)
        } - shared
        assert sorted(own - noticed) == []

    def test_the_prompt_leak_check_fails_while_the_prompt_is_in_the_ledger(
        self, tmp_path: Path
    ) -> None:
        record = samples.sample(scenarios.REFUSED).record(tmp_path)
        with pytest.raises(AssertionError):
            behaviours.RefusedCall().test_the_prompt_stays_out_of_the_ledger(record)

    def test_the_prompt_leak_check_passes_once_the_ledger_is_clean(self, tmp_path: Path) -> None:
        clean = replace(
            samples.sample(scenarios.REFUSED),
            facts=replace(samples.sample(scenarios.REFUSED).facts, ledger=(samples.budget_row(),)),
        )

        behaviours.RefusedCall().test_the_prompt_stays_out_of_the_ledger(clean.record(tmp_path))
