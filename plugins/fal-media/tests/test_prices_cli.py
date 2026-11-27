"""`falkit prices`: the prices that fal quoted beside the bundled ones, as text or as JSON.
UNTESTED against a real MCP answer: the saved quotes are shaped like the rows of fal's REST page.
"""

from __future__ import annotations

import pytest
from fal_cmd_docs import Result, document_of, objects_at, run
from fal_hook_docs import SPEECH, toy_models
from fal_live_docs import save_price
from fal_seen_docs import (
    CLIP,
    MUSIC,
    PRICING,
    SECRETS,
    all_text,
    music_body,
    price_row,
    pricing_body,
)
from falkit.cli import main
from falkit.models import Models
from falkit.prices_cli import PricesCommand
from falkit.seen_prices import SavedPrices
from falkit.seen_store import SeenStore

ABOVE_LINE = (
    f"ABOVE  {MUSIC}: live $0.90 per minute is 12.5% above bundled $0.80 per minute "
    "(seen 2026-10-24)"
)
EMPTY_NOTE = "No price that fal quoted is saved yet."


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


@pytest.fixture
def prices(seen_store: SeenStore, shipped: Models) -> PricesCommand:
    return PricesCommand(lambda: SavedPrices(seen_store), lambda: shipped)


@pytest.fixture
def toy_prices(seen_store: SeenStore) -> PricesCommand:
    return PricesCommand(lambda: SavedPrices(seen_store), toy_models)


def lines_of(result: Result) -> list[str]:
    return result.out.splitlines()


class TestNothingSaved:
    def test_it_says_how_to_get_a_price_and_succeeds(self, prices: PricesCommand) -> None:
        result = run(prices)

        assert (result.status, result.err) == (0, "")
        assert result.out.startswith(EMPTY_NOTE)
        assert "get_pricing" in result.out

    def test_the_json_has_no_prices(self, prices: PricesCommand) -> None:
        result = run(prices, "--json")

        assert result.status == 0
        assert document_of(result) == {
            "threshold_percent": 5.0,
            "compared": 0,
            "above": 0,
            "prices": [],
        }


