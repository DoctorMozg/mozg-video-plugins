"""Offers of `falkit plan next`: the guard asks no share of the budget for a call a plan showed."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_cmd_docs import run
from fal_hook_docs import TODAY, VIDEO, input_of, toy_models, video_call
from fal_ledger_docs import NOON, FakeClock, PutRows, budget_row
from fal_plan_cli_docs import command as command  # the fixtures
from fal_plan_cli_docs import full_plan as full_plan
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from falkit.estimate import Estimator
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.plan_cli import PlanCommand
from falkit.plan_offers import OFFER_TTL_SECONDS, OFFERS_NAME, PlanOffers
from falkit.request_hash import input_sha256
from falkit.tools import ToolTable

SHA = input_sha256(input_of(video_call()))
OTHER_SHA = input_sha256({"prompt": "a second take"})
# The toy clip's worst case.
WORST = 2.10


@pytest.fixture
def offers(fal_home: Path, clock: FakeClock) -> PlanOffers:
    return PlanOffers(fal_home, clock=clock)


@pytest.fixture
def guard(ledger: Ledger, offers: PlanOffers) -> PreGuard:
    estimator = Estimator(toy_models(), today=lambda: TODAY)
    return PreGuard(ToolTable.load(), estimator, ledger, offers=offers)


class TestTheLog:
    def test_an_offer_covers_its_own_input_up_to_its_worst_case(self, offers: PlanOffers) -> None:
        offers.add(VIDEO, SHA, WORST)

        assert offers.covers(VIDEO, SHA, WORST)
        assert not offers.covers(VIDEO, SHA, WORST + 0.01)
        assert not offers.covers("toy/other", SHA, WORST)
        assert not offers.covers(VIDEO, input_sha256({"prompt": "else"}), WORST)

    def test_an_offer_ends_after_a_working_day(self, offers: PlanOffers, clock: FakeClock) -> None:
        offers.add(VIDEO, SHA, WORST)
        clock.now += OFFER_TTL_SECONDS + 1

        assert not offers.covers(VIDEO, SHA, WORST)

    def test_a_damaged_line_is_skipped_and_the_rest_still_read(
        self, offers: PlanOffers, fal_home: Path
    ) -> None:
        offers.add(VIDEO, SHA, WORST)
        with (fal_home / OFFERS_NAME).open("a") as log:
            log.write("{not json\n")

        assert offers.covers(VIDEO, SHA, WORST)

    def test_no_file_covers_nothing(self, offers: PlanOffers) -> None:
        assert not offers.covers(VIDEO, SHA, WORST)


class TestPruning:
    def test_expired_offers_leave_the_file_when_a_new_one_is_written(
        self, offers: PlanOffers, fal_home: Path, clock: FakeClock
    ) -> None:
        offers.add(VIDEO, SHA, WORST)
        offers.add("toy/other", SHA, WORST)
        clock.now += OFFER_TTL_SECONDS + 1
        offers.add(VIDEO, OTHER_SHA, WORST)

        assert (fal_home / OFFERS_NAME).read_text().count("\n") == 1
        assert offers.covers(VIDEO, OTHER_SHA, WORST)

    def test_recent_offers_stay_beside_the_new_one(
        self, offers: PlanOffers, fal_home: Path, clock: FakeClock
    ) -> None:
        offers.add(VIDEO, SHA, WORST)
        clock.now += OFFER_TTL_SECONDS - 1
        offers.add(VIDEO, OTHER_SHA, WORST)

        assert (fal_home / OFFERS_NAME).read_text().count("\n") == 2
        assert offers.covers(VIDEO, SHA, WORST)

    def test_a_damaged_line_is_dropped_with_the_expired_ones(
        self, offers: PlanOffers, fal_home: Path
    ) -> None:
        fal_home.mkdir(parents=True, exist_ok=True)
        (fal_home / OFFERS_NAME).write_text("{not json\n")
        offers.add(VIDEO, SHA, WORST)

        assert "not json" not in (fal_home / OFFERS_NAME).read_text()
        assert offers.covers(VIDEO, SHA, WORST)


class TestTheGuard:
    def test_a_share_of_what_remains_is_not_asked_for_an_offered_input(
        self, guard: PreGuard, put_rows: PutRows, offers: PlanOffers, clock: FakeClock
    ) -> None:
        clock.now = NOON
        put_rows(budget_row(3.0))
        offers.add(VIDEO, SHA, WORST)

        assert guard.judge(video_call()).decision == "allow"

    def test_a_share_of_what_remains_is_still_asked_without_an_offer(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0))

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")

    def test_the_threshold_is_still_asked_for_an_offered_input(
        self, guard: PreGuard, put_rows: PutRows, offers: PlanOffers, clock: FakeClock
    ) -> None:
        clock.now = NOON
        put_rows(budget_row(50.0, confirm_above_usd=2.0))
        offers.add(VIDEO, SHA, WORST)

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")

    def test_a_cap_still_refuses_an_offered_input(
        self, guard: PreGuard, put_rows: PutRows, offers: PlanOffers, clock: FakeClock
    ) -> None:
        clock.now = NOON
        put_rows(budget_row(2.0))
        offers.add(VIDEO, SHA, WORST)

        assert guard.judge(video_call()).decision == "deny"


class TestPlanNext:
    def test_the_offered_input_is_recorded_for_the_guard(
        self, command: PlanCommand, full_plan: Path, fal_home: Path
    ) -> None:
        run(command, "next", str(full_plan))

        assert (fal_home / OFFERS_NAME).read_text().count("\n") == 1
