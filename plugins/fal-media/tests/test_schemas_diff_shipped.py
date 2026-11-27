"""Edited copies of the shipped documents, held against the differences the function reports."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence

import pytest
from fal_inputs_docs import (
    LIMITED,
    LISTED,
    Json,
    edited,
    edited_at,
    params,
    shipped_schema,
)
from falkit.schemas_diff import KINDS, Kind, SchemaChange, schema_changes

# The kind a row turns into when the two documents swap places.
OPPOSITE: dict[Kind, Kind] = {
    "field_added": "field_removed",
    "field_removed": "field_added",
    "required_gained": "required_lost",
    "required_lost": "required_gained",
    "values_added": "values_removed",
    "values_removed": "values_added",
}


def mirrored(change: SchemaChange) -> SchemaChange:
    return dataclasses.replace(
        change, kind=OPPOSITE.get(change.kind, change.kind), old=change.new, new=change.old
    )


def by_path(changes: Sequence[SchemaChange]) -> list[SchemaChange]:
    return sorted(changes, key=lambda change: (change.path, change.kind, change.keyword))


def new_release(document: Json) -> None:
    """What a new release of nano-banana-pro could do to its input, one change of each kind."""
    fields = document["properties"]
    document["required"] = ["resolution"]
    fields["resolution"]["enum"].append("8K")
    fields["output_format"]["enum"].remove("jpeg")
    fields["num_images"]["default"] = 2
    fields["num_images"]["maximum"] = 8
    fields["seed"]["anyOf"][0]["type"] = "string"
    fields["prompt"]["maxLength"] = 20000
    fields["style_preset"] = {"type": "string", "enum": ["none", "film"], "default": "none"}
    del fields["limit_generations"]


def drop_last_value(shape: Json) -> None:
    if "enum" in shape:
        shape["enum"].pop()


def raise_bound(keyword: str) -> Callable[[Json], None]:
    def raise_it(shape: Json) -> None:
        if keyword in shape:
            shape[keyword] += 1

    return raise_it


ENUMERATED = [
    (endpoint, name)
    for endpoint, name in LISTED
    if any("enum" in shape for shape in shipped_schema(endpoint).alternatives(name))
]


class TestEditedCopiesOfAShippedDocument:
    PINNED = shipped_schema("fal-ai/nano-banana-pro")

    def test_each_kind_of_row_is_found_in_the_order_of_the_new_document(self) -> None:
        released = edited(self.PINNED, new_release)

        assert schema_changes(edited(self.PINNED), released) == (
            SchemaChange("resolution", "required_gained", False, True),
            SchemaChange("resolution", "values_added", (), ("8K",)),
            SchemaChange("output_format", "values_removed", ("jpeg",), ()),
            SchemaChange("num_images", "default_changed", (1,), (2,)),
            SchemaChange("num_images", "limit_changed", (4,), (8,), "maximum"),
            SchemaChange("seed", "type_changed", ("integer", "null"), ("string", "null")),
            SchemaChange("prompt", "required_lost", True, False),
            SchemaChange("prompt", "limit_changed", (50000,), (20000,), "maxLength"),
            SchemaChange("style_preset", "field_added", (), ("string",)),
            SchemaChange("limit_generations", "field_removed", ("boolean",), ()),
        )

    def test_the_rows_cover_every_kind(self) -> None:
        released = edited(self.PINNED, new_release)

        assert {change.kind for change in schema_changes(self.PINNED, released)} == set(KINDS)

    def test_going_back_gives_the_same_rows_turned_around(self) -> None:
        released = edited(self.PINNED, new_release)
        forward = schema_changes(self.PINNED, released)
        back = schema_changes(released, self.PINNED)

        assert by_path(back) == by_path([mirrored(change) for change in forward])

    def test_a_limit_inside_the_items_of_a_list_is_found_at_its_path(self) -> None:
        music = shipped_schema("fal-ai/elevenlabs/music")
        path = "composition_plan.sections[].duration_ms"
        raised = edited_at(music, path, raise_bound("minimum"))

        assert schema_changes(music, raised) == (
            SchemaChange(path, "limit_changed", (3000,), (3001,), "minimum"),
        )

    @pytest.mark.parametrize(("endpoint", "path", "keyword", "bound"), params(LIMITED))
    def test_a_limit_raised_by_one_is_found_once(
        self, endpoint: str, path: str, keyword: str, bound: float
    ) -> None:
        schema = shipped_schema(endpoint)
        raised = edited_at(schema, path, raise_bound(keyword))

        assert schema_changes(schema, raised) == (
            SchemaChange(path, "limit_changed", (bound,), (bound + 1,), keyword),
        )

    @pytest.mark.parametrize(("endpoint", "name"), params(ENUMERATED))
    def test_the_last_value_a_field_lists_dropped_is_found_as_removed(
        self, endpoint: str, name: str
    ) -> None:
        schema = shipped_schema(endpoint)
        last = schema.values(name)[-1]
        dropped = edited_at(schema, name, drop_last_value)

        assert schema_changes(schema, dropped) == (
            SchemaChange(name, "values_removed", (last,), ()),
        )

    @pytest.mark.parametrize(("endpoint", "name"), params(ENUMERATED))
    def test_the_same_value_put_back_is_found_as_added(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        last = schema.values(name)[-1]
        dropped = edited_at(schema, name, drop_last_value)

        assert schema_changes(dropped, schema) == (SchemaChange(name, "values_added", (), (last,)),)
