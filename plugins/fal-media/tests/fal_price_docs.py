"""Toy price models for the rule tests: round numbers, so each expected price is checked by hand."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import cast

from fal_model_docs import DAY, Doc, document, fact_entry
from falkit.estimate_core import Quote
from falkit.models import Fact, Model, Models

ENDPOINT = "toy/endpoint"


class Measured:
    """Lengths by address; the value may be any junk, since the rule must not trust a source."""

    def __init__(self, known: Mapping[str, object]) -> None:
        self._known = known
        self.asked: list[str] = []

    def seconds_of(self, url: str) -> float | None:
        self.asked.append(url)
        return cast("float | None", self._known.get(url))


def toy_models(
    kind: str,
    pricing: str,
    facts: Mapping[str, object],
    verified: Mapping[str, str] | None = None,
) -> Models:
    """One model, `toy`, with one endpoint; facts are dated 2026-10-24 unless `verified` says."""
    dates = verified or {}
    entry: Doc = {
        "kind": kind,
        "pricing": pricing,
        "endpoints": {ENDPOINT: {"sync_ok": False}},
        "facts": {
            name: fact_entry(value=value, verified_on=dates.get(name, "2026-10-24"))
            for name, value in facts.items()
        },
    }
    return Models.parse(document(models={"toy": entry}))


def toy_model(kind: str, pricing: str, facts: Mapping[str, object]) -> Model:
    return toy_models(kind, pricing, facts).models["toy"]


def fact_named(name: str, verified_on: date = DAY) -> Fact:
    """A data row with this id, for a test that needs a row and no model around it."""
    return Fact(
        id=name,
        value=1.0,
        unit="usd",
        population="one call",
        basis="page",
        source_url="https://fal.ai/x",
        verified_on=verified_on,
        quote="q",
    )


def fact_ids(quote: Quote) -> list[str]:
    """The ids of the data rows a quote read, sorted so a test need not know their order."""
    return sorted(fact.id for fact in quote.facts)


def seedance_facts() -> dict[str, object]:
    return {
        "usd_per_second.480p": 0.2,
        "usd_per_second.720p": 0.5,
        "usd_per_second.1080p": 1.0,
        "default_resolution": "720p",
        "draft_resolution": "480p",
        "video_reference_factor": 0.5,
        "video_reference_seconds": 30,
        "auto_duration_seconds": 30,
    }


def h3_facts() -> dict[str, object]:
    """An H3 Max style model: rates per second, a duration window, reference tokens."""
    return {
        "usd_per_second.480P": 0.05,
        "usd_per_second.768P": 0.08,
        "usd_per_second.1080P": 0.16,
        "default_resolution": "768P",
        "default_duration_seconds": 5,
        "duration_min_seconds": 0.92,
        "duration_max_seconds": 15,
        "reference_tokens_included": 4096,
        "usd_per_1000_reference_tokens": 0.02,
        "reference_image_tokens": 1024,
        "reference_image_tokens_by_shape": {"16:9/1080P": 1824},
        "frame_tokens": 1008,
        "reference_audio_tokens_per_second": 80,
        "reference_audio_max_seconds": 15,
    }


def h3_plain_facts() -> dict[str, object]:
    """A plain H3 style model: rates per second, whole seconds, reference images past five paid."""
    return {
        "usd_per_second.480P": 0.05,
        "usd_per_second.768P": 0.06,
        "usd_per_second.2K": 0.13,
        "usd_per_second.4K": 0.16,
        "default_resolution": "2K",
        "default_duration_seconds": 5,
        "duration_min_seconds": 5,
        "duration_max_seconds": 15,
        "reference_images_free": 5,
        "usd_per_extra_reference_image": 0.08,
    }


def recast_facts() -> dict[str, object]:
    """An H3 Max Recast style model: rates per output second, a window for the source."""
    return {
        "usd_per_second.768P": 0.3,
        "usd_per_second.1080P": 0.45,
        "default_resolution": "1080P",
        "output_seconds_per_source_second": 1,
        "source_min_seconds": 5,
        "source_max_seconds": 30,
    }


def tier_facts() -> dict[str, object]:
    """A nano-banana style model: tiers, a charge per input image, two priced extras."""
    return {
        "usd_per_image": {"1K": 0.1, "2K": 0.15, "4K": 0.3},
        "default_resolution": "1K",
        "usd_per_input_image": 0.01,
        "thinking_high_usd": 0.02,
        "web_search_usd": 0.05,
    }


def table_facts() -> dict[str, object]:
    """A gpt-image-2 style model: price by pixel size and quality, presets, a default of each."""
    return {
        "usd_per_image": {
            "100x100": {"low": 0.1, "medium": 0.2, "high": 0.4},
            "200x200": {"low": 0.2, "medium": 0.4, "high": 0.8},
        },
        "image_size_presets": {"small": "100x100", "big": "200x200", "odd": "300x300"},
        "default_image_size": "small",
        "default_quality": "high",
    }


def chars_facts() -> dict[str, object]:
    return {"usd_per_1000_chars": 0.1, "max_chars": 5000}


def minute_facts() -> dict[str, object]:
    return {"usd_per_minute": 0.8, "max_length_ms": 600000}


def request_facts() -> dict[str, object]:
    return {"usd_per_request": 0.2, "max_seconds_total": 190}


def lipsync_facts() -> dict[str, object]:
    """A sync lip-sync style model: one rate per minute."""
    return {"usd_per_minute": 5}


def insert_facts() -> dict[str, object]:
    """An H3 Max insert style model: rates for the generated scene, reference image tokens."""
    return {
        "usd_per_second.480p": 0.05,
        "usd_per_second.768p": 0.06,
        "default_resolution": "768p",
        "default_duration_seconds": 5,
        "duration_min_seconds": 5,
        "duration_max_seconds": 13,
        "reference_tokens_included": 4096,
        "usd_per_1000_reference_tokens": 0.02,
        "reference_image_tokens": 1024,
    }


def extend_facts() -> dict[str, object]:
    """An H3 Max extend style model: rates per output second, a source window, two outputs."""
    return {
        "usd_per_second.480P": 0.05,
        "usd_per_second.768P": 0.08,
        "usd_per_second.1080P": 0.16,
        "usd_per_second.2K": 0.32,
        "default_resolution": "768P",
        "default_duration_seconds": 5,
        "duration_min_seconds": 0.71,
        "duration_max_seconds": 15,
        "default_output": "extended",
        "continuation_repeat_seconds": 1.625,
        "source_min_seconds": 1.625,
        "source_max_seconds": 60,
    }