class TestTheText:
    def test_a_price_below_the_bundled_one_is_ok(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.6, "minutes")

        result = run(prices)

        assert result.status == 0
        assert lines_of(result) == [
            "Prices that fal quoted, against the bundled data:",
            f"ok     {MUSIC}: live $0.60 per minute is 25% below bundled $0.80 per minute "
            "(seen 2026-10-24)",
            "",
            "No compared price is more than 5% above the bundled one.",
        ]

    def test_a_price_over_the_gap_is_marked_and_ends_the_run_with_status_1(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.9, "minutes")

        result = run(prices)

        assert result.status == 1
        assert lines_of(result) == [
            "Prices that fal quoted, against the bundled data:",
            ABOVE_LINE,
            "",
            "Endpoints more than 5% above the bundled price: 1 of 1 compared.",
        ]

    def test_a_price_within_the_gap_is_not_marked(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.84, "minutes")

        result = run(prices)

        assert result.status == 0
        assert "ok     " in result.out
        assert "5% above bundled $0.80 per minute" in result.out

    @pytest.mark.parametrize("live", [0.1, 0.1000001, 0.0999999])
    def test_a_price_that_differs_by_less_than_a_hundredth_of_a_percent_is_the_same(
        self, toy_prices: PricesCommand, seen_store: SeenStore, live: float
    ) -> None:
        save_price(seen_store, SPEECH, live)

        result = run(toy_prices)

        assert f"ok     {SPEECH}: live $0.10 per 1000 characters is the same as bundled " in (
            result.out
        )

    def test_the_working_of_a_converted_price_is_shown(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")

        result = run(prices)

        assert (
            f"ok     {CLIP}: live $0.0214 per 1000 tokens is 2.27% below bundled $0.021898 per "
            "1000 tokens, counted from $0.473 per second at 720p, as 1280x720 frames "
            "(seen 2026-10-24)"
        ) in result.out

    def test_the_endpoints_come_sorted_and_the_summary_counts_the_ones_above(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.9, "minutes")
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")
        save_price(seen_store, "fal-ai/elevenlabs/tts/eleven-v3", 0.2)

        result = run(prices)

        endpoints = [line.split(": ")[0].split()[-1] for line in lines_of(result)[1:4]]
        assert endpoints == [CLIP, MUSIC, "fal-ai/elevenlabs/tts/eleven-v3"]
        assert lines_of(result)[-1] == (
            "Endpoints more than 5% above the bundled price: 2 of 3 compared."
        )
        assert result.status == 1


class TestWhatIsNotCompared:
    def test_a_unit_that_is_unknown_is_shown_as_fal_wrote_it(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, "megapixels")

        result = run(toy_prices)

        assert result.status == 0
        assert (
            f"--     {SPEECH}: live 0.12 USD per megapixels (seen 2026-10-24); not compared: "
            "the unit 'megapixels' is not one that can be compared"
        ) in result.out
        assert lines_of(result)[-1] == "No saved price could be compared with a bundled one."

    def test_an_endpoint_the_data_does_not_price_is_listed_with_the_reason(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, "vendor/other", 0.5, "image")

        result = run(toy_prices)

        assert (
            "--     vendor/other: live 0.5 USD per image (seen 2026-10-24); not compared: "
            "the bundled data has no price rule for this endpoint"
        ) in result.out

    def test_an_endpoint_whose_answers_hold_no_price_is_listed_too(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        seen_store.save(
            PRICING, SPEECH, None, "rate limited", "the answer is an error or a throttle"
        )

        result = run(toy_prices)

        assert result.status == 0
        assert (
            f"??     {SPEECH}: saved, but no saved answer holds a price row that can be read"
            in result.out
        )

    def test_a_price_in_another_currency_is_not_compared(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.09, currency="EUR")

        assert "not compared: fal quotes it in 'EUR', not in USD" in run(toy_prices).out


class TestTheJson:
    def test_a_compared_price_has_every_figure_and_the_row_it_stands_on(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.9, "minutes")

        result = run(prices, "--json")

        assert result.status == 1
        document = document_of(result)
        assert (document["threshold_percent"], document["above"]) == (5.0, 1)
        assert objects_at(document, "prices") == [
            {
                "endpoint": MUSIC,
                "seen": "2026-10-24",
                "quote": {"unit_price": 0.9, "unit": "minutes", "currency": "USD"},
                "live": {"usd": 0.9, "per": "minute"},
                "bundled": {
                    "usd": 0.8,
                    "per": "minute",
                    "row": "music-v1:usd_per_minute",
                    "verified_on": "2026-10-24",
                    "how": "",
                },
                "percent": 12.5,
                "above": True,
                "reason": "",
            }
        ]

    def test_a_price_that_was_not_compared_has_the_reason_and_no_gap(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, "megapixels")

        (entry,) = objects_at(document_of(run(toy_prices, "--json")), "prices")

        assert entry["quote"] == {"unit_price": 0.12, "unit": "megapixels", "currency": "USD"}
        assert (entry["live"], entry["bundled"], entry["percent"], entry["above"]) == (
            None,
            None,
            None,
            False,
        )
        assert entry["reason"] == "the unit 'megapixels' is not one that can be compared"

    def test_an_endpoint_with_no_readable_price_has_only_the_reason(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, SPEECH, pricing_body())

        (entry,) = objects_at(document_of(run(toy_prices, "--json")), "prices")

        assert entry["endpoint"] == SPEECH
        assert (entry["seen"], entry["quote"]) == (None, None)
        assert entry["reason"] == "no saved answer holds a price row that can be read"

    def test_the_gap_is_given_to_four_places(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.10123456)

        (entry,) = objects_at(document_of(run(toy_prices, "--json")), "prices")

        assert entry["percent"] == 1.2346


class TestWhatIsNeverShown:
    @pytest.mark.parametrize("name", list(SECRETS))
    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    def test_a_credential_inside_a_saved_answer_is_not_printed(
        self, toy_prices: PricesCommand, seen_store: SeenStore, name: str, flags: list[str]
    ) -> None:
        text, hidden = SECRETS[name]
        seen_store.save(PRICING, SPEECH, pricing_body(price_row(SPEECH, 0.12, f"minutes {text}")))

        result = run(toy_prices, *flags)

        assert hidden not in result.out + result.err
        assert SPEECH in result.out

    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    def test_the_key_of_the_environment_is_never_printed(
        self,
        toy_prices: PricesCommand,
        seen_store: SeenStore,
        monkeypatch: pytest.MonkeyPatch,
        flags: list[str],
    ) -> None:
        key = "key-9f8e7d6c5b4a-do-not-print"
        monkeypatch.setenv("FAL_KEY", key)
        save_price(seen_store, SPEECH, 0.12)

        result = run(toy_prices, *flags)

        assert key not in result.out + result.err

    def test_control_characters_of_a_unit_do_not_reach_the_terminal(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, "pixels\x1b[31m\nred")

        text, as_json = run(toy_prices), run(toy_prices, "--json")

        assert "\x1b" not in text.out
        assert "\x1b" not in as_json.out
        assert len(lines_of(text)) == 4
        assert as_json.out.isascii()

    def test_a_very_long_unit_is_cut(
        self, toy_prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, "pixels" + "x" * 500)

        assert "x" * 100 not in run(toy_prices).out


class TestRunning:
    def test_it_writes_nothing_into_the_store(
        self, prices: PricesCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, MUSIC, 0.9, "minutes")
        before = all_text(seen_store.folder)

        run(prices)
        run(prices, "--json")

        assert all_text(seen_store.folder) == before

    def test_the_default_command_reads_the_store_beside_the_ledger(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body(0.9))

        result = run(PricesCommand())

        assert (result.status, result.err) == (1, "")
        assert ABOVE_LINE in result.out

    def test_the_command_line_runs_it_and_returns_its_status(
        self, prices: PricesCommand, seen_store: SeenStore, capsys: pytest.CaptureFixture[str]
    ) -> None:
        save_price(seen_store, MUSIC, 0.9, "minutes")

        status = main(["prices", "--json"], commands=[prices])

        assert status == 1
        assert '"above": 1' in capsys.readouterr().out

    def test_a_home_that_cannot_be_found_is_refused_with_a_status_and_a_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_MEDIA_HOME", "relative/home")

        result = run(PricesCommand())

        assert result.status == 1
        assert "FAL_MEDIA_HOME must be an absolute path" in result.err
