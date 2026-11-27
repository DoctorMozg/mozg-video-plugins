"""The estimator: finds the price rule of an endpoint, prices a request, flags data gone stale."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

from falkit.clock import Today
from falkit.config import STALE_AFTER_DAYS, WORST_CASE_MARGIN
from falkit.estimate_audio import (
    PerCharacterRule,
    PerMinuteRule,
    PerRequestRule,
    ReferenceMinuteRule,
)
from falkit.estimate_core import PRECISION, NoLengths, PriceRule, ReferenceLengths
from falkit.estimate_h3 import H3Rule
from falkit.estimate_h3_edit import ExtendRule, InsertRule
from falkit.estimate_images import ImageAreaRule, ImageTableRule, ImageTierRule
from falkit.estimate_lipsync import LipSyncRule
from falkit.estimate_mesh import (
    HunyuanRule,
    MeshyRiggingRule,
    MeshyRule,
    TrellisRule,
    TripoRule,
    UnitRule,
)
from falkit.estimate_motion import MotionControlRule
from falkit.estimate_post import (
    AudioBlocksRule,
    PerInputSecondRule,
    PerOutputSecondRule,
    UpscalerRule,
)
from falkit.estimate_recast import RecastRule
from falkit.estimate_video import SeedanceRule
from falkit.models import Fact, Model, Models
from falkit.text import quoted
from falkit.validate import require_text

LOG = logging.getLogger(__name__)

RuleFactory = Callable[[Model, ReferenceLengths], PriceRule]


def _from_model_alone(rule: Callable[[Model], PriceRule]) -> RuleFactory:
    """For a rule whose price never depends on the length of a video."""

    def build(model: Model, lengths: ReferenceLengths) -> PriceRule:
        return rule(model)

    return build


# One rule for each way the data file says a model is priced; a test keeps this and PRICINGS equal.
RULES: Mapping[str, RuleFactory] = {
    "seedance": SeedanceRule,
    "h3": H3Rule,
    "recast": RecastRule,
    "image_tiers": _from_model_alone(ImageTierRule),
    "image_table": _from_model_alone(ImageTableRule),
    "per_1000_chars": _from_model_alone(PerCharacterRule),
    "per_minute": _from_model_alone(PerMinuteRule),
    "per_request": _from_model_alone(PerRequestRule),
    "per_reference_minute": ReferenceMinuteRule,
    "lipsync": LipSyncRule,
    "h3_insert": _from_model_alone(InsertRule),
    "h3_extend": ExtendRule,
    "image_area": _from_model_alone(ImageAreaRule),
    "hunyuan_3d": _from_model_alone(HunyuanRule),
    "meshy_mesh": _from_model_alone(MeshyRule),
    "meshy_rigging": _from_model_alone(MeshyRiggingRule),
    "tripo_mesh": _from_model_alone(TripoRule),
    "trellis_mesh": _from_model_alone(TrellisRule),
    "per_unit": _from_model_alone(UnitRule),
    "motion_control": MotionControlRule,
    "per_input_second": PerInputSecondRule,
    "per_output_second": _from_model_alone(PerOutputSecondRule),
    "audio_blocks": AudioBlocksRule,
    "video_upscaler": UpscalerRule,
}


@dataclass(frozen=True)
class StaleFact:
    """A data row an estimate read that is older than the vendor's prices can be trusted."""

    fact: Fact
    age_days: int


@dataclass(frozen=True)
class Estimate:
    """What a request costs by the vendor's stated rates, and what to reserve for it."""

    endpoint: str
    model: str
    expected_usd: float
    worst_case_usd: float
    lines: tuple[str, ...]
    asks: tuple[str, ...]
    facts: tuple[Fact, ...]
    stale: tuple[StaleFact, ...]


class Estimator:
    """Prices requests with the rules built from the price data; `today` decides what is stale."""

    def __init__(
        self, models: Models, today: Today | None = None, lengths: ReferenceLengths | None = None
    ) -> None:
        self._models = models
        self._today = date.today if today is None else today
        self._lengths = NoLengths() if lengths is None else lengths
        known = self._lengths
        # Built for every model now, so a wrong value in the data fails here and not mid-plan.
        self._rules = {
            model.id: RULES[model.pricing](model, known) for model in models.models.values()
        }

    @property
    def lengths(self) -> ReferenceLengths:
        """What this estimator knows about the length of reference videos."""
        return self._lengths

    def with_lengths(self, lengths: ReferenceLengths) -> Estimator:
        """The same price data and day with other known lengths."""
        return Estimator(self._models, self._today, lengths)

    @property
    def models(self) -> Models:
        """The data the prices are read from, so that a caller never holds a second copy."""
        return self._models

    def estimate(self, endpoint: str, payload: Mapping[str, object]) -> Estimate:
        """Prices one request input; an endpoint or input without a price raises UnpricedError."""
        require_text(endpoint, "endpoint")
        if not isinstance(payload, Mapping):
            raise ValueError(f"payload must be an object, got {quoted(payload)}")
        model = self._models.model_for(endpoint)
        quote = self._rules[model.id].quote(payload)
        today = self._today()
        stale = tuple(
            StaleFact(fact, fact.age_days(today)) for fact in quote.facts if fact.is_stale(today)
        )
        if stale:
            LOG.warning(
                "%d of the %d price rows read for %s are older than %d days",
                len(stale),
                len(quote.facts),
                endpoint,
                STALE_AFTER_DAYS,
            )
        estimate = Estimate(
            endpoint=endpoint,
            model=model.id,
            expected_usd=round(quote.expected_usd, PRECISION),
            worst_case_usd=round(quote.expected_usd * WORST_CASE_MARGIN, PRECISION),
            lines=quote.lines,
            asks=quote.asks,
            facts=quote.facts,
            stale=stale,
        )
        LOG.debug(
            "%s priced by %s: expected $%s, worst case $%s",
            endpoint,
            model.id,
            estimate.expected_usd,
            estimate.worst_case_usd,
        )
        return estimate
