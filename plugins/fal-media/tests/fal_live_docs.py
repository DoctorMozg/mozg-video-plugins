"""Live prices for the tests: saved quotes of fal, and one-model data with round figures."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from fal_model_docs import document, fact_entry, model_entry
from fal_seen_docs import PRICING, price_row, pricing_body
from falkit.estimate import Estimate
from falkit.models import Model, Models
from falkit.price_compare import LiveEstimate
from falkit.seen_store import SeenStore

ENDPOINT = "toy/endpoint"
# The day the test clock stands on, which is the day every saved quote is seen.
SEEN_DAY = "2026-10-24"


def models_with(
    pricing: str, facts: Mapping[str, object], verified: str = SEEN_DAY, endpoint: str = ENDPOINT
) -> Models:
    """One model with the facts given, all verified on one day; no price rule is built from it."""
    entry = model_entry(
        kind="video",
        pricing=pricing,
        endpoints={endpoint: {"sync_ok": True}},
        facts={
            name: fact_entry(value=value, verified_on=verified) for name, value in facts.items()
        },
    )
    return Models.parse(document(models={"toy": entry}))


def model_of(
    pricing: str, facts: Mapping[str, object], verified: str = SEEN_DAY, endpoint: str = ENDPOINT
) -> Model:
    return models_with(pricing, facts, verified, endpoint).models["toy"]


def save_price(
    store: SeenStore,
    endpoint: str,
    unit_price: object,
    unit: object = "1000 characters",
    currency: object = "USD",
) -> Path:
    """Keeps a pricing answer that quotes one row for the endpoint."""
    return store.save(
        PRICING, endpoint, pricing_body(price_row(endpoint, unit_price, unit, currency))
    )


class StubLive:
    """A live-price check that gives one answer and remembers the estimates it was asked about."""

    def __init__(self, answer: LiveEstimate | None) -> None:
        self.answer = answer
        self.asked: list[Estimate] = []

    def estimate_at_live(self, estimate: Estimate) -> LiveEstimate | None:
        self.asked.append(estimate)
        return self.answer


class BrokenLive:
    """A live-price check that fails every time."""

    def estimate_at_live(self, estimate: Estimate) -> LiveEstimate | None:
        raise RuntimeError("the saved prices are gone")
