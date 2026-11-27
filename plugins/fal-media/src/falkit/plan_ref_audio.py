"""Sound passed by `@ref:` that its fetched file shows to be shorter than the endpoint takes."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from falkit.inputs_refs import field_of
from falkit.models import Models, UnknownEndpointError
from falkit.plan_input import references_in
from falkit.plan_status import PlanStatus, StepStatus
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# The fact that holds each audio field's least length; plan check measures local files itself.
AUDIO_MINIMUMS: Mapping[str, str] = {
    "reference_audio_urls": "reference_audio_min_seconds",
    "target_audio_url": "target_audio_min_seconds",
}


def fetched_seconds(item: StepStatus) -> float | None:
    """The length ffprobe measured for the fetched file of the request's best take."""
    chosen = item.chosen
    if chosen is None:
        return None
    for file in chosen.entry.files:
        probe = file.get("probe")
        seconds = probe.get("duration_s") if isinstance(probe, Mapping) else None
        if isinstance(seconds, int | float) and not isinstance(seconds, bool):
            return float(seconds)
    return None


class ShortRefAudio:
    """Finds each `@ref:` in an audio field whose fetched sound is under the endpoint's least."""

    def __init__(self, models: Models) -> None:
        if not isinstance(models, Models):
            raise ValueError(f"models must be Models, got {quoted(models)}")
        self._models = models

    def problems(self, status: PlanStatus) -> dict[str, tuple[str, ...]]:
        """The problems by request id; a request with none is left out."""
        if not isinstance(status, PlanStatus):
            raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
        items = {item.step.id: item for item in status.steps}
        found: dict[str, tuple[str, ...]] = {}
        for item in status.steps:
            own = tuple(
                problem
                for ref in references_in(item.step.input)
                if ref.target in items
                and (problem := self._problem(item, ref.path, ref.text, items[ref.target]))
            )
            if own:
                found[item.step.id] = own
        return found

    def _problem(self, item: StepStatus, path: str, text: str, source: StepStatus) -> str | None:
        fact = AUDIO_MINIMUMS.get(field_of(path))
        least = None if fact is None else self._least(item.step.endpoint, fact)
        seconds = None if least is None else fetched_seconds(source)
        if least is None or seconds is None or seconds >= least:
            return None
        LOG.info("%s: %s lasts %.3f s, under the %g s it needs", item.step.id, text, seconds, least)
        return (
            f"{path} holds {text}, whose fetched sound lasts {seconds:.3f} s, and "
            f"{item.step.endpoint} takes at least {least:g} s; draw {source.step.id} again "
            f"longer, or pad its file to {least:g} s and pass it as a @file:"
        )

    def _least(self, endpoint: str, fact: str) -> float | None:
        try:
            stated = self._models.model_for(endpoint).optional_fact(fact)
        except UnknownEndpointError:
            return None
        return None if stated is None else stated.number()
