"""Recipes and specs built from small documents, shared by the tests of platform delivery."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

from dvrkit.deliver_platform import PlatformRecipe, recipe_for
from dvrkit.platform_specs import PlatformSpecs
from platform_docs import load, make_doc, make_row

PLATFORM = "instagram_reels"
DELIVERY_SOURCE = "S30"
# The master of a document needs a row; this one says nothing a recipe reads.
FILLER = make_row("container_formats", value=["mp4"], source_id=DELIVERY_SOURCE)


def row(field: str, value: object, unit: str | None = None, source: str = "S3") -> dict[str, Any]:
    """A row of the field; without a unit it gets the field's first one, or none if it has none."""
    changes: dict[str, object] = {"value": value, "source_id": source}
    if unit is not None:
        changes["unit"] = unit
    return make_row(field, **changes)


def delivery_row(field: str, value: object, unit: str | None = None) -> dict[str, Any]:
    return row(field, value, unit, DELIVERY_SOURCE)


def doc_from(
    platform_rows: Sequence[dict[str, Any]] = (),
    delivery_rows: Sequence[dict[str, Any]] = (),
    platform: str = PLATFORM,
) -> dict[str, Any]:
    """A valid document with copies of these rows for one platform and for the master."""
    doc = make_doc(delivery=copy.deepcopy([FILLER, *delivery_rows]))
    doc["platforms"][platform] = copy.deepcopy(list(platform_rows)) or [
        row("container_formats", ["mp4"])
    ]
    return doc


def specs_from(
    platform_rows: Sequence[dict[str, Any]] = (),
    delivery_rows: Sequence[dict[str, Any]] = (),
    platform: str = PLATFORM,
) -> PlatformSpecs:
    return load(doc_from(platform_rows, delivery_rows, platform))


def recipe_from(
    platform_rows: Sequence[dict[str, Any]] = (),
    delivery_rows: Sequence[dict[str, Any]] = (),
    platform: str = PLATFORM,
) -> PlatformRecipe:
    return recipe_for(specs_from(platform_rows, delivery_rows, platform), platform)
