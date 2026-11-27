"""The generation-ledger examples fit the contract's schema and keep the rules it cannot say."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

import pytest
from fal_contract_docs import (
    Json,
    as_list,
    as_object,
    contract_schema,
    document_property_paths,
    example_files,
    load_example,
    schema_errors,
    schema_property_paths,
)

CONTRACT = "generation-ledger"
EXAMPLES = example_files(CONTRACT)
PLANS = {
    str(plan["plan_id"]): plan
    for plan in (load_example(path) for path in example_files("generation-plan"))
}

# Charge rules of the guard: nothing before a result, then the worst case until the file is checked
# or the charge is settled; a cancelled job may still have run, a released one charges nothing.
NOT_CHARGED = {"reserved", "pending", "released"}
CHARGED_AT_WORST_CASE = {"completed", "fetched", "orphaned", "cancelled"}
NOT_ENDED = {"reserved", "pending", "completed"}
FILE_FREE = NOT_ENDED
DELIVERED = {"fetched", "verified"}
WITH_ERROR = {"refused", "failed", "orphaned"}
# No example take was given a vocal or a voice line to follow, and no example request has a person
# who speaks, so none can show an audio-follow or a speaker; the contract's schema tests hold them.
UNWRITTEN = {
    "entries[].files[].metrics.audio_follow",
    "entries[].files[].metrics.audio_follow.readable",
    "entries[].files[].metrics.audio_follow.peak",
    "entries[].files[].metrics.audio_follow.lag_s",
    "entries[].files[].metrics.speaker",
    "entries[].files[].metrics.speaker[].person",
    "entries[].files[].metrics.speaker[].readable",
    "entries[].files[].metrics.speaker[].similarity",
    "entries[].files[].metrics.speaker[].speech_s",
    "entries[].files[].metrics.speaker[].reference",
}


def stem(path: Path) -> str:
    return path.stem


def example_named(name: str) -> Json:
    return load_example(next(path for path in EXAMPLES if path.stem == name))


def entries_of(ledger: Json) -> list[Json]:
    return [as_object(item, "an entry") for item in as_list(ledger["entries"], "entries")]


def entry_named(ledger: Json, tool_use_id: str) -> Json:
    return next(entry for entry in entries_of(ledger) if entry["tool_use_id"] == tool_use_id)


def moment(value: object) -> datetime:
    return datetime.fromisoformat(str(value))


def amount(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"an amount must be a number, got {value!r}")
    return float(value)


def order_problems(ledger: Json) -> list[str]:
    """Unique ids, entries in the order they started, and times that run forwards."""
    problems: list[str] = []
    seen: set[str] = set()
    previous: datetime | None = None
    last_start: datetime | None = None
    for entry in entries_of(ledger):
        name = str(entry["tool_use_id"])
        if name in seen:
            problems.append(f"{name}: the tool_use_id is used twice")
        seen.add(name)
        started = moment(entry["started_at"])
        if previous is not None and started < previous:
            problems.append(f"{name}: starts before the entry above it")
        if "ended_at" in entry and moment(entry["ended_at"]) < started:
            problems.append(f"{name}: ends before it starts")
        previous = started
        last_start = started if last_start is None else max(last_start, started)
    if last_start is not None and moment(ledger["created_at"]) < last_start:
        problems.append("created_at: the export is older than its latest entry")
    return problems


def plan_link_problems(ledger: Json, plans: Mapping[str, Json]) -> list[str]:
    """An entry carries step_id, plan_id and links exactly when it matches a step of the plan."""
    header = ledger.get("plan_id")
    plan = None if header is None else plans.get(str(header))
    if header is not None and plan is None:
        return [f"the plan {header} is not among the plan examples"]
    requests = {} if plan is None else {str(r["id"]): r for r in plan_requests(plan)}
    problems: list[str] = []
    for entry in entries_of(ledger):
        name = str(entry["tool_use_id"])
        step = entry.get("step_id")
        if step is None:
            problems += [
                f"{name}: an entry with no step_id carries {key}"
                for key in ("plan_id", "links")
                if key in entry
            ]
        elif entry.get("plan_id") != header:
            problems.append(f"{name}: plan_id differs from the one in the header")
        elif str(step) not in requests:
            problems.append(f"{name}: step_id {step} is no request of the plan")
        else:
            request = requests[str(step)]
            if entry["endpoint"] != request["endpoint"]:
                problems.append(f"{name}: endpoint differs from the request {step}")
            if entry.get("links") != request.get("links"):
                problems.append(f"{name}: links differ from the request {step}")
    return problems


def plan_requests(plan: Json) -> list[Json]:
    return [as_object(item, "a request") for item in as_list(plan["requests"], "requests")]


def charge_problems(ledger: Json) -> list[str]:
    problems: list[str] = []
    for entry in entries_of(ledger):
        name, state = str(entry["tool_use_id"]), entry["state"]
        reserved, charged = amount(entry["usd_reserved"]), amount(entry["usd_charged"])
        if charged > reserved:
            problems.append(f"{name}: charges more than it reserved")
        if state in NOT_CHARGED and charged != 0:
            problems.append(f"{name}: state {state} charges nothing")
        if state in CHARGED_AT_WORST_CASE and charged != reserved:
            problems.append(f"{name}: state {state} is charged at the reserved worst case")
    return problems


def state_problems(ledger: Json) -> list[str]:
    """What an entry in each state of the replay carries: files, probes, errors and an end."""
    problems: list[str] = []
    for entry in entries_of(ledger):
        name, state = str(entry["tool_use_id"]), entry["state"]
        files = [as_object(item, "a file") for item in as_list(entry.get("files", []), "files")]
        if state in DELIVERED and not files:
            problems.append(f"{name}: state {state} needs a file")
        if state in FILE_FREE and files:
            problems.append(f"{name}: state {state} cannot list a file")
        if state == "verified" and any("probe" not in item for item in files):
            problems.append(f"{name}: state verified needs a probe on every file")
        if state in WITH_ERROR and "error" not in entry:
            problems.append(f"{name}: state {state} needs an error")
        if state in NOT_ENDED and "ended_at" in entry:
            problems.append(f"{name}: state {state} cannot have ended_at")
        if state not in NOT_ENDED and "ended_at" not in entry:
            problems.append(f"{name}: state {state} needs ended_at")
    return problems


def loaded_examples() -> list[Json]:
    return [load_example(path) for path in EXAMPLES]


def schema_states() -> set[str]:
    schema = contract_schema(CONTRACT)
    entry = as_object(as_object(schema["$defs"], "$defs")["entry"], "the entry schema")
    state = as_object(as_object(entry["properties"], "properties")["state"], "the state schema")
    return {str(value) for value in as_list(state["enum"], "the states")}


def states_used() -> set[str]:
    return {str(entry["state"]) for ledger in loaded_examples() for entry in entries_of(ledger)}


def schema_verdicts() -> set[str]:
    schema = contract_schema(CONTRACT)
    file = as_object(as_object(schema["$defs"], "$defs")["file"], "the file schema")
    review = as_object(as_object(file["properties"], "properties")["review"], "the review schema")
    verdict = as_object(as_object(review["properties"], "properties")["verdict"], "the verdict")
    return {str(value) for value in as_list(verdict["enum"], "the verdicts")}


def verdicts_in(entry: Json) -> list[str]:
    files = [as_object(item, "a file") for item in as_list(entry.get("files", []), "files")]
    reviews = [as_object(file["review"], "a review") for file in files if "review" in file]
    return [str(review["verdict"]) for review in reviews]


def verdicts_used() -> set[str]:
    return {
        verdict
        for ledger in loaded_examples()
        for entry in entries_of(ledger)
        for verdict in verdicts_in(entry)
    }


def unused_schema_paths() -> set[str]:
    used: set[str] = set()
    for ledger in loaded_examples():
        used |= document_property_paths(ledger)
    return schema_property_paths(contract_schema(CONTRACT)) - used - UNWRITTEN


def endpoints_naming_a_shot() -> set[str]:
    return {
        str(entry["endpoint"])
        for ledger in loaded_examples()
        for entry in entries_of(ledger)
        if "shot_id" in as_object(entry.get("links", {}), "links")
    }


def retaken_steps(ledger: Json) -> set[str]:
    attempts: dict[str, set[object]] = {}
    for entry in entries_of(ledger):
        if "step_id" in entry:
            attempts.setdefault(str(entry["step_id"]), set()).add(entry.get("attempt", 1))
    return {step for step, numbers in attempts.items() if len(numbers) > 1}


def _repeat_a_tool_use_id(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_02")["tool_use_id"] = "toolu_example_01"


def _start_before_the_entry_above(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_02")["started_at"] = "2026-10-19T08:00:00Z"


def _end_before_the_start(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["ended_at"] = "2026-10-19T08:00:00Z"


def _export_before_the_last_entry(ledger: Json) -> None:
    ledger["created_at"] = "2026-10-19T07:00:00Z"


def _change_the_plan_of_an_entry(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["plan_id"] = "another-plan"


def _name_a_step_the_plan_lacks(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["step_id"] = "s99"


def _change_the_endpoint(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["endpoint"] = "fal-ai/other"


def _change_the_links(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["links"] = {"shot_id": "s99"}


def _link_an_entry_without_a_step(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_07")["links"] = {"shot_id": "s04"}


def _plan_an_entry_without_a_step(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_07")["plan_id"] = "harbour-morning-plan"


def _name_a_plan_without_an_example(ledger: Json) -> None:
    ledger["plan_id"] = "no-such-plan"


def _charge_more_than_reserved(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_01")["usd_charged"] = 5


def _charge_a_state_that_costs_nothing(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_adhoc_5")["usd_charged"] = 0.5


def _undercharge_a_state_at_worst_case(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_adhoc_3")["usd_charged"] = 0.5


def _list_no_file_for_a_delivered_entry(ledger: Json) -> None:
    del entry_named(ledger, "toolu_example_adhoc_4")["files"]


def _list_a_file_for_an_open_entry(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_adhoc_3")["files"] = entry_named(
        ledger, "toolu_example_adhoc_4"
    )["files"]


def _drop_a_probe(ledger: Json) -> None:
    files = as_list(entry_named(ledger, "toolu_example_01")["files"], "files")
    del as_object(files[0], "a file")["probe"]


def _drop_an_error(ledger: Json) -> None:
    del entry_named(ledger, "toolu_example_adhoc_2")["error"]


def _end_an_open_entry(ledger: Json) -> None:
    entry_named(ledger, "toolu_example_adhoc_5")["ended_at"] = "2026-10-20T10:06:00Z"


def _leave_an_ended_entry_open(ledger: Json) -> None:
    del entry_named(ledger, "toolu_example_adhoc_4")["ended_at"]


ORDER_BREAKS = [
    pytest.param(
        _repeat_a_tool_use_id,
        "toolu_example_01: the tool_use_id is used twice",
        id="a tool_use_id used twice",
    ),
    pytest.param(
        _start_before_the_entry_above,
        "toolu_example_02: starts before the entry above it",
        id="out of order",
    ),
    pytest.param(
        _end_before_the_start, "toolu_example_01: ends before it starts", id="ends before start"
    ),
    pytest.param(
        _export_before_the_last_entry,
        "created_at: the export is older than its latest entry",
        id="export older than its entries",
    ),
]

LINK_BREAKS = [
    pytest.param(
        _change_the_plan_of_an_entry,
        "toolu_example_01: plan_id differs from the one in the header",
        id="a plan_id that differs",
    ),
    pytest.param(
        _name_a_step_the_plan_lacks,
        "toolu_example_01: step_id s99 is no request of the plan",
        id="a step the plan lacks",
    ),
    pytest.param(
        _change_the_endpoint,
        "toolu_example_01: endpoint differs from the request s01",
        id="another endpoint",
    ),
    pytest.param(
        _change_the_links,
        "toolu_example_01: links differ from the request s01",
        id="other links",
    ),
    pytest.param(
        _link_an_entry_without_a_step,
        "toolu_example_07: an entry with no step_id carries links",
        id="links without a step",
    ),
    pytest.param(
        _plan_an_entry_without_a_step,
        "toolu_example_07: an entry with no step_id carries plan_id",
        id="a plan_id without a step",
    ),
    pytest.param(
        _name_a_plan_without_an_example,
        "the plan no-such-plan is not among the plan examples",
        id="a plan with no example",
    ),
]

STATE_BREAKS = [
    pytest.param(
        _list_no_file_for_a_delivered_entry,
        "toolu_example_adhoc_4: state fetched needs a file",
        id="a delivered entry with no file",
    ),
    pytest.param(
        _list_a_file_for_an_open_entry,
        "toolu_example_adhoc_3: state completed cannot list a file",
        id="an open entry with a file",
    ),
    pytest.param(
        _drop_an_error,
        "toolu_example_adhoc_2: state orphaned needs an error",
        id="an orphan with no error",
    ),
    pytest.param(
        _end_an_open_entry,
        "toolu_example_adhoc_5: state pending cannot have ended_at",
        id="a pending entry that ended",
    ),
    pytest.param(
        _leave_an_ended_entry_open,
        "toolu_example_adhoc_4: state fetched needs ended_at",
        id="a fetched entry still open",
    ),
]

STATE_CHARGE_BREAKS = [
    pytest.param(
        _charge_a_state_that_costs_nothing,
        "toolu_example_adhoc_5: state pending charges nothing",
        id="a pending entry that charges",
    ),
    pytest.param(
        _undercharge_a_state_at_worst_case,
        "toolu_example_adhoc_3: state completed is charged at the reserved worst case",
        id="a completed entry below the worst case",
    ),
]


@pytest.fixture
def harbour() -> Json:
    return copy.deepcopy(example_named("harbour-morning"))


@pytest.fixture
def ad_hoc() -> Json:
    return copy.deepcopy(example_named("ad-hoc-session"))


class TestExampleSet:
    def test_the_folder_holds_the_documented_examples(self) -> None:
        assert [path.stem for path in EXAMPLES] == [
            "ad-hoc-session",
            "harbour-morning",
            "night-market",
        ]


class TestSchemaFit:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_an_example_fits_the_schema_the_plugin_ships(self, path: Path) -> None:
        assert schema_errors(CONTRACT, load_example(path)) == []

    def test_the_check_sees_a_ledger_that_broke_the_schema(self, harbour: Json) -> None:
        entries_of(harbour)[0]["state"] = "done"

        errors = schema_errors(CONTRACT, harbour)

        assert [error[: error.index(" is not one of")] for error in errors] == [
            "entries/0/state: 'done'"
        ]


class TestOrder:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_ids_are_unique_and_times_run_forwards(self, path: Path) -> None:
        assert order_problems(load_example(path)) == []

    @pytest.mark.parametrize(("break_it", "problem"), ORDER_BREAKS)
    def test_each_rule_catches_the_fault_it_describes(
        self, harbour: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(harbour)

        assert problem in order_problems(harbour)

    @pytest.mark.parametrize(
        ("entry", "start", "problems"),
        [
            ("toolu_example_02", "2026-10-19T10:15:00+02:00", []),
            (
                "toolu_example_03",
                "2026-10-19T09:00:00+02:00",
                ["toolu_example_03: starts before the entry above it"],
            ),
        ],
        ids=["same instant, other offset", "earlier instant, later clock"],
    )
    def test_times_with_an_offset_are_compared_as_instants(
        self, harbour: Json, entry: str, start: str, problems: list[str]
    ) -> None:
        entry_named(harbour, entry)["started_at"] = start

        assert order_problems(harbour) == problems


class TestPlanLinks:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_entries_carry_the_step_the_plan_gives_them(self, path: Path) -> None:
        assert plan_link_problems(load_example(path), PLANS) == []

    @pytest.mark.parametrize(("break_it", "problem"), LINK_BREAKS)
    def test_each_rule_catches_the_fault_it_describes(
        self, harbour: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(harbour)

        assert problem in plan_link_problems(harbour, PLANS)

    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_an_entry_names_the_series_of_its_plan_and_no_other(self, path: Path) -> None:
        named = {}
        for entry in entries_of(load_example(path)):
            plan = PLANS.get(str(entry.get("plan_id")), {})
            series = as_object(plan.get("series", {}), "the series of the plan")
            named[entry["tool_use_id"]] = (entry.get("series_id"), series.get("series_id"))

        assert {key: found for key, (found, wanted) in named.items() if found != wanted} == {}

    def test_a_ledger_for_no_plan_has_only_entries_without_a_step(self, ad_hoc: Json) -> None:
        assert "plan_id" not in ad_hoc
        assert [entry for entry in entries_of(ad_hoc) if "step_id" in entry] == []


class TestCharges:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_charges_follow_the_rules_of_the_replay(self, path: Path) -> None:
        assert charge_problems(load_example(path)) == []

    def test_a_charge_above_the_reservation_is_caught(self, harbour: Json) -> None:
        _charge_more_than_reserved(harbour)

        assert charge_problems(harbour) == ["toolu_example_01: charges more than it reserved"]

    @pytest.mark.parametrize(("break_it", "problem"), STATE_CHARGE_BREAKS)
    def test_a_charge_that_does_not_fit_the_state_is_caught(
        self, ad_hoc: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(ad_hoc)

        assert problem in charge_problems(ad_hoc)


class TestStates:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_each_state_carries_what_the_replay_leaves_in_it(self, path: Path) -> None:
        assert state_problems(load_example(path)) == []

    @pytest.mark.parametrize(("break_it", "problem"), STATE_BREAKS)
    def test_each_rule_catches_the_fault_it_describes(
        self, ad_hoc: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(ad_hoc)

        assert problem in state_problems(ad_hoc)

    def test_a_verified_file_without_its_probe_is_caught(self, harbour: Json) -> None:
        _drop_a_probe(harbour)

        assert state_problems(harbour) == [
            "toolu_example_01: state verified needs a probe on every file"
        ]


class TestCoverage:
    def test_every_state_of_the_replay_has_an_example(self) -> None:
        assert states_used() == schema_states()

    def test_every_property_of_the_schema_is_shown_by_some_example(self) -> None:
        assert unused_schema_paths() == set()

    def test_every_verdict_of_the_schema_has_an_example(self) -> None:
        assert verdicts_used() == schema_verdicts()

    def test_a_file_judged_redo_is_shown_beside_its_retake_of_the_same_step(self) -> None:
        entries = entries_of(example_named("night-market"))
        redone = {str(entry["step_id"]) for entry in entries if "redo" in verdicts_in(entry)}

        retakes = [entry for entry in entries if entry.get("step_id") in redone]

        assert redone == {"market-plate"}
        assert [verdicts_in(entry) for entry in retakes] == [["redo"], ["pass"]]

    def test_a_retaken_step_has_two_attempts_in_one_ledger(self) -> None:
        assert retaken_steps(example_named("harbour-morning")) == {"s02"}

    def test_a_failed_submit_is_shown_as_an_entry_that_matches_no_step(self) -> None:
        entry = entry_named(example_named("harbour-morning"), "toolu_example_07")

        assert entry["state"] == "failed"
        assert {"step_id", "plan_id", "links"}.isdisjoint(entry)

    def test_shot_ids_are_named_only_by_entries_that_made_a_video(self) -> None:
        kinds = {endpoint.split("/")[-1] for endpoint in endpoints_naming_a_shot()}

        assert kinds == {"text-to-video", "image-to-video", "reference-to-video"}
