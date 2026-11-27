"""Keeps the answers of get_pricing and get_model_schema that the Post hook sees.
UNTESTED against real answers: both shapes are read from fal's public pages of 2026-10-25.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Protocol

from falkit.hook_results import read_answer
from falkit.schemas_index import ENDPOINT_ID
from falkit.seen_prices import ENDPOINT_FIELD, PRICES_KEY, price_rows
from falkit.seen_store import PRICING_TOOL, SEEN_TOOLS, SeenStorageError, SeenStore
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# The MCP page of fal allows 1 to 50 comma-separated ids in one get_pricing call.
MAX_ENDPOINTS = 50
# get_pricing takes the ids as an array in this field, one call for several endpoints.
ENDPOINTS_FIELD = "endpoint_ids"
NOT_JSON_NOTE = "the answer holds no JSON object or list"
ERROR_NOTE = "the answer is an error or a throttle, not a body"


class AnswerKeeper(Protocol):
    """What the Post hook needs of a capture: offer it an answer, learn how many were kept."""

    def keep(self, tool: str, tool_input: Mapping[str, object], response: object) -> int: ...


def _candidates(named: object) -> list[str]:
    if isinstance(named, str):
        return named.split(",")
    if isinstance(named, list):
        return [item for item in named if isinstance(item, str)]
    return []


def endpoints_named(tool_input: Mapping[str, object]) -> list[str]:
    """The ids of `endpoint_id` and `endpoint_ids`, in order and once each; a malformed id is
    dropped.
    """
    candidates = _candidates(tool_input.get(ENDPOINT_FIELD)) + _candidates(
        tool_input.get(ENDPOINTS_FIELD)
    )
    found: list[str] = []
    for candidate in (item.strip() for item in candidates):
        if not candidate or candidate in found:
            continue
        if ENDPOINT_ID.fullmatch(candidate):
            found.append(candidate)
        else:
            LOG.warning("%s is not an endpoint id and is not kept", quoted(candidate))
    if len(found) > MAX_ENDPOINTS:
        LOG.warning("%d endpoints named, only the first %d are kept", len(found), MAX_ENDPOINTS)
    return found[:MAX_ENDPOINTS]


class AnswerCapture:
    """Saves each answer under the endpoint it is about; what cannot be told apart is dropped."""

    def __init__(self, store: SeenStore) -> None:
        self._store = store

    def keep(self, tool: str, tool_input: Mapping[str, object], response: object) -> int:
        """Saves the answer of one call of a kept tool; returns how many files it made."""
        if tool not in SEEN_TOOLS:
            raise ValueError(f"tool must be one of {', '.join(SEEN_TOOLS)}, got {quoted(tool)}")
        if not isinstance(tool_input, Mapping):
            raise ValueError(f"tool_input must be a mapping, got {quoted(tool_input)}")
        endpoints = endpoints_named(tool_input)
        if not endpoints:
            LOG.info("the %s call names no endpoint, so its answer is not kept", tool)
            return 0
        text, body = read_answer(response)
        if body is None:
            return self._unread(tool, endpoints, text, NOT_JSON_NOTE)
        if _is_error(body):
            return self._unread(tool, endpoints, json.dumps(body), ERROR_NOTE)
        if len(endpoints) == 1:
            return self._save(tool, endpoints[0], body)
        return self._split(tool, endpoints, body)

    def _unread(self, tool: str, endpoints: list[str], text: str, note: str) -> int:
        """A text and not a body: kept only when it is plain whose answer it is."""
        if not text.strip():
            LOG.info("the %s answer is empty and is not kept", tool)
            return 0
        if len(endpoints) > 1:
            LOG.warning("a %s answer for %d endpoints is no body, dropped", tool, len(endpoints))
            return 0
        return self._save(tool, endpoints[0], None, text, note)

    def _split(self, tool: str, endpoints: list[str], body: object) -> int:
        """One answer for several endpoints: only price rows can be told apart by endpoint."""
        rows = price_rows(body) if tool == PRICING_TOOL else None
        if rows is None:
            LOG.warning(
                "a %s answer for %d endpoints cannot be split, dropped", tool, len(endpoints)
            )
            return 0
        note = f"the rows of an answer for {len(endpoints)} endpoints, split by {ENDPOINT_FIELD}"
        kept = 0
        for endpoint in endpoints:
            mine = [row for row in rows if _is_row_of(row, endpoint)]
            if mine:
                kept += self._save(tool, endpoint, {PRICES_KEY: mine}, note=note)
            else:
                LOG.info("the %s answer holds no row for %s", tool, endpoint)
        return kept

    def _save(
        self, tool: str, endpoint: str, body: object | None, raw: str = "", note: str = ""
    ) -> int:
        try:
            self._store.save(tool, endpoint, body, raw, note)
        except SeenStorageError as error:
            LOG.warning("the %s answer for %s could not be saved: %s", tool, endpoint, error)
            return 0
        return 1


def _is_row_of(row: object, endpoint: str) -> bool:
    return isinstance(row, Mapping) and row.get(ENDPOINT_FIELD) == endpoint


def _is_error(body: object) -> bool:
    """A throttle carries retry_after_seconds and a failure an error; neither is a body."""
    return isinstance(body, Mapping) and (bool(body.get("error")) or "retry_after_seconds" in body)
