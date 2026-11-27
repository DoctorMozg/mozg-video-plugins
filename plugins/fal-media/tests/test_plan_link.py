"""Calls written before markers carried their plan's scope: unseen until the user links them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_ledger_docs import PutRows, event, state_of
from fal_plan_cli_docs import Result, plan_command
from fal_plan_cli_docs import run as run_plan
from fal_plan_docs import (
    CLIP,
    IMAGE_TO_VIDEO,
    Call,
    MakeFile,
    demo_marker,
    parsed,
    plan,
    plan_of,
    request,
    rows_of,
    shipped_models,
    shipped_schemas,
    write_plan,
)
from falkit.command import EXIT_OK
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_state import LINK_TOPIC, LedgerState
from falkit.plan_cli import PlanCommand
from falkit.plan_link import legacy_calls
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus, status_as_sent

Film = tuple[Path, PlanCommand, Ledger]

LEGACY_A1 = {"duration": "4", "end_user_id": "clip-a1"}
OTHER_FILM = {"duration": "9", "prompt": "another film", "end_user_id": "clip-a1"}


def old_call(tool_use_id: str, payload: dict[str, str] = LEGACY_A1, **changes: object) -> Call:
    return Call(tool_use_id, CLIP, payload, legacy=True, **changes)  # type: ignore[arg-type]


def link_row(plan_id: str, *calls: str, t: float = 5000.0) -> Event:
    return event("note", t, topic=LINK_TOPIC, plan_id=plan_id, calls=list(calls), text="by hand")


def status(*rows: Event, plan_id: str = "demo") -> PlanStatus:
    document = plan_of(request()) if plan_id == "demo" else plan_of_id(plan_id)
    return status_as_sent(document, state_of(*rows), shipped_schemas())


def plan_of_id(plan_id: str) -> Plan:
    return parsed(plan(request(), plan_id=plan_id))


class TestAFreshPlanSharesNoCallsWithAnotherProject:
    def test_calls_of_another_project_with_the_same_request_id_are_not_this_plans(self) -> None:
        calls = [old_call(f"t{n}", OTHER_FILM, state="pending", reserved_usd=0.7) for n in range(3)]

        item = status(*rows_of(*calls)).steps[0]

        assert (item.altered, item.takes) == ((), ())
        assert not item.in_flight
        assert item.money.held_usd == 0
        assert item.next_attempt == 1

    def test_two_plans_with_one_request_id_each_see_only_their_own_calls(self) -> None:
        mine = Call("mine", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)})
        theirs = Call(
            "theirs",
            CLIP,
            {"duration": "4", "end_user_id": demo_marker("clip", 1, "other")},
            legacy=True,
        )
        rows = rows_of(mine, theirs)

        first, second = status(*rows), status(*rows, plan_id="other")

        assert [take.entry.tool_use_id for take in first.steps[0].takes] == ["mine"]
        assert [take.entry.tool_use_id for take in second.steps[0].takes] == ["theirs"]


class TestLinkedCalls:
    def test_a_linked_call_is_a_take_of_the_plan_again(self) -> None:
        rows = [*rows_of(old_call("t1")), link_row("demo", "t1")]

        item = status(*rows).steps[0]

        assert [(take.entry.tool_use_id, take.attempt) for take in item.takes] == [("t1", 1)]
        assert item.next_attempt == 2

    def test_a_linked_call_sent_with_another_input_is_altered_and_its_money_is_held(self) -> None:
        old = old_call("t1", OTHER_FILM, state="pending", reserved_usd=0.7)
        rows = [*rows_of(old), link_row("demo", "t1")]

        found = status(*rows)

        assert [entry.tool_use_id for entry in found.steps[0].altered] == ["t1"]
        assert found.steps[0].money.held_usd == pytest.approx(0.7)
        assert found.money.held_usd == pytest.approx(0.7)
        assert found.ad_hoc_money.held_usd == 0

    def test_a_call_that_was_not_linked_stays_out_beside_a_linked_one(self) -> None:
        rows = [
            *rows_of(old_call("t1"), old_call("t2", started=200.0)),
            link_row("demo", "t1"),
        ]

        item = status(*rows).steps[0]

        assert [take.entry.tool_use_id for take in item.takes] == ["t1"]
        assert [entry.tool_use_id for entry in status(*rows).ad_hoc] == ["t2"]

    def test_a_link_of_another_plan_id_does_not_reach_this_plan(self) -> None:
        rows = [*rows_of(old_call("t1")), link_row("other", "t1")]

        assert status(*rows).steps[0].takes == ()

    def test_the_link_row_survives_the_snapshot_of_the_state(self) -> None:
        state = state_of(*rows_of(old_call("t1")), link_row("demo", "t1"))

        again = LedgerState.from_record(json.loads(json.dumps(state.as_record())))

        assert again.links_of("demo") == {"t1"}

    def test_a_link_row_without_calls_is_an_anomaly_and_links_nothing(self) -> None:
        state = state_of(event("note", topic=LINK_TOPIC, plan_id="demo"))

        assert state.links_of("demo") == frozenset()
        assert any("link row" in line for line in state.anomalies)

    def test_merged_ledgers_pool_their_links(self) -> None:
        one = state_of(link_row("demo", "a"))
        two = state_of(link_row("demo", "b"))

        assert LedgerState.merged([one, two]).links_of("demo") == {"a", "b"}


class TestWhichCallsALinkOffers:
    def test_calls_with_an_unscoped_marker_naming_a_request_are_offered_oldest_first(self) -> None:
        late = old_call("a-late", started=300.0)
        early = old_call("b-early", started=100.0)
        scoped = Call("scoped", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)})
        ghost = old_call("ghost", {"duration": "4", "end_user_id": "ghost-a1"})
        state = state_of(*rows_of(late, early, scoped, ghost))

        found = legacy_calls(plan_of(request()), state, shipped_schemas())

        assert [entry.tool_use_id for entry in found] == ["b-early", "a-late"]

    def test_a_call_on_another_endpoint_than_the_request_it_names_is_not_offered(self) -> None:
        document = plan(request(), request(id="other", endpoint=IMAGE_TO_VIDEO))
        stray = Call("stray", IMAGE_TO_VIDEO, {"end_user_id": "clip-a1"}, legacy=True)
        state = state_of(*rows_of(stray))

        assert legacy_calls(parsed(document), state, shipped_schemas()) == ()

    def test_a_call_already_linked_is_not_offered_twice(self) -> None:
        state = state_of(*rows_of(old_call("t1")), link_row("demo", "t1"))

        assert legacy_calls(plan_of(request()), state, shipped_schemas()) == ()


class TestThePlanAdoptLegacyCommand:
    @pytest.fixture
    def film(self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> Film:
        plan_file = write_plan(make_file, plan(request()))
        put_rows(*rows_of(old_call("t1"), old_call("t2", started=200.0)))
        return plan_file, plan_command(shipped_models, lambda: ledger), ledger

    def run(self, film: Film, *argv: str) -> Result:
        plan_file, command, _ = film
        return run_plan(
            command, "adopt", str(plan_file), "--legacy", "--reason", "same film", *argv
        )

    def test_it_links_the_calls_and_the_plan_then_owns_them(self, film: Film) -> None:
        result = self.run(film)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.startswith("linked 2 call(s) to plan demo: t1, t2")
        assert film[2].snapshot().links_of("demo") == {"t1", "t2"}

    def test_a_dry_run_writes_nothing(self, film: Film) -> None:
        result = self.run(film, "--dry-run")

        assert result.out.startswith("would link 2 call(s)")
        assert film[2].snapshot().links_of("demo") == frozenset()

    def test_a_second_run_finds_nothing_left_to_link(self, film: Film) -> None:
        self.run(film)

        assert self.run(film).out == "linked 0 call(s) to plan demo\n"

    def test_it_needs_one_of_from_and_legacy(self, film: Film) -> None:
        plan_file, command, _ = film

        result = run_plan(command, "adopt", str(plan_file), "--reason", "x")

        assert result.status != EXIT_OK
