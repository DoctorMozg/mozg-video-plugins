"""Reading a field of an input schema by its path: nesting, requirement, types, order and text."""

from __future__ import annotations

import pytest
from fal_inputs_docs import INPUT, schema_of
from falkit.schemas_input import InputSchema


@pytest.fixture
def schema() -> InputSchema:
    return schema_of(INPUT)


class TestPaths:
    def test_a_field_comes_before_the_fields_inside_it_in_the_order_of_the_document(
        self, schema: InputSchema
    ) -> None:
        assert schema.paths() == (
            "prompt",
            "resolution",
            "aspect_ratio",
            "thinking_level",
            "num_images",
            "music_length_ms",
            "image_size",
            "image_size.width",
            "image_size.height",
            "image_urls",
            "image_urls[]",
            "inputs",
            "inputs[]",
            "inputs[].text",
            "inputs[].voice",
            "composition_plan",
            "composition_plan.sections",
            "composition_plan.sections[]",
            "composition_plan.sections[].duration_ms",
            "composition_plan.chunks",
            "composition_plan.chunks[]",
            "composition_plan.chunks[].duration_ms",
            "seed",
        )

    def test_every_path_is_one_that_has_field_accepts(self, schema: InputSchema) -> None:
        assert all(schema.has_field(path) for path in schema.paths())

    def test_no_path_is_listed_twice(self, schema: InputSchema) -> None:
        assert len(set(schema.paths())) == len(schema.paths())

    def test_a_field_that_two_shapes_both_have_is_listed_once(self) -> None:
        shapes: list[object] = [
            {"properties": {"x": {}, "y": {}}},
            {"properties": {"y": {}, "z": {}}},
        ]
        schema = schema_of({"properties": {"a": {"oneOf": shapes}}})

        assert schema.paths() == ("a", "a.x", "a.y", "a.z")

    def test_the_fields_inside_a_field_that_two_shapes_both_have_are_those_of_both(self) -> None:
        shapes: list[object] = [
            {"properties": {"a": {"properties": {"x": {}}}}},
            {"properties": {"a": {"properties": {"y": {}}}}},
        ]
        schema = schema_of({"properties": {"pair": {"oneOf": shapes}}})

        assert schema.paths() == ("pair", "pair.a", "pair.a.x", "pair.a.y")

    def test_an_array_lists_its_items_even_when_they_hold_no_fields(self) -> None:
        schema = schema_of({"properties": {"tags": {"type": "array", "items": {"type": "string"}}}})

        assert schema.paths() == ("tags", "tags[]")

    def test_an_array_with_no_items_shape_lists_no_items(self) -> None:
        schema = schema_of({"properties": {"tags": {"type": "array"}, "odd": {"items": "x"}}})

        assert schema.paths() == ("tags", "odd")

    def test_a_field_that_is_no_object_schema_is_left_out(self) -> None:
        schema = schema_of({"properties": {"ok": {"type": "string"}, "flag": True}})

        assert schema.paths() == ("ok",)

    @pytest.mark.parametrize("name", ["a.b", "a[]", "a[", "a]", "[]", ".", ""])
    def test_a_field_no_path_can_spell_is_left_out(self, name: str) -> None:
        schema = schema_of({"properties": {"ok": {}, name: {}}})

        assert schema.paths() == ("ok",)

    def test_the_fields_inside_a_field_of_such_a_name_are_left_out_with_it(self) -> None:
        schema = schema_of({"properties": {"a.b": {"properties": {"c": {}}}}})

        assert schema.paths() == ()

    def test_an_array_inside_an_array_lists_the_inner_items_once(self) -> None:
        inner = {"type": "array", "items": {"properties": {"k": {}}}}
        schema = schema_of({"properties": {"grid": {"type": "array", "items": inner}}})

        assert schema.paths() == ("grid", "grid[]")


