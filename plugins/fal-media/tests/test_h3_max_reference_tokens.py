"""The held worst case of an H3 Max reference-to-video request covers the tokens fal reported."""

from __future__ import annotations

import pytest
from falkit.estimate_h3 import H3Rule
from falkit.models import Models

TOKEN_PRICE = 0.02 / 1000
INCLUDED = 4096
RATE_768P = 0.08

# Minimal facts of twelve paid requests, measured 2026-11-12: (aspect, images, seconds, reported).
REPORTED = [
    ("9:16", 6, 6, 10944),
    ("9:16", 4, 5, 7296),
    ("9:16", 7, 8, 12768),
]
REQUESTS = [pytest.param(*row, id=f"{row[1]}img-{n}") for row in REPORTED for n in range(4)]


@pytest.fixture(scope="module")
def rule() -> H3Rule:
    return H3Rule(Models.load().models["h3-max"])


class TestReportedTokens:
    @pytest.mark.parametrize(("aspect", "images", "seconds", "reported"), REQUESTS)
    def test_the_estimate_pays_at_least_the_reported_tokens(
        self, rule: H3Rule, aspect: str, images: int, seconds: int, reported: int
    ) -> None:
        payload = {
            "aspect_ratio": aspect,
            "resolution": "768P",
            "duration": seconds,
            "reference_image_urls": [f"@ref:{n}" for n in range(images)],
        }

        quote = rule.quote(payload)

        floor = seconds * RATE_768P + max(0, reported - INCLUDED) * TOKEN_PRICE
        assert quote.expected_usd >= floor - 1e-9

    @pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "21:9"])
    @pytest.mark.parametrize("resolution", ["480P", "768P", "1080P"])
    def test_a_shape_nobody_measured_is_not_counted_below_the_largest_measured(
        self, rule: H3Rule, aspect: str, resolution: str
    ) -> None:
        payload = {
            "aspect_ratio": aspect,
            "resolution": resolution,
            "duration": 5,
            "reference_image_urls": [f"@ref:{n}" for n in range(7)],
        }

        quote = rule.quote(payload)

        rate = {"480P": 0.05, "768P": 0.08, "1080P": 0.16}[resolution]
        assert quote.expected_usd >= 5 * rate + (7 * 1824 - INCLUDED) * TOKEN_PRICE - 1e-9
