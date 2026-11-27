"""The rows of a pricing answer, and the quote of an endpoint that the Post hook saved.
UNTESTED against a real MCP answer: the rows are those of fal's REST page.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fal_ledger_docs import FakeClock
from fal_live_docs import save_price
from fal_seen_docs import (
    CLIP,
    MUSIC,
    PRICING,
    SCHEMA,
    clip_body,
    music_body,
    over_time,
    price_row,
    pricing_body,
    saver,
    schema_body,
)
from falkit.errors import FalError
from falkit.seen_prices import (
    PriceRow,
    SavedPrice,
    SavedPrices,
    price_rows,
    read_row,
    row_for,
)
from falkit.seen_store import SeenStore

GOOD = price_row(MUSIC, 0.6, "minutes")
WITHOUT_CURRENCY = {key: value for key, value in GOOD.items() if key != "currency"}


def broken(**changes: object) -> dict[str, object]:
    return {**GOOD, **changes}


@pytest.fixture
def saved(seen_store: SeenStore) -> SavedPrices:
    return SavedPrices(seen_store)


class TestReadingARow:
    def test_a_row_of_the_rest_page_is_read_whole(self) -> None:
        assert read_row(GOOD) == PriceRow(MUSIC, 0.6, "minutes", "USD")

    @pytest.mark.parametrize(
        ("written", "kept"), [("usd", "USD"), (" Usd ", "USD"), ("eur", "EUR"), ("", "")]
    )
    def test_the_currency_is_folded_to_capitals(self, written: str, kept: str) -> None:
        assert read_row(broken(currency=written)) == PriceRow(MUSIC, 0.6, "minutes", kept)

    def test_a_row_with_no_currency_is_in_dollars(self) -> None:
        assert read_row(WITHOUT_CURRENCY) == PriceRow(MUSIC, 0.6, "minutes", "USD")

    def test_the_unit_is_trimmed(self) -> None:
        assert read_row(broken(unit="  1000 tokens\n")) == PriceRow(
            MUSIC, 0.6, "1000 tokens", "USD"
        )

    @pytest.mark.parametrize(("written", "kept"), [(1, 1.0), (0, 0.0), (0.0214, 0.0214)])
    def test_the_price_is_a_number_from_zero(self, written: object, kept: float) -> None:
        found = read_row(broken(unit_price=written))

        assert found is not None
        assert found.unit_price == kept
        assert isinstance(found.unit_price, float)

    @pytest.mark.parametrize(
        "row",
        [
            pytest.param(None, id="none"),
            pytest.param("a row", id="text"),
            pytest.param(5, id="number"),
            pytest.param([GOOD], id="list"),
            pytest.param({}, id="empty"),
            pytest.param(broken(endpoint_id=None), id="endpoint none"),
            pytest.param(broken(endpoint_id=""), id="endpoint empty"),
            pytest.param(broken(endpoint_id="  "), id="endpoint blank"),
            pytest.param(broken(endpoint_id=7), id="endpoint number"),
            pytest.param(broken(unit_price="0.6"), id="price text"),
            pytest.param(broken(unit_price=None), id="price none"),
            pytest.param(broken(unit_price=True), id="price true"),
            pytest.param(broken(unit_price=-0.1), id="price negative"),
            pytest.param(broken(unit_price=float("nan")), id="price nan"),
            pytest.param(broken(unit_price=float("inf")), id="price infinite"),
            pytest.param(broken(unit=None), id="unit none"),
            pytest.param(broken(unit=""), id="unit empty"),
            pytest.param(broken(unit="   "), id="unit blank"),
            pytest.param(broken(unit=60), id="unit number"),
            pytest.param(broken(currency=None), id="currency none"),
            pytest.param(broken(currency=1), id="currency number"),
            pytest.param({k: v for k, v in GOOD.items() if k != "unit_price"}, id="no price"),
            pytest.param({k: v for k, v in GOOD.items() if k != "unit"}, id="no unit"),
            pytest.param({k: v for k, v in GOOD.items() if k != "endpoint_id"}, id="no endpoint"),
        ],
    )
    def test_a_row_that_misses_a_part_or_holds_the_wrong_kind_is_no_row(self, row: object) -> None:
        assert read_row(row) is None


class TestTheRowsOfAnAnswer:
    @pytest.mark.parametrize(
        "body", [pricing_body(GOOD), {"prices": [GOOD]}, [GOOD]], ids=["rest", "short", "bare"]
    )
    def test_the_rows_are_found_in_a_wrapper_or_a_bare_list(self, body: object) -> None:
        assert price_rows(body) == [GOOD]

    @pytest.mark.parametrize(
        "body", [None, "text", 5, {"other": [GOOD]}, {"prices": "x"}, {"prices": {"a": 1}}]
    )
    def test_any_other_shape_has_no_rows(self, body: object) -> None:
        assert price_rows(body) is None

    def test_the_rows_are_a_copy(self) -> None:
        body = pricing_body(GOOD)

        rows = price_rows(body)
        assert rows is not None
        rows.clear()

        assert body["prices"] == [GOOD]

    def test_the_row_of_the_endpoint_is_picked_among_others(self) -> None:
        other = price_row(CLIP, 0.0214, "1000 tokens")

        assert row_for(pricing_body(other, GOOD), MUSIC) == PriceRow(MUSIC, 0.6, "minutes", "USD")

    def test_the_first_good_row_of_the_endpoint_wins(self) -> None:
        body = pricing_body(broken(unit_price="x"), broken(unit_price=0.7), broken(unit_price=0.9))

        found = row_for(body, MUSIC)

        assert found is not None
        assert found.unit_price == 0.7

    @pytest.mark.parametrize("body", [None, "text", pricing_body(), pricing_body(GOOD)])
    def test_no_row_of_the_endpoint_is_none(self, body: object) -> None:
        assert row_for(body, CLIP) is None

    def test_an_id_with_padding_is_another_endpoint(self) -> None:
        assert row_for(pricing_body(broken(endpoint_id=f" {MUSIC} ")), MUSIC) is None

    def test_a_bare_list_serves_too(self) -> None:
        assert row_for([GOOD], MUSIC) is not None


class TestTheSavedQuoteOfAnEndpoint:
    def test_nothing_saved_is_none(self, saved: SavedPrices) -> None:
        assert saved.latest(MUSIC) is None

    def test_the_quote_has_the_row_the_day_and_the_file(
        self, saved: SavedPrices, seen_store: SeenStore
    ) -> None:
        path = seen_store.save(PRICING, MUSIC, music_body())

        assert saved.latest(MUSIC) == SavedPrice(
            PriceRow(MUSIC, 0.6, "minutes", "USD"), date(2026, 10, 24), path.name
        )

    def test_the_newest_answer_wins(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        over_time(saver(seen_store), clock, [music_body(0.5), music_body(0.6), music_body(0.7)])

        found = saved.latest(MUSIC)

        assert found is not None
        assert found.row.unit_price == 0.7

    def test_an_answer_that_is_no_body_is_passed_over(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        over_time(
            lambda item: seen_store.save(PRICING, MUSIC, item[0], item[1]),
            clock,
            [(music_body(0.5), ""), (None, "rate limited")],
        )

        found = saved.latest(MUSIC)

        assert found is not None
        assert found.row.unit_price == 0.5

    def test_an_answer_without_a_row_of_the_endpoint_is_passed_over(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        over_time(saver(seen_store), clock, [music_body(0.5), clip_body(), pricing_body()])

        found = saved.latest(MUSIC)

        assert found is not None
        assert found.row.unit_price == 0.5

    def test_only_answers_without_a_usable_row_is_none(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        over_time(saver(seen_store), clock, [clip_body(), {"prices": "none"}, music_body("free")])

        assert saved.latest(MUSIC) is None

    def test_a_file_of_the_folder_that_is_damaged_is_passed_over(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        older = seen_store.save(PRICING, MUSIC, music_body(0.5))
        clock.now += 1
        newer = seen_store.save(PRICING, MUSIC, music_body(0.9))
        newer.write_text("{ not json", encoding="utf-8")

        found = saved.latest(MUSIC)

        assert found is not None
        assert (found.row.unit_price, found.name) == (0.5, older.name)

    def test_the_quotes_of_other_endpoints_stay_apart(
        self, saved: SavedPrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")

        assert saved.latest(MUSIC) is None

    def test_the_day_is_the_one_the_answer_was_saved_on(
        self, saved: SavedPrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        clock.now += 3 * 86_400
        seen_store.save(PRICING, MUSIC, music_body())

        found = saved.latest(MUSIC)

        assert found is not None
        assert found.day == date(2026, 10, 27)

    def test_a_name_that_is_no_endpoint_is_refused(self, saved: SavedPrices) -> None:
        with pytest.raises(ValueError, match="endpoint"):
            saved.latest("not an endpoint")


class TestWhichEndpointsHaveAQuote:
    def test_none_without_a_store(self, saved: SavedPrices) -> None:
        assert saved.endpoints() == ()

    def test_the_endpoints_with_pricing_answers_come_sorted_and_schemas_are_left_out(
        self, saved: SavedPrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.6, "minutes")
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")
        seen_store.save(SCHEMA, "vendor/only-schema", schema_body("vendor/only-schema"))

        assert saved.endpoints() == (CLIP, MUSIC)

    def test_an_endpoint_whose_answers_are_all_unreadable_is_still_listed(
        self, saved: SavedPrices, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, None, "oops", "not json")

        assert saved.endpoints() == (MUSIC,)
        assert saved.latest(MUSIC) is None


class TestTheDefaultStore:
    def test_the_default_is_the_store_beside_the_ledger(
        self, seen_store: SeenStore, fal_home: Path
    ) -> None:
        save_price(seen_store, MUSIC, 0.6, "minutes")

        found = SavedPrices.at_default_home().latest(MUSIC)

        assert found is not None
        assert found.row.unit_price == 0.6
        assert seen_store.folder == fal_home / "seen"

    def test_a_home_that_is_not_absolute_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FAL_MEDIA_HOME", "relative/home")

        with pytest.raises(FalError, match="FAL_MEDIA_HOME"):
            SavedPrices.at_default_home()