class TestIsRequired:
    @pytest.fixture
    def nested(self) -> InputSchema:
        node = {
            "required": ["top"],
            "properties": {
                "top": {},
                "loose": {},
                "obj": {"properties": {"k": {}, "m": {}}, "required": ["k"]},
                "rows": {"type": "array", "items": {"properties": {"t": {}}, "required": ["t"]}},
                "pick": {
                    "anyOf": [
                        {"properties": {"x": {}, "y": {}}, "required": ["x"]},
                        {"properties": {"y": {}}, "required": ["y"]},
                        {"type": "null"},
                    ]
                },
            },
        }
        return schema_of(node)

    @pytest.mark.parametrize(
        "path", ["top", "obj.k", "rows[].t", "pick.x", "pick.y"], ids=lambda path: path
    )
    def test_a_field_its_object_lists_is_required(self, nested: InputSchema, path: str) -> None:
        assert nested.is_required(path) is True

    @pytest.mark.parametrize("path", ["loose", "obj.m", "obj", "rows", "pick"])
    def test_a_field_its_object_does_not_list_is_not(self, nested: InputSchema, path: str) -> None:
        assert nested.is_required(path) is False

    def test_the_items_of_an_array_are_not_a_required_field(self, nested: InputSchema) -> None:
        assert nested.is_required("rows[]") is False

    @pytest.mark.parametrize("path", ["missing", "obj.missing", "ghost.k", "rows[].ghost"])
    def test_a_field_that_is_not_there_is_not_required(
        self, nested: InputSchema, path: str
    ) -> None:
        assert nested.is_required(path) is False

    def test_a_name_the_object_lists_counts_even_if_it_declares_no_such_field(
        self,
    ) -> None:
        schema = schema_of({"properties": {"a": {}}, "required": ["ghost"]})

        assert schema.is_required("ghost") is True

    @pytest.mark.parametrize("path", ["", "a..b", "a[", 5, None])
    def test_a_path_that_is_not_field_names_is_refused(
        self, nested: InputSchema, path: object
    ) -> None:
        with pytest.raises(ValueError, match="path must be field names joined by dots"):
            nested.is_required(path)  # type: ignore[arg-type]

    @pytest.mark.parametrize("required", ["top", {"top": 1}, 5, None])
    def test_a_required_that_is_no_list_requires_nothing(self, required: object) -> None:
        schema = schema_of({"properties": {"top": {}}, "required": required})

        assert schema.is_required("top") is False


class TestIsAlwaysRequired:
    @pytest.fixture
    def nested(self) -> InputSchema:
        node = {
            "required": ["top"],
            "properties": {
                "top": {},
                "loose": {},
                "obj": {"properties": {"k": {}, "m": {}}, "required": ["k"]},
                "rows": {"type": "array", "items": {"properties": {"t": {}}, "required": ["t"]}},
                "pick": {
                    "anyOf": [
                        {"properties": {"x": {}, "y": {}}, "required": ["x"]},
                        {"properties": {"y": {}}, "required": ["y"]},
                        {"type": "null"},
                    ]
                },
                "maybe": {
                    "anyOf": [
                        {"type": "object", "properties": {"k": {}}, "required": ["k"]},
                        {"type": "null"},
                    ]
                },
                "bare": {"type": "object", "required": ["k"]},
            },
        }
        return schema_of(node)

    @pytest.mark.parametrize("path", ["top", "obj.k", "rows[].t", "maybe.k"], ids=lambda p: p)
    def test_a_field_every_holder_lists_is_always_required(
        self, nested: InputSchema, path: str
    ) -> None:
        assert nested.is_always_required(path) is True

    @pytest.mark.parametrize("path", ["pick.x", "pick.y"])
    def test_a_field_only_some_variants_list_is_not_always_required(
        self, nested: InputSchema, path: str
    ) -> None:
        assert (nested.is_required(path), nested.is_always_required(path)) == (True, False)

    def test_a_null_shape_holds_no_field_so_it_does_not_make_one_optional(
        self, nested: InputSchema
    ) -> None:
        assert nested.is_always_required("maybe.k") is True

    @pytest.mark.parametrize("path", ["loose", "obj.m", "obj", "rows", "rows[]", "pick"])
    def test_a_field_nobody_lists_is_not_required_at_all(
        self, nested: InputSchema, path: str
    ) -> None:
        assert (nested.is_required(path), nested.is_always_required(path)) == (False, False)

    def test_an_object_that_declares_no_fields_is_no_holder(self, nested: InputSchema) -> None:
        assert nested.is_required("bare.k") is True
        assert nested.is_always_required("bare.k") is False

    @pytest.mark.parametrize("path", ["missing", "obj.missing", "ghost.k", "rows[].ghost"])
    def test_a_field_that_is_not_there_is_not_always_required(
        self, nested: InputSchema, path: str
    ) -> None:
        assert nested.is_always_required(path) is False

    @pytest.mark.parametrize("path", ["", "a..b", "a[", 5, None])
    def test_a_path_that_is_not_field_names_is_refused(
        self, nested: InputSchema, path: object
    ) -> None:
        with pytest.raises(ValueError, match="path must be field names joined by dots"):
            nested.is_always_required(path)  # type: ignore[arg-type]


