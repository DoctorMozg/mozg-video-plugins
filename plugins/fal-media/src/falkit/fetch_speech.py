"""The speech check that `falkit fetch --plan` runs on a fetched H3 take."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from falkit.fetch_process import ToolMissingError
from falkit.judge_context import load_context
from falkit.ledger_cli_write import Refusal
from falkit.measure_speech import SpeechMeasure, SpeechTools, speech_text
from falkit.ml_packages import MissingPackageError
from falkit.ml_weights import WeightsError
from falkit.models import Models, UnpricedError
from falkit.plan_sources import PlanSources

LOG = logging.getLogger(__name__)

# H3 and H3 Max lay their own soundtrack under a clip, whatever the prompt asks of it.
OWN_SOUND_PRICING = "h3"


def makes_own_sound(models: Models, endpoint: str) -> bool:
    try:
        return models.model_for(endpoint).pricing == OWN_SOUND_PRICING
    except UnpricedError:
        return False


@dataclass(frozen=True)
class StepSpeechCheck:
    """Reads the talk in a request's chosen take, so unplanned babble is flagged at the fetch."""

    sources: PlanSources
    tools: SpeechTools = field(default_factory=SpeechTools)

    def text_for(self, plan: Path, step_id: str) -> str | None:
        """None where the request's model makes no sound of its own; else the reading, or a line
        saying why it was skipped. A check that cannot run never fails the fetch."""
        try:
            ctx = load_context(self.sources, plan, step_id, self.sources.journal)
            if not makes_own_sound(ctx.sources.models(), ctx.step.endpoint):
                return None
            return speech_text(SpeechMeasure(ctx, self.tools).run())
        except (Refusal, MissingPackageError, WeightsError, ToolMissingError) as error:
            LOG.warning("speech check of %s skipped: %s", step_id, error)
            return (
                f"speech check skipped: {error}; run `falkit measure speech PLAN --step "
                f"{step_id}` when it can"
            )
