"""What the 21 pinned documents say, held against what the input check reads of a schema."""

from __future__ import annotations

import re
from collections.abc import Mapping

import pytest
from fal_inputs_docs import PRICED, owned_shapes, schema_nodes, shipped_schema
from falkit.inputs_limits import LIMIT_KEYWORDS
from falkit.inputs_refs import takes_url
from falkit.inputs_values import JSON_TYPES
from falkit.schemas_input import Node, as_list, type_names
from falkit.validate import is_number

# What the check reads of a shape, and what a document may carry that it leaves alone.
CHECKED = frozenset(
    {"type", "properties", "required", "items", "additionalProperties", "anyOf", "oneOf"}
    | {"enum", "const"}
    | set(LIMIT_KEYWORDS)
)
# `pattern` is left alone on purpose: H3's target_audio_url states only `\S` (not blank).
LEFT_ALONE = frozenset(
    {"title", "description", "default", "examples", "discriminator", "pattern"}
    | {"x-fal-order-properties", "_fal_ui_field", "ui"}
    | {"x-fal", "deprecated", "max_file_size", "max_pixels"}
    | {"limit_description", "multipleOf"}
)
URL_FIELDS = frozenset(
    {"audio_url", "audio_urls", "end_image_url", "file_url", "image_url", "image_urls"}
    | {"mask_url", "pdf_url", "video_url", "video_urls"}
    | {"middle_image_url", "reference_audio_urls", "reference_image_urls"}
    | {"reference_video_urls", "target_audio_url", "url", "speaker_voice_embedding_file_url"}
    | {"input_image_url", "back_image_url", "left_image_url", "right_image_url", "top_image_url"}
    | {"bottom_image_url", "left_front_image_url", "right_front_image_url", "texture_image_url"}
    | {"texture_image_urls", "model_url", "frontal_image_url", "mask_urls", "pointmap_url"}
)
MENTIONS_A_URL = re.compile(r"\burls?\b|https?://", re.IGNORECASE)

NODES: list[Node] = [
    node for endpoint in PRICED for node in schema_nodes(shipped_schema(endpoint).schema)
]
OWNED = [
    (owner, shape)
    for endpoint in PRICED
    for owner, shape in owned_shapes(shipped_schema(endpoint).schema)
]
USED = frozenset(keyword for node in NODES for keyword in node)


def properties_of(node: Node) -> Node:
    properties = node.get("properties")
    return properties if isinstance(properties, Mapping) else {}


def type_is_fixed(branch: Node) -> bool:
    """Whether the branch has a `type` field that takes one value only."""
    shape = properties_of(branch).get("type")
    return isinstance(shape, Mapping) and "const" in shape


class TestKeywords:
    def test_every_keyword_of_the_documents_is_read_by_the_check_or_known_to_be_left_alone(
        self,
    ) -> None:
        unknown = USED - CHECKED - LEFT_ALONE

        assert unknown == set()

    def test_every_keyword_left_alone_is_still_in_the_documents(self) -> None:
        assert LEFT_ALONE <= USED

    def test_the_limits_the_documents_use_are_the_eight_below(self) -> None:
        assert USED & set(LIMIT_KEYWORDS) == {
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "exclusiveMaximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
        }


class TestValuesOfKeywords:
    def test_every_type_is_one_name_of_the_seven_json_types(self) -> None:
        declared = [node["type"] for node in NODES if "type" in node]

        assert [value for value in declared if value not in JSON_TYPES] == []

    def test_the_documents_use_all_seven_json_type_names(self) -> None:
        names = {name for node in NODES for name in type_names(node)}

        assert names == set(JSON_TYPES)

    def test_every_additional_properties_in_the_documents_is_false(self) -> None:
        closing = {
            repr(node["additionalProperties"]) for node in NODES if "additionalProperties" in node
        }

        assert closing == {"False"}

    @pytest.mark.parametrize("keyword", LIMIT_KEYWORDS)
    def test_a_limit_is_always_a_plain_number(self, keyword: str) -> None:
        bounds = [node[keyword] for node in NODES if keyword in node]

        assert [bound for bound in bounds if not is_number(bound)] == []

    def test_every_list_of_values_has_a_value_in_it(self) -> None:
        listed = [node["enum"] for node in NODES if "enum" in node]

        assert [values for values in listed if not isinstance(values, list) or not values] == []

    def test_every_name_that_is_required_is_a_field_of_its_object(self) -> None:
        missing = [
            name
            for node in NODES
            if "properties" in node
            for name in as_list(node.get("required"))
            if name not in properties_of(node)
        ]

        assert missing == []

    def test_every_one_of_is_told_apart_by_a_fixed_value_of_the_type_field(self) -> None:
        branches = [
            branch
            for node in NODES
            for branch in as_list(node.get("oneOf"))
            if isinstance(branch, Mapping)
        ]

        assert branches
        assert all(type_is_fixed(branch) for branch in branches)


class TestFieldsNamedForAUrl:
    def test_every_text_that_speaks_of_a_url_sits_in_a_field_named_for_one(self) -> None:
        strangers = {
            owner
            for owner, shape in OWNED
            if "string" in type_names(shape)
            and MENTIONS_A_URL.search(f"{shape.get('title', '')} {shape.get('description', '')}")
            and not takes_url(owner)
        }

        assert strangers == set()

    def test_the_fields_that_take_a_reference_are_the_seventeen_named_here(self) -> None:
        assert {owner for owner, _ in OWNED if owner and takes_url(owner)} == URL_FIELDS

    def test_a_field_named_for_a_url_holds_text_or_a_list_of_it(self) -> None:
        kinds = {
            name
            for owner, shape in OWNED
            if owner and takes_url(owner)
            for name in type_names(shape)
        }

        assert kinds == {"string", "array", "null"}
