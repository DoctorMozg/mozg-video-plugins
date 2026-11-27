"""Builders of tools data documents for the tests of the tools table."""

from __future__ import annotations

import copy

MISSING = object()


def row(**changes: object) -> dict[str, object]:
    """One valid tool row with the given fields changed; MISSING removes a field."""
    body: dict[str, object] = {
        "class": "free",
        "source": "docs",
        "verified_on": "2026-10-24",
        "note": "Reads something.",
    }
    return _changed(body, changes)


def document(**changes: object) -> dict[str, object]:
    """A valid tools data document with the given top-level fields changed."""
    body: dict[str, object] = {
        "schema_version": 1,
        "sources": {"docs": {"url": "https://example.com/mcp", "title": "The docs page"}},
        "tools": {"search_models": row(), "run_model": row(**{"class": "billable"})},
    }
    return _changed(body, changes)


def with_tool(name: str, tool_row: object) -> dict[str, object]:
    """The valid document plus one more tool row, or that row replaced when the name is there."""
    body = document()
    tools = copy.deepcopy(body["tools"])
    assert isinstance(tools, dict)
    tools[name] = tool_row
    return document(tools=tools)


def with_source(key: str, source: object) -> dict[str, object]:
    body = document()
    sources = copy.deepcopy(body["sources"])
    assert isinstance(sources, dict)
    sources[key] = source
    return document(sources=sources)


def _changed(body: dict[str, object], changes: dict[str, object]) -> dict[str, object]:
    for key, value in changes.items():
        if value is MISSING:
            body.pop(key, None)
        else:
            body[key] = value
    return body
