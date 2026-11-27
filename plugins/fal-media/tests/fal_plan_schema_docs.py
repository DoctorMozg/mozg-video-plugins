"""Pinned schemas in memory for the plan tests: they answer as PinnedSchemas does."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from falkit.schemas_index import NotPinnedError
from falkit.schemas_input import InputSchema

PINNED_ON = date(2026, 10, 24)
AGE_DAYS = 1


def object_schema(
    properties: Mapping[str, object] | None = None,
    *,
    required: Sequence[str] = (),
    open_ended: bool = False,
) -> dict[str, object]:
    """A submit input as fal writes it: an object with properties, closed unless `open_ended`."""
    body: dict[str, object] = {"type": "object", "properties": dict(properties or {})}
    if required:
        body["required"] = list(required)
    if open_ended:
        body["additionalProperties"] = True
    return body


def text_field(*allowed: str) -> dict[str, object]:
    """A string field; with values it is an enum of them, as fal writes a choice."""
    return {"type": "string", "enum": list(allowed)} if allowed else {"type": "string"}


class MemorySchemas:
    """The pinned schemas of some endpoints; `asked` keeps the endpoints read, in order."""

    def __init__(
        self,
        documents: Mapping[str, Mapping[str, object]],
        broken: Mapping[str, Exception] | None = None,
    ) -> None:
        self._documents = dict(documents)
        self._broken = dict(broken or {})
        self.asked: list[str] = []

    def endpoints(self) -> tuple[str, ...]:
        return tuple(sorted({*self._documents, *self._broken}))

    def input_schema(self, endpoint: str) -> InputSchema:
        self.asked.append(endpoint)
        if endpoint in self._broken:
            raise self._broken[endpoint]
        if endpoint not in self._documents:
            raise NotPinnedError(f"no schema is pinned for {endpoint!r}")
        return InputSchema(endpoint, PINNED_ON, AGE_DAYS, self._documents[endpoint])
