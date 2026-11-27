"""The bundled price of an endpoint in the unit fal quotes it in, and the data row it stands on."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass

from falkit.estimate_core import usd
from falkit.models import Fact, Model
from falkit.price_units import (
    AUDIO,
    CHARACTERS,
    IMAGE,
    MINUTE,
    TOKENS,
    NotComparableError,
    Rate,
)
from falkit.text import quoted

# The model page lists no frame sizes; these 16:9 ones are what the video tests document. UNTESTED.
SEEDANCE_FRAMES: Mapping[str, tuple[int, int]] = {
    "480p": (864, 496),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
}
# The page's token formula: height x width x seconds x 24 / 1024 tokens.
TOKENS_PER_PIXEL_SECOND = 24 / 1024
SECONDS_PER_MINUTE = 60


@dataclass(frozen=True)
class BundledRate:
    """The bundled price for one unit, the data row it stands on and how it was worked out."""

    rate: Rate
    fact: Fact
    how: str = ""


Adapter = Callable[[Model, Collection[str]], BundledRate]


def _ceiling(model: Model, used: Collection[str]) -> tuple[str, dict[str, Fact]]:
    """The resolution an estimate read, else the default, and the per-second rows by resolution."""
    rates = model.facts_under("usd_per_second.")
    chosen = [name for name, fact in rates.items() if fact.id in used]
    return (chosen[0] if chosen else model.fact("default_resolution").text()), rates


def _minutes_of_seconds(model: Model, used: Collection[str]) -> BundledRate:
    """The per-second rate of a resolution as the price of a minute, the unit seconds share."""
    resolution, rates = _ceiling(model, used)
    if resolution not in rates:
        raise NotComparableError(f"no rate is known for the resolution {quoted(resolution)}")
    fact = rates[resolution]
    per_second = fact.number()
    how = f"{usd(per_second)} per second at {resolution}"
    return BundledRate(Rate(MINUTE, per_second * SECONDS_PER_MINUTE), fact, how)


def _seedance_tokens(model: Model, used: Collection[str]) -> BundledRate:
    """The per-second ceiling of a resolution as the price of 1000 tokens that it implies."""
    resolution, rates = _ceiling(model, used)
    if resolution not in SEEDANCE_FRAMES or resolution not in rates:
        raise NotComparableError(f"no frame size is known for the resolution {quoted(resolution)}")
    width, height = SEEDANCE_FRAMES[resolution]
    fact, per_second = rates[resolution], rates[resolution].number()
    thousand_tokens = width * height * TOKENS_PER_PIXEL_SECOND / 1000
    how = f"{usd(per_second)} per second at {resolution}, as {width}x{height} frames"
    return BundledRate(Rate(TOKENS, per_second / thousand_tokens), fact, how)


def _image_tier(model: Model, used: Collection[str]) -> BundledRate:
    """The price of the default tier, which is the price fal quotes for one image."""
    fact, tier = model.fact("usd_per_image"), model.fact("default_resolution").text()
    prices = fact.numbers()
    if tier not in prices:
        raise NotComparableError(f"the default tier {quoted(tier)} has no price")
    return BundledRate(Rate(IMAGE, prices[tier]), fact, f"the {tier} tier")


def _flat(name: str, per: str) -> Adapter:
    def adapter(model: Model, used: Collection[str]) -> BundledRate:
        fact = model.fact(name)
        return BundledRate(Rate(per, fact.number()), fact)

    return adapter


# Per price rule, the units its price can be put in; a rule missing here has no single price to
# set beside fal's, and a test keeps this complete.
ADAPTERS: Mapping[str, Mapping[str, Adapter]] = {
    "seedance": {TOKENS: _seedance_tokens, MINUTE: _minutes_of_seconds},
    "h3": {MINUTE: _minutes_of_seconds},
    "recast": {MINUTE: _minutes_of_seconds},
    "image_tiers": {IMAGE: _image_tier},
    "per_minute": {MINUTE: _flat("usd_per_minute", MINUTE)},
    "per_1000_chars": {CHARACTERS: _flat("usd_per_1000_chars", CHARACTERS)},
    "per_request": {AUDIO: _flat("usd_per_request", AUDIO)},
    "per_reference_minute": {MINUTE: _flat("usd_per_minute", MINUTE)},
    "lipsync": {MINUTE: _flat("usd_per_minute", MINUTE)},
    "h3_insert": {MINUTE: _minutes_of_seconds},
    "h3_extend": {MINUTE: _minutes_of_seconds},
}


def bundled_rate(model: Model, per: str, used: Iterable[Fact] = ()) -> BundledRate:
    """The model's price for one `per`, the unit fal quoted; `used` are the rows read to price."""
    units = ADAPTERS.get(model.pricing)
    if units is None:
        raise NotComparableError(f"the {model.pricing} price rule has no single price to compare")
    adapter = units.get(per)
    if adapter is None:
        counted = " or per ".join(units)
        raise NotComparableError(f"fal quotes per {per} and the bundled rule counts per {counted}")
    return adapter(model, {fact.id for fact in used})
