"""The spend book stops a phase at its limits: runs made, dollars spent, and one dear run."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude.spend_book import (
    MAX_RUN_USD,
    MAX_RUNS,
    MAX_TOTAL_USD,
    SpendBook,
    SpendLimitReached,
)

Fill = Callable[..., SpendBook]


@pytest.fixture
def fill(tmp_path: Path) -> Fill:
    """A book with one run per cost, under the given limits."""

    def build(
        *costs: float, max_runs: int = MAX_RUNS, max_total_usd: float = MAX_TOTAL_USD
    ) -> SpendBook:
        book = SpendBook(tmp_path / "deep" / "spend.jsonl", max_runs, max_total_usd)
        for number, cost in enumerate(costs):
            book.record({"name": f"run{number}", "cost_usd": cost})
        return book

    return build


class TestLimits:
    def test_the_phase_limits_are_fifteen_runs_three_dollars_and_fifty_cents_a_run(self) -> None:
        assert (MAX_RUNS, MAX_TOTAL_USD, MAX_RUN_USD) == (15, 3.0, 0.5)

    def test_an_empty_book_allows_a_run(self, fill: Fill) -> None:
        book = fill()

        book.check()

        assert (book.rows(), book.total_usd()) == ([], 0.0)

    def test_a_book_below_every_limit_allows_a_run(self, fill: Fill) -> None:
        fill(0.2, 0.3, 0.0).check()

    def test_a_run_at_the_per_run_limit_is_not_over_it(self, fill: Fill) -> None:
        fill(MAX_RUN_USD).check()

    def test_the_run_that_made_the_last_allowed_count_ends_the_phase(self, fill: Fill) -> None:
        book = fill(0.0, 0.0, max_runs=2)

        with pytest.raises(SpendLimitReached, match="2 runs are made"):
            book.check()

    def test_the_dollar_limit_ends_the_phase_when_reached(self, fill: Fill) -> None:
        book = fill(0.4, 0.4, max_total_usd=0.8)

        with pytest.raises(SpendLimitReached, match=r"\$0\.8000 is spent"):
            book.check()

    def test_one_run_over_the_per_run_limit_ends_the_phase_by_itself(self, fill: Fill) -> None:
        book = fill(0.0, 0.51, 0.0)

        with pytest.raises(SpendLimitReached, match="run1 cost more than"):
            book.check()


class TestRows:
    def test_a_recorded_run_is_read_back_and_its_folder_is_made(self, fill: Fill) -> None:
        book = fill(0.25)

        assert book.rows() == [{"name": "run0", "cost_usd": 0.25}]

    def test_the_total_adds_the_costs_and_counts_a_row_without_one_as_free(
        self, fill: Fill
    ) -> None:
        book = fill(0.25, 0.5)
        book.record({"name": "no-cost"})

        assert book.total_usd() == pytest.approx(0.75)

    def test_a_second_book_on_the_same_file_sees_the_same_runs(self, fill: Fill) -> None:
        book = fill(0.1, 0.2)

        assert SpendBook(book.path).rows() == book.rows()
