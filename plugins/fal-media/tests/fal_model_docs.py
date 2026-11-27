"""Builders of price data documents for tests: one valid toy file and one-key variations of it."""

from __future__ import annotations

import copy
from datetime import date

Doc = dict[str, object]

DAY = date(2026, 10, 24)
# Marks a key that a test removes from an entry, as None is a value a test may want to set.
MISSING = object()


def fact_entry(**changes: object) -> Doc:
    entry: Doc = {
        "value": 0.5,
        "unit": "usd",
        "population": "one call",
        "basis": "page",
        "source_url": "https://fal.ai/models/vendor/model",
        "verified_on": "2026-10-24",
        "quote": "costs $0.5",
    }
    entry.update(changes)
    return {key: value for key, value in entry.items() if value is not MISSING}


def fact_without(key: str) -> Doc:
    entry = fact_entry(note="how")
    del entry[key]
    return entry


def model_entry(**changes: object) -> Doc:
    entry: Doc = {
        "kind": "image",
        "pricing": "image_tiers",
        "endpoints": {"vendor/model": {"sync_ok": True}, "vendor/model/edit": {"sync_ok": False}},
        "facts": {
            "usd_per_image": fact_entry(value={"1K": 0.04, "2K": 0.059}),
            "default_resolution": fact_entry(value="1K"),
        },
    }
    entry.update(changes)
    return entry


def document(**changes: object) -> Doc:
    result: Doc = {"schema_version": 1, "currency": "USD", "models": {"toy": model_entry()}}
    result.update(changes)
    return result


def with_fact(**changes: object) -> Doc:
    return document(models={"toy": model_entry(facts={"f": fact_entry(**changes)})})


def with_facts(facts: object) -> Doc:
    return document(models={"toy": model_entry(facts=facts)})


def with_endpoints(endpoints: object) -> Doc:
    return document(models={"toy": model_entry(endpoints=endpoints)})


def without(source: Doc, key: str) -> Doc:
    trimmed = copy.deepcopy(source)
    del trimmed[key]
    return trimmed


def arabic_digits(text: str) -> str:
    return text.translate({ord(str(digit)): 0x660 + digit for digit in range(10)})


def table_of_depth(depth: int) -> object:
    value: object = 1.0
    for _ in range(depth):
        value = {"k": value}
    return value
