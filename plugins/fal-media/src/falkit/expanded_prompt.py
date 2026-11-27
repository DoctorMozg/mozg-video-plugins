"""The prompt an endpoint says it ran, when its own rewriter changed the one it was sent."""

from __future__ import annotations

import json
import logging

LOG = logging.getLogger(__name__)

KEY = "expanded_prompt"
_DEPTH = 6


def expanded_prompt_in(body: str | None) -> str | None:
    """The `expanded_prompt` of a stored answer; None when it has none, or it is null or blank.

    The stored body is cut to fit a ledger row, so one that no longer parses says nothing.
    """
    if not body:
        return None
    try:
        document = json.loads(body)
    except ValueError:
        LOG.info("the stored answer is not whole JSON, so it has no expanded prompt to read")
        return None
    return _found(document, _DEPTH)


def _found(value: object, depth: int) -> str | None:
    if depth < 0:
        return None
    if isinstance(value, dict):
        own = value.get(KEY)
        if isinstance(own, str) and own.strip():
            return own
        children = list(value.values())
    elif isinstance(value, list):
        children = list(value)
    else:
        return None
    return next((hit for child in children if (hit := _found(child, depth - 1)) is not None), None)
