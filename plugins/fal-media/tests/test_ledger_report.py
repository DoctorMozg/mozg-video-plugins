"""How the calls of the ledger are written for a person and for a contract document."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, NOON, make_entry, utc_day
from falkit.ledger_entry import Entry
from falkit.ledger_money import DayOf
from falkit.ledger_report import (
    CallFilter,
    call_document,
    call_line,
    listing_document,
    listing_text,
    totals_line,
    totals_of,
)

STARTED = "2026-10-24T12:00:00Z"
ENDED = "2026-10-24T12:01:00Z"


def a_call(tool_use_id: str = "toolu_1", /, **changes: object) -> Entry:
    return make_entry(**{"tool_use_id": tool_use_id, "started_at": NOON, **changes})


class TestCallLine:
    def test_a_call_still_out_shows_its_reserve_as_held_and_no_end(self) -> None:
        line = call_line(a_call(state="pending", request_id="req-1"))

        assert line == (
            f"toolu_1  pending  {ENDPOINT}  reserved $2.00  held $2.00  "
            f"from {STARTED}, open  request req-1"
        )

    def test_a_verified_call_shows_the_charge_that_was_measured(self) -> None:
        line = call_line(a_call(state="verified", verified_usd=1.5, ended_at=NOON + 60))

        assert line == (
            f"toolu_1  verified  {ENDPOINT}  reserved $2.00  charged $1.50  "
            f"from {STARTED} to {ENDED}"
        )

    @pytest.mark.parametrize(
        ("changes", "counted"),
        [
            ({"state": "orphaned", "settled_usd": 0.8}, "charged $0.80"),
            ({"state": "pending", "settled_usd": 3.0}, "charged $3.00"),
            ({"state": "released", "settled_usd": 0.0}, "charged $0.00"),
            (
                {"state": "failed", "error_phase": "call", "error_kind": "validation"},
                "charged $0.00",
            ),
            ({"state": "failed", "error_phase": "result", "error_kind": "server"}, "held $2.00"),
            ({"state": "completed"}, "held $2.00"),
            ({"state": "cancelled"}, "held $2.00"),
            ({"state": "reserved"}, "held $2.00"),
        ],
        ids=[
            "settled orphan",
            "settled before an answer",
            "released",
            "turned away at the call",
            "failed after the job began",
            "completed, not measured",
            "cancelled",
            "reserved",
        ],
    )
    def test_the_figure_is_charged_only_where_the_ledger_is_sure_of_it(
        self, changes: dict[str, object], counted: str
    ) -> None:
        assert f"  {counted}  from " in call_line(a_call(**changes))

    def test_a_call_without_a_request_id_has_no_request_part(self) -> None:
        assert "request" not in call_line(a_call(state="orphaned"))

    def test_a_released_call_ends_with_the_reason_it_was_released_for(self) -> None:
        line = call_line(a_call(state="released", settled_usd=0.0, reason="not on the dashboard"))

        assert line.endswith("  reason not on the dashboard")

    def test_a_reason_that_runs_on_is_cut_and_stays_on_one_line(self) -> None:
        line = call_line(a_call(state="released", settled_usd=0.0, reason="no\nrun " * 100))

        assert line.count("\n") == 0
        assert "  reason no run no run" in line
        assert len(line) < 300

    def test_a_reason_in_other_letters_is_shown_as_it_is(self) -> None:
        line = call_line(a_call(state="released", settled_usd=0.0, reason="сессия закончилась"))

        assert line.endswith("  reason сессия закончилась")

    @pytest.mark.parametrize("state", ["orphaned", "reserved", "failed", "verified"])
    def test_a_call_that_was_not_released_shows_no_reason_even_if_it_has_one(
        self, state: str
    ) -> None:
        assert "reason" not in call_line(a_call(state=state, reason="no reply within 180 s"))

    def test_text_from_the_ledger_cannot_break_the_line_or_the_columns(self) -> None:
        line = call_line(a_call("toolu_a\nb", endpoint="fal  ai\n/x", request_id="r\t1"))

        assert line.count("\n") == 0
        assert line.startswith("toolu_a b  reserved  fal ai /x  ")
        assert line.endswith("  request r 1")


class TestCallDocument:
    def test_a_call_with_a_firm_charge(self) -> None:
        entry = a_call(
            state="verified",
            verified_usd=1.5,
            ended_at=NOON + 60,
            request_id="req-1",
            marker="s01-a1",
        )

        assert call_document(entry) == {
            "tool_use_id": "toolu_1",
            "state": "verified",
            "endpoint": ENDPOINT,
            "usd_reserved": 2.0,
            "usd_charged": 1.5,
            "usd_counted": 1.5,
            "started_at": STARTED,
            "ended_at": ENDED,
            "request_id": "req-1",
            "marker": "s01-a1",
            "release_reason": None,
        }

    def test_a_released_call_says_why(self) -> None:
        entry = a_call(state="released", settled_usd=0.0, reason="released at session end (other)")

        assert call_document(entry)["release_reason"] == "released at session end (other)"

    def test_a_call_that_was_not_released_has_no_reason_to_say(self) -> None:
        assert call_document(a_call(state="orphaned", reason="no reply"))["release_reason"] is None

    def test_a_call_that_is_only_held_has_no_charge_and_counts_at_its_reserve(self) -> None:
        document = call_document(a_call(state="pending"))

        assert document["usd_charged"] is None
        assert document["usd_counted"] == 2.0
        assert document["ended_at"] is None
        assert document["request_id"] is None
        assert document["marker"] is None


class TestTotals:
    def test_the_money_of_the_calls_shown_is_split_into_reserved_charged_and_held(self) -> None:
        shown = [
            a_call("a", state="verified", verified_usd=1.5),
            a_call("b", state="pending", usd_reserved=3.0),
            a_call("c", state="released", settled_usd=0.0),
        ]

        totals = totals_of(shown, 7)

        assert (totals.shown, totals.of) == (3, 7)
        assert (totals.reserved_usd, totals.charged_usd, totals.held_usd) == (7.0, 1.5, 3.0)

    @pytest.mark.parametrize(
        ("first", "second", "field"),
        [
            ({"usd_reserved": 0.1}, {"usd_reserved": 0.2}, "reserved_usd"),
            (
                {"state": "verified", "verified_usd": 0.1},
                {"state": "verified", "verified_usd": 0.2},
                "charged_usd",
            ),
            (
                {"state": "pending", "usd_reserved": 0.1},
                {"state": "pending", "usd_reserved": 0.2},
                "held_usd",
            ),
        ],
        ids=["reserved", "charged", "held"],
    )
    def test_sums_carry_no_float_noise(
        self, first: dict[str, object], second: dict[str, object], field: str
    ) -> None:
        shown = [a_call("a", **first), a_call("b", **second)]

        assert getattr(totals_of(shown, 2), field) == 0.3

    def test_nothing_shown_adds_up_to_nothing(self) -> None:
        totals = totals_of([], 4)

        assert (totals.shown, totals.of, totals.reserved_usd) == (0, 4, 0.0)
        assert [type(n) for n in (totals.reserved_usd, totals.charged_usd, totals.held_usd)] == [
            float,
            float,
            float,
        ]
        assert totals_line(totals) == (
            "0 of 4 call(s) shown: reserved $0.00, charged $0.00, held $0.00"
        )

    def test_the_line_says_how_many_of_how_many_and_the_three_sums(self) -> None:
        shown = [a_call("a", state="verified", verified_usd=1.5), a_call("b", state="pending")]

        assert totals_line(totals_of(shown, 5)) == (
            "2 of 5 call(s) shown: reserved $4.00, charged $1.50, held $2.00"
        )


class TestListing:
    def test_the_calls_follow_in_the_order_given_and_the_totals_come_last(self) -> None:
        shown = [a_call("b"), a_call("a")]

        lines = listing_text(shown, 2).splitlines()

        assert [line.split("  ")[0] for line in lines[:2]] == ["b", "a"]
        assert lines[2] == "2 of 2 call(s) shown: reserved $4.00, charged $0.00, held $4.00"

    def test_nothing_to_show_is_said_in_a_line_of_its_own(self) -> None:
        assert listing_text([], 3).splitlines() == [
            "no call matches",
            "0 of 3 call(s) shown: reserved $0.00, charged $0.00, held $0.00",
        ]

    def test_the_document_holds_the_calls_and_the_totals(self) -> None:
        document = listing_document([a_call("a")], 9)

        assert document == {
            "calls": [call_document(a_call("a"))],
            "totals": {
                "shown": 1,
                "of": 9,
                "reserved_usd": 2.0,
                "charged_usd": 0.0,
                "held_usd": 2.0,
            },
        }


CALLS = (
    a_call("a", state="pending"),
    a_call("b", state="verified"),
    a_call("c", state="pending", started_at=NOON - 86400),
)


def kept(wanted: CallFilter, day_of: DayOf = utc_day) -> list[str]:
    return [call.tool_use_id for call in CALLS if wanted.keeps(call, day_of)]


class TestCallFilter:
    def test_a_filter_with_nothing_set_keeps_every_call(self) -> None:
        assert kept(CallFilter()) == ["a", "b", "c"]

    def test_a_state_keeps_the_calls_in_it(self) -> None:
        assert kept(CallFilter(state="pending")) == ["a", "c"]

    def test_a_state_no_call_is_in_keeps_none(self) -> None:
        assert kept(CallFilter(state="refused")) == []

    def test_a_day_keeps_the_calls_that_began_on_it_or_later(self) -> None:
        assert kept(CallFilter(since="2026-10-24")) == ["a", "b"]

    def test_the_day_before_the_first_call_keeps_them_all(self) -> None:
        assert kept(CallFilter(since="2026-10-23")) == ["a", "b", "c"]

    def test_a_day_after_the_last_call_keeps_none(self) -> None:
        assert kept(CallFilter(since="2026-10-25")) == []

    def test_a_state_and_a_day_must_both_hold(self) -> None:
        assert kept(CallFilter(state="pending", since="2026-10-24")) == ["a"]

    @pytest.mark.parametrize(
        ("seconds", "since", "expected"),
        [
            (NOON - 12 * 3600 - 1, "2026-10-24", False),
            (NOON - 12 * 3600, "2026-10-24", True),
            (NOON + 12 * 3600 - 1, "2026-10-24", True),
        ],
        ids=["last second of the day before", "first second of the day", "last second of the day"],
    )
    def test_the_boundary_of_a_day_is_the_second_it_begins(
        self, seconds: float, since: str, expected: bool
    ) -> None:
        call = a_call(started_at=seconds)

        assert CallFilter(since=since).keeps(call, utc_day) is expected

    def test_a_call_counts_by_the_day_it_began_not_the_day_it_ended(self) -> None:
        overnight = a_call(started_at=NOON - 12 * 3600 - 1, ended_at=NOON - 12 * 3600 + 30)

        assert not CallFilter(since="2026-10-24").keeps(overnight, utc_day)

    def test_the_day_is_cut_by_the_rule_the_caller_gives_not_by_utc(self) -> None:
        # 20:00 UTC on the 24th is already the 25th where the day is nine hours ahead.
        evening = a_call(started_at=NOON + 8 * 3600)

        assert CallFilter(since="2026-10-25").keeps(evening, lambda t: utc_day(t + 9 * 3600))
        assert not CallFilter(since="2026-10-25").keeps(evening, utc_day)