class TestDescription:
    @pytest.fixture
    def described(self) -> InputSchema:
        node = {
            "properties": {
                "plain": {"type": "string", "description": "A plain field."},
                "nullable": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "description": "Beside.",
                },
                "silent": {"type": "string"},
                "blank": {"type": "string", "description": " \n "},
                "odd": {"type": "string", "description": 5},
                "holder": {
                    "type": "object",
                    "properties": {"inner": {"type": "integer", "description": "Deep."}},
                },
                "rows": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "description": "One row.",
                        "properties": {"n": {"type": "integer", "description": "Count."}},
                    },
                },
                "variant": {
                    "oneOf": [
                        {"properties": {"t": {"description": "First."}}},
                        {"properties": {"t": {"description": "Second."}}},
                    ]
                },
                "late": {
                    "oneOf": [
                        {"properties": {"t": {"type": "string"}}},
                        {"properties": {"t": {"description": "Only here."}}},
                    ]
                },
            }
        }
        return schema_of(node)

    @pytest.mark.parametrize(
        ("path", "text"),
        [
            ("plain", "A plain field."),
            ("nullable", "Beside."),
            ("holder.inner", "Deep."),
            ("rows[]", "One row."),
            ("rows[].n", "Count."),
            ("variant.t", "First."),
            ("late.t", "Only here."),
        ],
    )
    def test_the_text_of_the_field_is_given_as_written(
        self, described: InputSchema, path: str, text: str
    ) -> None:
        assert described.description(path) == text

    @pytest.mark.parametrize(
        "path", ["silent", "blank", "odd", "holder", "missing", "holder.ghost"]
    )
    def test_a_field_with_no_usable_text_has_an_empty_one(
        self, described: InputSchema, path: str
    ) -> None:
        assert described.description(path) == ""

    @pytest.mark.parametrize("path", ["", "a..b", "a[", 5, None])
    def test_a_path_that_is_not_field_names_is_refused(
        self, described: InputSchema, path: object
    ) -> None:
        with pytest.raises(ValueError, match="path must be field names joined by dots"):
            described.description(path)  # type: ignore[arg-type]


class TestTypes:
    @pytest.mark.parametrize(
        ("path", "types"),
        [
            ("prompt", ("string",)),
            ("num_images", ("integer",)),
            ("aspect_ratio", ("string", "null")),
            ("music_length_ms", ("integer", "null")),
            ("image_size", ("object", "string")),
            ("composition_plan", ("object", "null")),
            ("image_urls", ("array",)),
            ("image_urls[]", ("string",)),
            ("inputs[].text", ("string",)),
            ("image_size.width", ("integer",)),
            ("composition_plan.chunks[]", ("object", "null")),
        ],
    )
    def test_the_types_come_in_the_order_the_document_gives_them(
        self, schema: InputSchema, path: str, types: tuple[str, ...]
    ) -> None:
        assert schema.types(path) == types

    def test_a_field_that_is_not_there_has_no_types(self, schema: InputSchema) -> None:
        assert schema.types("video_urls") == ()

    def test_a_field_that_declares_no_type_has_none(self) -> None:
        assert schema_of({"properties": {"a": {"enum": [1]}}}).types("a") == ()

    def test_a_type_written_as_a_list_gives_each_name(self) -> None:
        schema = schema_of({"properties": {"a": {"type": ["string", "null"]}}})

        assert schema.types("a") == ("string", "null")

    def test_a_type_two_shapes_share_is_named_once(self) -> None:
        shapes = [{"type": "string", "maxLength": 5}, {"type": "string", "enum": ["x"]}]

        assert schema_of({"properties": {"a": {"anyOf": shapes}}}).types("a") == ("string",)

    def test_a_type_that_is_no_text_is_left_out(self) -> None:
        schema = schema_of({"properties": {"a": {"type": ["string", 5, None]}, "b": {"type": 5}}})

        assert (schema.types("a"), schema.types("b")) == (("string",), ())


class TestOrderedProperties:
    def test_the_order_of_fals_own_form_comes_first(self) -> None:
        node = {
            "x-fal-order-properties": ["c", "a"],
            "properties": {"a": {}, "b": {}, "c": {}, "d": {}},
        }

        assert schema_of(node).ordered_properties == ("c", "a", "b", "d")

    def test_without_that_keyword_the_order_is_the_documents(self, schema: InputSchema) -> None:
        assert schema.ordered_properties == schema.properties

    def test_a_name_that_is_listed_twice_or_is_no_field_is_left_out(self) -> None:
        node = {
            "x-fal-order-properties": ["b", "ghost", "b", 5, None],
            "properties": {"a": {}, "b": {}},
        }

        assert schema_of(node).ordered_properties == ("b", "a")

    @pytest.mark.parametrize("listed", ["b", {"b": 1}, 5, None])
    def test_an_order_that_is_no_list_is_ignored(self, listed: object) -> None:
        node = {"x-fal-order-properties": listed, "properties": {"a": {}, "b": {}}}

        assert schema_of(node).ordered_properties == ("a", "b")
