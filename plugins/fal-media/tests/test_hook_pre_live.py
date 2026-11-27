"""The Pre hook asks when fal's last quoted price is over the bundled one by more than 5 percent.
UNTESTED against a real MCP answer: the saved quotes are shaped like the rows of fal's REST page.
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path

import pytest
from fal_hook_docs import (
    SPEECH,
    TODAY,
    VIDEO,
    GuardOn,
    fal_payload,
    input_of,
    speech_call,
    toy_models,
    video_call,
)
from fal_ledger_docs import (
    NOON,
    FakeClock,
    PutRows,
    budget_row,
    denied_rules,
    encoded,
    event,
    reserved,
    rows_of,
)
from fal_live_docs import BrokenLive, StubLive, save_price
from fal_main_docs import Hook, Ran
from fal_post_docs import as_blocks
from fal_seen_docs import MUSIC, PRICING, music_body, pricing_body
from falkit.estimate import Estimator
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_file import LedgerFile
from falkit.models import Models
from falkit.price_compare import LiveEstimate, LiveEstimator, LivePrices
from falkit.request_hash import input_sha256
from falkit.seen_prices import SavedPrices
from falkit.seen_store import SeenStore
from falkit.tools import ToolTable

LOGGER = "falkit.hook_pre"
QUESTION = (
    "fal's price, seen 2026-10-24, is $0.12 per 1000 characters: 20% above the bundled "
    "$0.10 per 1000 characters. At that price this call may cost up to $0.126."
)
# Younger than the 180 s a reservation may wait for its reply, so it is still in flight.
STARTED = NOON - 120


@pytest.fixture
def guard_on(ledger: Ledger, seen_store: SeenStore) -> GuardOn:
    """The shared builder, but the guard it builds reads the quotes that `store` holds."""

    def build(day: date, models: Models | None = None) -> PreGuard:
        chosen = models if models is not None else toy_models()
        estimator = Estimator(chosen, today=lambda: day)
        return PreGuard(
            ToolTable.load(), estimator, ledger, LivePrices(SavedPrices(seen_store), chosen)
        )

    return build


@pytest.fixture
def guard(guard_on: GuardOn) -> PreGuard:
    return guard_on(TODAY)


def guard_with(ledger: Ledger, live: LiveEstimator) -> PreGuard:
    estimator = Estimator(toy_models(), today=lambda: TODAY)
    return PreGuard(ToolTable.load(), estimator, ledger, live)


def sha_of(call: ToolCall) -> str:
    return input_sha256(input_of(call))


class TestAPriceOverTheBundledOne:
    def test_it_asks_with_both_figures_the_day_and_what_the_call_may_cost(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.12)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("ask", "price_live")
        assert verdict.reason == f"run_model on {SPEECH}: up to $0.126 (expected $0.10). {QUESTION}"

    def test_the_question_holds_the_worst_case_at_the_price_of_fal(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.12)

        guard.judge(speech_call())

        [_, held] = rows_of(ledger.path)
        assert (held.kind, held.number("usd_reserved"), held.flag("asked")) == (
            "reserved",
            0.126,
            True,
        )

    def test_the_same_call_is_asked_again_every_time_and_held_once(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.12)

        verdicts = [guard.judge(speech_call()) for _ in range(2)]

        assert [(v.decision, v.rule) for v in verdicts] == [
            ("ask", "price_live"),
            ("ask", "already_asked"),
        ]
        assert [row.kind for row in rows_of(ledger.path)] == ["budget", "reserved"]

    @pytest.mark.parametrize(
        ("live", "decision"),
        [(0.05, "allow"), (0.1, "allow"), (0.1049, "allow"), (0.105, "allow"), (0.1051, "ask")],
    )
    def test_only_a_gap_of_more_than_five_percent_asks(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows, live: float, decision: str
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, live)

        assert guard.judge(speech_call()).decision == decision

    @pytest.mark.parametrize(
        ("price", "unit"), [(0.00012, "characters"), (0.12, "1k characters"), (0.12, "1000 chars")]
    )
    def test_the_unit_of_fal_is_read_before_the_two_are_compared(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows, price: float, unit: str
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, price, unit)

        assert guard.judge(speech_call()).rule == "price_live"

    def test_a_cheaper_price_changes_nothing_and_the_bundled_worst_case_is_held(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.05)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert ledger.snapshot().entries["toolu_1"].usd_reserved == 0.105

    def test_a_currency_written_in_small_letters_is_still_dollars(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.12, currency="usd")

        assert guard.judge(speech_call()).rule == "price_live"


class TestWhatTheReservationHolds:
    @pytest.mark.parametrize(
        ("live", "held"),
        [(0.103, 0.10815), (0.105, 0.11025), (0.1, 0.105), (0.05, 0.105), (0.0, 0.105)],
    )
    def test_it_is_the_larger_of_the_bundled_worst_case_and_the_one_at_the_price_of_fal(
        self,
        guard: PreGuard,
        seen_store: SeenStore,
        ledger: Ledger,
        put_rows: PutRows,
        live: float,
        held: float,
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, live)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert ledger.snapshot().entries["toolu_1"].usd_reserved == held

    def test_a_raise_of_the_worst_case_is_logged_with_both_figures(
        self,
        guard: PreGuard,
        seen_store: SeenStore,
        put_rows: PutRows,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.103)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            guard.judge(speech_call())

        assert f"{SPEECH}: the live price raises the worst case from $0.105 to $0.10815" in [
            record.getMessage() for record in caplog.records
        ]

    @pytest.mark.parametrize("live", [0.1, 0.05])
    def test_a_price_that_is_not_dearer_raises_nothing_and_logs_nothing_of_the_kind(
        self,
        guard: PreGuard,
        seen_store: SeenStore,
        put_rows: PutRows,
        caplog: pytest.LogCaptureFixture,
        live: float,
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, live)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            guard.judge(speech_call())

        assert "raises the worst case" not in caplog.text

    def test_the_verdict_says_how_much_is_held(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.103)

        verdict = guard.judge(speech_call())

        assert verdict.reason.startswith(f"Reserved up to $0.10815 for {SPEECH}; ")

    def test_a_clip_quoted_per_second_holds_the_seconds_of_the_clip_at_that_price(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 0.52, "second")

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert ledger.snapshot().entries["toolu_1"].usd_reserved == 2.184

    def test_a_cap_is_tried_against_the_larger_figure(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(0.107))
        save_price(seen_store, SPEECH, 0.103)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert "this call adds up to $0.10815" in verdict.reason
        assert [row.fields["usd_worst_case"] for row in rows_of(ledger.path)[1:]] == [0.10815]

    def test_the_threshold_of_a_confirmation_is_tried_against_the_larger_figure(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=0.106))
        save_price(seen_store, SPEECH, 0.103)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert "This call costs up to $0.10815, at or above" in verdict.reason

    def test_a_price_over_the_gap_names_the_larger_figure_in_the_head_of_the_question(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 0.6, "second")

        verdict = guard.judge(video_call())

        assert verdict.reason.startswith(f"submit_job on {VIDEO}: up to $2.52 (expected $2.00). ")


class TestWhichQuoteCounts:
    def test_the_newest_answer_wins_over_an_older_one_that_was_dearer(
        self, guard: PreGuard, seen_store: SeenStore, clock: FakeClock, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.5)
        clock.now += 60
        save_price(seen_store, SPEECH, 0.1)

        assert guard.judge(speech_call()).rule == "reserved"

    def test_the_newest_answer_wins_over_an_older_one_that_was_cheaper(
        self, guard: PreGuard, seen_store: SeenStore, clock: FakeClock, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.1)
        clock.now += 60
        save_price(seen_store, SPEECH, 0.5)

        assert guard.judge(speech_call()).rule == "price_live"

    def test_a_newer_answer_that_holds_no_price_leaves_the_older_one_in_force(
        self, guard: PreGuard, seen_store: SeenStore, clock: FakeClock, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.5)
        clock.now += 60
        seen_store.save(
            PRICING, SPEECH, None, "rate limited", "the answer is an error or a throttle"
        )

        assert guard.judge(speech_call()).rule == "price_live"

    def test_the_price_of_another_endpoint_does_not_count(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 9.0, "1000 characters")

        assert guard.judge(speech_call()).rule == "reserved"


class TestWhatLeavesTheDecisionAlone:
    def test_no_saved_price_at_all(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row())

        assert guard.judge(speech_call()).rule == "reserved"

    @pytest.mark.parametrize(
        ("price", "unit", "currency"),
        [
            pytest.param("0.12", "1000 characters", "USD", id="price as text"),
            pytest.param(-1, "1000 characters", "USD", id="negative price"),
            pytest.param(0.12, "megapixels", "USD", id="unknown unit"),
            pytest.param(0.12, "minutes", "USD", id="unit of another kind"),
            pytest.param(0.12, "images", "USD", id="price per image"),
            pytest.param(0.12, "", "USD", id="no unit"),
            pytest.param(0.12, "1000 characters", "EUR", id="other currency"),
            pytest.param(0.12, "1000 characters", None, id="currency none"),
        ],
    )
    def test_a_quote_that_cannot_be_read_or_compared(
        self,
        guard: PreGuard,
        seen_store: SeenStore,
        put_rows: PutRows,
        price: object,
        unit: object,
        currency: object,
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, price, unit, currency)

        assert guard.judge(speech_call()).rule == "reserved"

    @pytest.mark.parametrize(
        "body",
        [{"prices": "none"}, {"prices": []}, [], {}, pricing_body({"endpoint_id": SPEECH})],
        ids=["prices text", "prices empty", "bare list", "object", "row with no price"],
    )
    def test_an_answer_with_no_usable_row(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows, body: object
    ) -> None:
        put_rows(budget_row())
        seen_store.save(PRICING, SPEECH, body)

        assert guard.judge(speech_call()).rule == "reserved"

    def test_an_answer_that_was_kept_as_text(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        seen_store.save(
            PRICING, SPEECH, None, "unit_price is 99", "the answer holds no JSON object"
        )

        assert guard.judge(speech_call()).rule == "reserved"

    def test_a_quote_seen_before_the_bundled_row_was_verified(
        self, guard_on: GuardOn, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.5)
        models = toy_models({"usd_per_1000_chars": "2026-10-25"})

        assert guard_on(TODAY, models).judge(speech_call()).rule == "reserved"

    def test_a_quote_seen_on_the_day_the_bundled_row_was_verified(
        self, guard_on: GuardOn, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.5)
        models = toy_models({"usd_per_1000_chars": "2026-10-24"})

        assert guard_on(TODAY, models).judge(speech_call()).rule == "price_live"


class TestAClip:
    def test_the_resolution_of_the_call_decides_the_bundled_price(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 0.0214, "1000 tokens")

        rules = [
            guard.judge(video_call(tool_use_id=f"toolu_{resolution}", resolution=resolution)).rule
            for resolution in ("480p", "720p", "1080p")
        ]

        assert rules == ["price_live", "reserved", "reserved"]

    def test_the_question_shows_how_the_bundled_price_per_second_became_a_price_per_tokens(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 0.0214, "1000 tokens")

        verdict = guard.judge(video_call(resolution="480p"))

        assert "is $0.0214 per 1000 tokens: 7.47% above the bundled $0.019912 per 1000 tokens" in (
            verdict.reason
        )
        assert "($0.20 per second at 480p, as 864x496 frames)" in verdict.reason

    def test_a_draft_is_priced_at_480p_and_the_questions_come_together(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 0.0214, "1000 tokens")

        verdict = guard.judge(video_call(draft=True))

        assert verdict.rule == "price_unstated"
        assert "counted at the 480p rate" in verdict.reason
        assert "7.47% above the bundled $0.019912 per 1000 tokens" in verdict.reason
        assert verdict.reason.index("counted at the 480p rate") < verdict.reason.index(
            "fal's price"
        )


class TestTheOrderOfTheRules:
    def test_a_cap_still_refuses_and_says_nothing_of_the_price(
        self, guard: PreGuard, seen_store: SeenStore, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(0.1))
        save_price(seen_store, SPEECH, 0.12)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert "fal's price" not in verdict.reason
        assert denied_rules(ledger.path) == ["cap_total"]

    def test_a_call_in_flight_is_still_refused(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        call = speech_call(tool_use_id="toolu_new")
        earlier = reserved(
            "toolu_old",
            STARTED,
            endpoint=SPEECH,
            input_sha256=sha_of(call),
            usd_reserved=0.105,
        )
        put_rows(budget_row(), earlier)
        save_price(seen_store, SPEECH, 0.12)

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")

    def test_no_budget_still_refuses(self, guard: PreGuard, seen_store: SeenStore) -> None:
        save_price(seen_store, SPEECH, 0.12)

        assert guard.judge(speech_call()).rule == "no_budget"

    def test_an_input_that_cannot_be_priced_still_refuses(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 9.0, "1000 tokens")

        assert guard.judge(video_call(resolution="4k")).rule == "unpriceable"

    def test_a_slow_endpoint_called_in_the_wrong_way_still_refuses(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, VIDEO, 9.0, "1000 tokens")

        assert guard.judge(video_call("run_model")).rule == "async_only"

    def test_every_question_comes_in_its_own_order_and_the_first_names_the_rule(
        self, guard_on: GuardOn, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        call = video_call(tool_use_id="toolu_new", draft=True)
        finished = [
            reserved(
                "toolu_old", STARTED, endpoint=VIDEO, input_sha256=sha_of(call), usd_reserved=1
            ),
            event("completed", STARTED + 10, tool_use_id="toolu_old"),
            event("fetched", STARTED + 20, tool_use_id="toolu_old"),
        ]
        put_rows(budget_row(50.0, confirm_above_usd=0.5), *finished)
        save_price(seen_store, VIDEO, 0.0214, "1000 tokens")

        verdict = guard_on(TODAY + timedelta(days=91)).judge(call)

        parts = [
            "draft preview: the vendor states no price for it",
            "price row(s) behind this estimate are over 90 days old",
            "fal's price, seen 2026-10-24",
            "An identical input already produced a result",
            "at or above the confirmation threshold of $0.50",
        ]
        positions = [verdict.reason.index(part) for part in parts]
        assert (verdict.decision, verdict.rule) == ("ask", "price_unstated")
        assert positions == sorted(positions)

    def test_the_live_question_leads_the_ones_that_follow_it(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=0.1))
        save_price(seen_store, SPEECH, 0.12)

        verdict = guard.judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("ask", "price_live")
        assert "At that price this call may cost up to $0.126. This call costs up to" in (
            verdict.reason
        )


class TestTheCheckIsGivenToTheGuard:
    def test_the_check_is_asked_about_the_estimate_of_the_call(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        live = StubLive(None)

        guard_with(ledger, live).judge(speech_call())

        assert [(e.endpoint, e.worst_case_usd) for e in live.asked] == [(SPEECH, 0.105)]

    def test_what_it_answers_is_the_question_of_the_hook(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        live = StubLive(LiveEstimate(0.105, "Ask about this."))

        verdict = guard_with(ledger, live).judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("ask", "price_live")
        assert verdict.reason.endswith("(expected $0.10). Ask about this.")

    @pytest.mark.parametrize(("worst_case", "held"), [(0.2, 0.2), (0.105, 0.105), (0.01, 0.105)])
    def test_the_larger_worst_case_of_the_two_is_held(
        self, ledger: Ledger, put_rows: PutRows, worst_case: float, held: float
    ) -> None:
        put_rows(budget_row())

        guard_with(ledger, StubLive(LiveEstimate(worst_case, None))).judge(speech_call())

        assert ledger.snapshot().entries["toolu_1"].usd_reserved == held

    def test_a_guard_built_without_one_prices_at_the_bundled_rule_and_logs_nothing(
        self, ledger: Ledger, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row())
        estimator = Estimator(toy_models(), today=lambda: TODAY)

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            verdict = PreGuard(ToolTable.load(), estimator, ledger).judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert caplog.records == []

    def test_it_is_not_asked_when_the_call_is_refused_before_the_price(
        self, ledger: Ledger
    ) -> None:
        live = StubLive(LiveEstimate(0.2, "Ask about this."))

        verdict = guard_with(ledger, live).judge(speech_call())

        assert verdict.rule == "no_budget"
        assert live.asked == []


class TestAFaultNeverStopsACall:
    def test_a_check_that_fails_is_a_warning_with_the_trace_and_the_call_is_decided_as_before(
        self, ledger: Ledger, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row())

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            verdict = guard_with(ledger, BrokenLive()).judge(speech_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert [r.getMessage() for r in caplog.records] == [
            f"live price of {SPEECH} could not be checked"
        ]
        assert caplog.records[0].exc_info is not None
        assert "the saved prices are gone" in caplog.text

    def test_a_saved_file_that_is_damaged_is_passed_over(
        self, guard: PreGuard, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, SPEECH, 0.12).write_text("{ not json", encoding="utf-8")

        assert guard.judge(speech_call()).rule == "reserved"

    def test_a_store_that_is_a_file_is_passed_over(
        self, guard: PreGuard, fal_home: Path, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        (fal_home / "seen").write_text("not a folder", encoding="utf-8")

        assert guard.judge(speech_call()).rule == "reserved"


def music_call(music_length_ms: int = 60_000) -> dict[str, object]:
    arguments = {
        "endpoint_id": MUSIC,
        "input": {"prompt": "calm piano", "music_length_ms": music_length_ms},
    }
    return fal_payload("pre", "submit_job", arguments)


def decision_of(ran: Ran) -> dict[str, str]:
    answer: dict[str, str] = json.loads(ran.out)["hookSpecificOutput"]
    return answer


@pytest.mark.usefixtures("frozen_calendar")
class TestThroughTheHookCommand:
    def test_a_dear_quote_makes_the_hook_ask_in_the_format_of_claude_code(
        self, hook: Hook, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, MUSIC, 0.9, "minutes")

        ran = hook(music_call())

        assert (ran.code, ran.err) == (0, "")
        assert decision_of(ran)["permissionDecision"] == "ask"
        assert decision_of(ran)["permissionDecisionReason"] == (
            f"submit_job on {MUSIC}: up to $0.945 (expected $0.80). fal's price, seen 2026-10-24, "
            "is $0.90 per minute: 12.5% above the bundled $0.80 per minute. "
            "At that price this call may cost up to $0.945."
        )

    def test_the_price_that_fal_gave_in_october_leaves_the_call_allowed(
        self, hook: Hook, seen_store: SeenStore, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        save_price(seen_store, MUSIC, 0.6, "minutes")

        ran = hook(music_call())

        assert decision_of(ran)["permissionDecision"] == "allow"
        assert decision_of(ran)["permissionDecisionReason"].startswith("Reserved up to $0.84 for")

    def test_the_quotes_are_read_from_the_home_the_environment_names_and_from_no_other(
        self, hook: Hook, seen_store: SeenStore, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        LedgerFile(elsewhere / "ledger.jsonl").append(encoded(budget_row()))
        save_price(seen_store, MUSIC, 0.6, "minutes")
        save_price(SeenStore(elsewhere / "seen"), MUSIC, 0.9, "minutes")

        ran = hook(music_call(), env={"FAL_MEDIA_HOME": str(elsewhere)})

        assert decision_of(ran)["permissionDecision"] == "ask"
        assert (
            "12.5% above the bundled $0.80 per minute"
            in decision_of(ran)["permissionDecisionReason"]
        )

    def test_without_a_saved_quote_the_hook_decides_as_before(
        self, hook: Hook, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        assert decision_of(hook(music_call()))["permissionDecision"] == "allow"

    def test_the_price_that_the_post_hook_saw_is_the_one_the_pre_hook_asks_about(
        self, hook: Hook, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())
        answer = fal_payload(
            "post", "get_pricing", {"endpoint_id": MUSIC}, tool_response=as_blocks(music_body(0.9))
        )

        hook(answer, "post")
        ran = hook(music_call())

        assert decision_of(ran)["permissionDecision"] == "ask"
        assert (
            "12.5% above the bundled $0.80 per minute"
            in decision_of(ran)["permissionDecisionReason"]
        )
