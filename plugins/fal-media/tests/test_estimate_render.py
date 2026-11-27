"""How estimates are shown: the text blocks, the total, the JSON documents, the old-rows notice."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest
from fal_price_docs import fact_named
from falkit import estimate_render
from falkit.estimate import Estimate, StaleFact
from falkit.estimate_render import (
    Outcome,
    Priced,
    Totals,
    Unpriced,
    estimate_document,
    outcome_text,
    plan_document,
    plan_text,
    stale_notice,
    total_text,
    totals_of,
)

CLIP = Estimate(
    endpoint="vendor/clip",
    model="toy",
    expected_usd=1.892,
    worst_case_usd=1.9866,
    lines=("4 s x $0.473 per second (720p) = $1.892",),
    asks=(),
    facts=(fact_named("toy:usd_per_second.720p"),),
    stale=(),
)
OLD_ROW = StaleFact(fact_named("toy:usd_per_second.720p", date(2026, 1, 1)), 296)
OTHER_OLD_ROW = StaleFact(fact_named("toy:default_resolution", date(2026, 2, 1)), 265)


def estimate_with(**changes: object) -> Estimate:
    return dataclasses.replace(CLIP, **changes)  # type: ignore[arg-type]


def priced(name: str = "vendor/clip", **changes: object) -> Priced:
    return Priced(name, estimate_with(**changes))


NO_PRICE = Unpriced("bed", "fal-ai/unknown", "no price rule for the endpoint 'fal-ai/unknown'")


class TestOutcomeText:
    def test_a_priced_request_shows_its_working_and_both_prices(self) -> None:
        assert outcome_text(priced()) == (
            "vendor/clip\n"
            "  4 s x $0.473 per second (720p) = $1.892\n"
            "  expected $1.892, worst case $1.9866\n"
            "  price: https://fal.ai/x, read 2026-10-24\n"
        )

    def test_a_named_request_shows_its_name_before_the_endpoint(self) -> None:
        assert outcome_text(priced("s01")).splitlines()[0] == "s01  vendor/clip"

    def test_the_working_keeps_its_order_and_the_questions_follow_the_price(self) -> None:
        shown = outcome_text(
            priced(lines=("first", "second"), asks=("why one", "why two"))
        ).splitlines()

        assert shown[1:] == [
            "  first",
            "  second",
            "  expected $1.892, worst case $1.9866",
            "  price: https://fal.ai/x, read 2026-10-24",
            "  ask: why one",
            "  ask: why two",
        ]

    @pytest.mark.parametrize(
        ("expected", "worst", "shown"),
        [
            (0.0, 0.0, "expected $0.00, worst case $0.00"),
            (0.0039, 0.004095, "expected $0.0039, worst case $0.004095"),
            (0.8, 0.84, "expected $0.80, worst case $0.84"),
            (12.0, 12.6, "expected $12.00, worst case $12.60"),
        ],
    )
    def test_money_keeps_its_cents_and_the_digits_below_a_cent(
        self, expected: float, worst: float, shown: str
    ) -> None:
        block = outcome_text(priced(expected_usd=expected, worst_case_usd=worst, lines=()))

        assert block.splitlines()[1] == f"  {shown}"

    def test_a_request_that_cannot_be_priced_says_why(self) -> None:
        assert outcome_text(NO_PRICE) == (
            "bed  fal-ai/unknown\n"
            "  cannot be priced: no price rule for the endpoint 'fal-ai/unknown'\n"
        )

    def test_text_made_of_data_is_folded_to_printable_lines(self) -> None:
        block = outcome_text(
            Priced(
                "a\nb\x1b[31m",
                estimate_with(lines=("x\ny",), asks=("p\x1b[0m",)),
            )
        )

        assert "\x1b" not in block
        assert block.splitlines() == [
            "a b?[31m  vendor/clip",
            "  x y",
            "  expected $1.892, worst case $1.9866",
            "  price: https://fal.ai/x, read 2026-10-24",
            "  ask: p?[0m",
        ]

    def test_a_problem_made_of_data_is_folded_too(self) -> None:
        block = outcome_text(Unpriced("n\x07", "e\x1b[2m", "bad\nvalue\x1b[1m"))

        assert block.splitlines() == ["n?  e?[2m", "  cannot be priced: bad value?[1m"]

    def test_the_endpoint_of_a_priced_request_is_folded_too(self) -> None:
        block = outcome_text(Priced("s", estimate_with(endpoint="vendor/c\x1blip")))

        assert block.splitlines()[0] == "s  vendor/c?lip"


class TestPriceSources:
    def test_a_source_shared_by_two_rows_is_named_once(self) -> None:
        facts = (fact_named("toy:usd_per_second.720p"), fact_named("toy:usd_per_second.1080p"))

        shown = outcome_text(priced(facts=facts)).splitlines()

        assert shown.count("  price: https://fal.ai/x, read 2026-10-24") == 1

    def test_two_sources_or_two_days_are_two_lines(self) -> None:
        facts = (
            fact_named("toy:usd_per_second.720p"),
            fact_named("toy:usd_per_second.1080p", date(2026, 11, 1)),
        )

        shown = outcome_text(priced(facts=facts)).splitlines()

        assert [line for line in shown if line.startswith("  price:")] == [
            "  price: https://fal.ai/x, read 2026-10-24",
            "  price: https://fal.ai/x, read 2026-11-01",
        ]

    def test_a_row_that_is_not_money_names_no_source(self) -> None:
        shown = outcome_text(priced(facts=(fact_named("toy:default_resolution"),)))

        assert "price:" not in shown

    def test_the_document_groups_the_fact_ids_by_source(self) -> None:
        facts = (fact_named("toy:usd_per_second.720p"), fact_named("toy:usd_per_second.1080p"))

        document = estimate_document(estimate_with(facts=facts))

        assert document["sources"] == [
            {
                "facts": ["toy:usd_per_second.720p", "toy:usd_per_second.1080p"],
                "source_url": "https://fal.ai/x",
                "verified_on": "2026-10-24",
            }
        ]


class TestTotals:
    def test_the_prices_of_the_priced_requests_are_added_up(self) -> None:
        outcomes: list[Outcome] = [
            priced("a", expected_usd=0.1, worst_case_usd=0.105),
            priced("b", expected_usd=0.2, worst_case_usd=0.21),
            priced("c", expected_usd=1.0, worst_case_usd=1.05),
        ]

        totals = totals_of(outcomes)

        assert totals == Totals(requests=3, priced=3, expected_usd=1.3, worst_case_usd=1.365)

    def test_float_noise_does_not_reach_the_total(self) -> None:
        outcomes: list[Outcome] = [
            priced("a", expected_usd=0.1, worst_case_usd=0.1),
            priced("b", expected_usd=0.2, worst_case_usd=0.2),
        ]

        totals = totals_of(outcomes)

        assert (totals.expected_usd, totals.worst_case_usd) == (0.3, 0.3)

    def test_a_request_without_a_price_is_counted_but_adds_nothing(self) -> None:
        totals = totals_of([priced(), NO_PRICE])

        assert (totals.requests, totals.priced, totals.unpriced) == (2, 1, 1)
        assert totals.expected_usd == 1.892

    def test_nothing_priced_totals_zero(self) -> None:
        totals = totals_of([NO_PRICE])

        assert (totals.expected_usd, totals.worst_case_usd, totals.unpriced) == (0.0, 0.0, 1)

    def test_no_requests_total_zero(self) -> None:
        assert totals_of([]) == Totals(0, 0, 0.0, 0.0)


class TestTotalText:
    @pytest.mark.parametrize(
        ("totals", "scope"),
        [
            (Totals(1, 1, 1.892, 1.9866), "1 request"),
            (Totals(8, 8, 1.892, 1.9866), "8 requests"),
            (Totals(8, 7, 1.892, 1.9866), "7 priced requests (1 cannot be priced)"),
            (Totals(3, 1, 1.892, 1.9866), "1 priced request (2 cannot be priced)"),
            (Totals(2, 0, 1.892, 1.9866), "0 priced requests (2 cannot be priced)"),
        ],
    )
    def test_the_line_counts_what_was_priced(self, totals: Totals, scope: str) -> None:
        assert total_text(totals) == f"total of {scope}: expected $1.892, worst case $1.9866\n"


class TestPlanText:
    def test_blocks_are_told_apart_by_a_blank_line_and_the_total_comes_last(self) -> None:
        shown = plan_text([priced("a"), NO_PRICE])

        assert shown == (
            "a  vendor/clip\n"
            "  4 s x $0.473 per second (720p) = $1.892\n"
            "  expected $1.892, worst case $1.9866\n"
            "  price: https://fal.ai/x, read 2026-10-24\n"
            "\n"
            "bed  fal-ai/unknown\n"
            "  cannot be priced: no price rule for the endpoint 'fal-ai/unknown'\n"
            "\n"
            "total of 1 priced request (1 cannot be priced): expected $1.892, worst case $1.9866\n"
        )

    def test_a_plan_without_requests_still_totals(self) -> None:
        assert plan_text([]) == "total of 0 requests: expected $0.00, worst case $0.00\n"


class TestDocuments:
    def test_an_estimate_becomes_plain_data_with_its_old_rows(self) -> None:
        document = estimate_document(estimate_with(stale=(OLD_ROW,), asks=("sure?",)))

        assert document == {
            "endpoint": "vendor/clip",
            "model": "toy",
            "expected_usd": 1.892,
            "worst_case_usd": 1.9866,
            "lines": ["4 s x $0.473 per second (720p) = $1.892"],
            "asks": ["sure?"],
            "facts": ["toy:usd_per_second.720p"],
            "stale": [
                {
                    "fact": "toy:usd_per_second.720p",
                    "age_days": 296,
                    "verified_on": "2026-01-01",
                    "source_url": "https://fal.ai/x",
                }
            ],
            "sources": [
                {
                    "facts": ["toy:usd_per_second.720p"],
                    "source_url": "https://fal.ai/x",
                    "verified_on": "2026-10-24",
                }
            ],
            "live": None,
        }

    def test_a_plan_lists_every_request_priced_or_not_and_the_totals(self) -> None:
        document = plan_document("plan.json", [priced("a"), NO_PRICE, NO_PRICE])

        assert document["plan"] == "plan.json"
        assert document["requests"] == [
            {
                "id": "a",
                "endpoint": "vendor/clip",
                "estimate": estimate_document(CLIP),
                "problem": None,
            },
            {
                "id": "bed",
                "endpoint": "fal-ai/unknown",
                "estimate": None,
                "problem": "no price rule for the endpoint 'fal-ai/unknown'",
            },
            {
                "id": "bed",
                "endpoint": "fal-ai/unknown",
                "estimate": None,
                "problem": "no price rule for the endpoint 'fal-ai/unknown'",
            },
        ]
        assert document["total"] == {
            "requests": 3,
            "priced": 1,
            "unpriced": 2,
            "expected_usd": 1.892,
            "worst_case_usd": 1.9866,
        }


class TestStaleNotice:
    def test_without_old_rows_there_is_nothing_to_say(self) -> None:
        assert stale_notice([priced(), NO_PRICE]) == ""

    def test_no_outcomes_have_no_notice(self) -> None:
        assert stale_notice([]) == ""

    def test_an_old_row_is_named_with_its_age_its_day_and_its_source(self) -> None:
        assert stale_notice([priced(stale=(OLD_ROW,))]) == (
            "falkit: warning: 1 price row older than 90 days; "
            "check the vendor pages again before relying on the estimate\n"
            "  toy:usd_per_second.720p: 296 days old (checked 2026-01-01), https://fal.ai/x\n"
        )

    def test_a_row_read_by_many_requests_is_named_once_and_rows_keep_their_first_order(
        self,
    ) -> None:
        outcomes: list[Outcome] = [
            priced("a", stale=(OLD_ROW,)),
            priced("b", stale=(OTHER_OLD_ROW, OLD_ROW)),
            priced("c", stale=(OLD_ROW,)),
        ]

        shown = stale_notice(outcomes).splitlines()

        assert shown[0].startswith("falkit: warning: 2 price rows older than 90 days;")
        assert shown[1].startswith("  toy:usd_per_second.720p: 296 days")
        assert shown[2].startswith("  toy:default_resolution: 265 days")

    def test_the_first_age_seen_for_a_row_is_the_one_shown(self) -> None:
        older = StaleFact(OLD_ROW.fact, OLD_ROW.age_days + 1)

        shown = stale_notice([priced("a", stale=(OLD_ROW,)), priced("b", stale=(older,))])

        assert "296 days old" in shown
        assert "297" not in shown

    def test_a_request_without_a_price_brings_no_rows(self) -> None:
        assert stale_notice([NO_PRICE, priced(stale=(OLD_ROW,))]).count("days old") == 1

    def test_the_limit_in_the_text_is_the_one_of_the_configuration(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(estimate_render, "STALE_AFTER_DAYS", 30)

        assert "older than 30 days;" in stale_notice([priced(stale=(OLD_ROW,))])

    def test_text_made_of_data_is_folded_to_printable_lines(self) -> None:
        fact = dataclasses.replace(fact_named("toy:a\nb\x1b[1m"), source_url="https://x/\x1b[2m")
        row = StaleFact(fact, 100)

        shown = stale_notice([priced(stale=(row,))])

        assert "\x1b" not in shown
        assert shown.splitlines()[1] == (
            "  toy:a b?[1m: 100 days old (checked 2026-10-24), https://x/?[2m"
        )
