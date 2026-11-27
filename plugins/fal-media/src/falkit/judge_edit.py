"""The edit endpoint that repairs a still: what it takes from the picture it repairs."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.plan_schema import PlanSchemas
from falkit.text import quoted

LOG = logging.getLogger(__name__)

EDIT_ENDPOINT = "fal-ai/nano-banana-pro/edit"
# fal's pro edit page names 14 references for the nano-banana family (read 2026-10-25);
# the pinned schema sets no maximum on image_urls.
EDIT_MAX_IMAGES = 14
# The two fields of the picture being repaired that the edit repeats, so its size stays the same.
KEPT_FIELDS = ("aspect_ratio", "resolution")
# Nano Banana 2.1 reasons at `medium` unless told; several pictures to weigh want `high`.
THINKING_ENDPOINT = "google/nano-banana-2.1/edit"
THINKING_FROM_IMAGES = 2


@dataclass(frozen=True)
class EditSettings:
    """The fields the edit repeats from the original, and why any was left out."""

    fields: Mapping[str, object]
    notes: tuple[str, ...] = ()


_AUTO = "auto"


def thinking_fields(endpoint: str, images: int) -> dict[str, object]:
    """`thinking_level: high` for Nano Banana 2.1 when two or more pictures are weighed."""
    if endpoint == THINKING_ENDPOINT and images >= THINKING_FROM_IMAGES:
        return {"thinking_level": "high"}
    return {}


def edit_settings(original: Mapping[str, object], schemas: PlanSchemas) -> EditSettings:
    """Copies the aspect ratio and the resolution when the edit endpoint offers that value."""
    if not isinstance(original, Mapping):
        raise ValueError(f"original must be an input object, got {quoted(original)}")
    schema = schemas.find(EDIT_ENDPOINT)
    fields: dict[str, object] = {}
    notes: list[str] = []
    for name in KEPT_FIELDS:
        value = original.get(name)
        if value is None and name == "aspect_ratio" and schema is not None:
            # Left out, the endpoint decides from the picture; said outright, nothing is guessed.
            value = _AUTO if _AUTO in schema.values(name) else None
        if value is None:
            continue
        if schema is None:
            notes.append(f"{name} {quoted(value)} is not copied: no pinned schema of the edit")
        elif not schema.has_field(name):
            notes.append(
                f"{name} {quoted(value)} is not copied: the edit endpoint has no such field"
            )
        elif schema.values(name) and value not in schema.values(name):
            notes.append(
                f"{name} {quoted(value)} is not copied: the edit endpoint does not offer it"
            )
        else:
            fields[name] = value
    for note in notes:
        LOG.info("%s", note)
    return EditSettings(fields, tuple(notes))
