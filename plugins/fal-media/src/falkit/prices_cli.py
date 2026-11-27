"""The `falkit prices` command: the prices fal quoted, set beside the bundled ones."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.config import LIVE_PRICE_ASK_PERCENT
from falkit.models import Models, ModelsFactory
from falkit.price_compare import LivePrices
from falkit.prices_render import Listed, prices_document, prices_text
from falkit.report_json import to_json
from falkit.seen_prices import SavedPrices

LOG = logging.getLogger(__name__)

SavedFactory = Callable[[], SavedPrices]


class PricesCommand:
    name = "prices"
    summary = "show the prices that fal quoted beside the bundled ones; nothing is sent to fal"

    def __init__(
        self, saved: SavedFactory = SavedPrices.at_default_home, models: ModelsFactory = Models.load
    ) -> None:
        # Both are opened when a run needs them, so a wrong option fails before any file is read.
        self._saved = saved
        self._models = models

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Lists every endpoint whose get_pricing answer the Post hook saved: the price fal "
            "quoted, the bundled price in the same unit, the gap in percent and the day. "
            f"A price more than {LIVE_PRICE_ASK_PERCENT:g}% above the bundled one is marked ABOVE, "
            "makes the guard ask before a billable call, and ends the run with status 1."
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        saved = self._saved()
        prices = LivePrices(saved, self._models())
        items = [Listed(endpoint, prices.compare(endpoint)) for endpoint in saved.endpoints()]
        out.write(to_json(prices_document(items)) if args.json else prices_text(items))
        above = [item.endpoint for item in items if item.above]
        LOG.info("%d saved prices listed, %d above the bundled ones", len(items), len(above))
        return EXIT_FAILED if above else EXIT_OK
