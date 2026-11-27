"""Fixtures for rates and the rate pack of a language."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from dramakit.evidence import Evidence
from dramakit.rates import Rate, RatePack, Unit
from dramakit.rates_loader import DEFAULT_PATH as RATES_PATH
from dramakit.rates_loader import load_rates, parse_rates

RatesJson = dict[str, Any]


@pytest.fixture
def make_rate(make_evidence: Callable[..., Evidence]) -> Callable[..., Rate]:
    def make(**changes: object) -> Rate:
        fields: dict[str, object] = {
            "id": "tempo.eleven_v3",
            "what": "Words the voice says per second of sound, pauses inside the line included.",
            "unit": Unit.WORDS_PER_SECOND,
            "value": 2.5,
            "evidence": (make_evidence(),),
        }
        return Rate(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_pack(make_rate: Callable[..., Rate]) -> Callable[..., RatePack]:
    def make(**changes: object) -> RatePack:
        base = RatePack(language="en", rates=(make_rate(),))
        return replace(base, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def rates_json() -> Callable[[], RatesJson]:
    """Decoded JSON of a small valid rate pack; a test edits the copy it gets."""

    def make() -> RatesJson:
        return {
            "language": "en",
            "rates": [
                {
                    "id": "density.doctrine",
                    "what": "Spoken words per minute of runtime that the doctrine asks for.",
                    "unit": "words per minute",
                    "low": 60.0,
                    "high": 75.0,
                    "binds": {"language": "en"},
                    "evidence": [
                        {
                            "kind": "theory",
                            "source": "prompt doctrine",
                            "population": "the project owner, a statement of intent",
                            "n": None,
                            "verified_on": "2026-10-19",
                        }
                    ],
                },
                {
                    "id": "tempo.eleven_v3",
                    "what": "Words the voice says per second of sound, pauses included.",
                    "unit": "words per second",
                    "value": 2.5,
                    "low": 1.8,
                    "high": 4.2,
                    "binds": {"voice": "eleven_v3"},
                    "evidence": [
                        {
                            "kind": "measured",
                            "source": "voice benchmark",
                            "population": "14 English lines",
                            "n": 14,
                            "verified_on": None,
                            "note": "pooled over all lines",
                        }
                    ],
                },
            ],
        }

    return make


@pytest.fixture
def small_pack(rates_json: Callable[[], RatesJson]) -> RatePack:
    return parse_rates(rates_json(), "the small pack")


@pytest.fixture(scope="session")
def shipped_pack() -> RatePack:
    return load_rates()


@pytest.fixture(scope="session")
def shipped_rates_text() -> str:
    return RATES_PATH.read_text(encoding="utf-8")
