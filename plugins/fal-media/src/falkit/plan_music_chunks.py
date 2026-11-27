"""Lines of a music chunk that the endpoint refuses for their length."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from falkit.models import Models, UnknownEndpointError
from falkit.plan_model import Step

LOG = logging.getLogger(__name__)

LINE_FACT = "chunk_line_max_chars"
_PATH = "input/composition_plan.chunks"


def chunk_line_problems(models: Models, step: Step) -> tuple[str, ...]:
    """One message for each line of a chunk text over the endpoint's limit."""
    try:
        stated = models.model_for(step.endpoint).optional_fact(LINE_FACT)
    except UnknownEndpointError:
        return ()
    plan = step.input.get("composition_plan")
    chunks = plan.get("chunks") if isinstance(plan, Mapping) else None
    if stated is None or not isinstance(chunks, list):
        return ()
    limit = int(stated.number())
    found: list[str] = []
    for index, chunk in enumerate(chunks):
        text = chunk.get("text") if isinstance(chunk, Mapping) else None
        for number, line in enumerate(text.split("\n") if isinstance(text, str) else [], 1):
            if len(line) > limit:
                found.append(
                    f"{_PATH}[{index}].text line {number} has {len(line)} characters, and "
                    f"{step.endpoint} takes at most {limit} in a line of a chunk"
                )
    if found:
        LOG.warning("%s: %d chunk line(s) over %d characters", step.id, len(found), limit)
    return tuple(found)
