"""The request template: which fields it holds, what it holds for them, and that it stays honest."""

from __future__ import annotations

import json
import logging

import pytest
from fal_inputs_docs import (
    ENDPOINT,
    PRICED,
    member_shape,
    sample,
    shipped_schema,
    toy,
)
from fal_plan_docs import parsed, plan
from falkit.inputs import check_input
from falkit.inputs_template import input_template, request_template, template_text
from falkit.models import KINDS, Models
from falkit.schemas_input import InputSchema

STRING = {"type": "string"}
# Written with chr() so that no invisible character sits in the source itself.
BIDI_OVERRIDE = chr(0x202E)
NEXT_LINE = chr(0x85)
MODELS = Models.load()
SHIPPED_KIND = {endpoint: MODELS.model_for(endpoint).kind for endpoint in PRICED}
# A plan cannot request a mesh, so a mesh endpoint has no request template.
PLANNABLE = [endpoint for endpoint in PRICED if SHIPPED_KIND[endpoint] != "mesh"]
MESHES = [endpoint for endpoint in PRICED if SHIPPED_KIND[endpoint] == "mesh"]
PLAIN = toy({"prompt": STRING, "n": {"default": 1}}, required=["prompt"])
SKELETON = {"id": "image-1", "kind": "image", "endpoint": ENDPOINT, "input": {"prompt": None}}


def fill_blanks(schema: InputSchema, values: dict[str, object]) -> dict[str, object]:
    """The template input with a sample of the right shape in place of each null."""
    return {
        name: sample(member_shape(schema.schema, name)) if value is None else value
        for name, value in values.items()
    }


class TestInputTemplate:
    def test_a_required_field_without_a_default_is_null(self) -> None:
        schema = toy({"prompt": STRING}, required=["prompt"])

        assert input_template(schema) == {"prompt": None}

    def test_a_field_that_a_default_is_only_taken_with_comes_as_a_blank(self) -> None:
        loud = {"type": "boolean", "default": False, "description": "Can only be used with prompt."}
        schema = toy({"prompt": STRING, "loud": loud, "seed": {"type": "integer"}})

        assert input_template(schema) == {"prompt": None, "loud": False}

    def test_a_field_with_a_default_holds_it(self) -> None:
        schema = toy({"count": {"type": "integer", "default": 2}, "tone": {"default": "calm"}})

        assert input_template(schema) == {"count": 2, "tone": "calm"}

    def test_a_field_neither_required_nor_defaulted_is_left_out(self) -> None:
        schema = toy({"prompt": STRING, "seed": {"type": "integer"}}, required=["prompt"])

        assert list(input_template(schema)) == ["prompt"]

    def test_a_required_field_with_a_default_holds_the_default(self) -> None:
        schema = toy({"mode": {"type": "string", "default": "fast"}}, required=["mode"])

        assert input_template(schema) == {"mode": "fast"}

    @pytest.mark.parametrize("default", [None, False, 0, "", [], {}])
    def test_a_default_that_looks_empty_is_still_a_default(self, default: object) -> None:
        schema = toy({"x": {"default": default}}, required=["x"])

        assert input_template(schema) == {"x": default}

    def test_a_field_whose_default_is_null_is_listed(self) -> None:
        assert input_template(toy({"seed": {"default": None}})) == {"seed": None}

    def test_the_fields_come_in_the_order_of_fal_then_the_document(self) -> None:
        properties = {
            "a": {"default": 1},
            "b": {"default": 2},
            "c": {"default": 3},
            "d": {"default": 4},
        }
        schema = toy(properties, **{"x-fal-order-properties": ["c", "ghost", "a"]})

        assert list(input_template(schema)) == ["c", "a", "b", "d"]

    def test_a_required_name_the_schema_never_declares_is_a_blank_after_the_rest(self) -> None:
        schema = toy({"a": {"default": 1}}, required=["ghost", "a"])

        assert list(input_template(schema).items()) == [("a", 1), ("ghost", None)]

    def test_required_fields_keep_the_order_of_the_fields_not_the_order_of_the_list(self) -> None:
        schema = toy({"a": STRING, "b": STRING, "c": STRING}, required=["c", "a"])

        assert list(input_template(schema)) == ["a", "c"]

    def test_a_default_is_a_copy_so_editing_the_template_leaves_the_schema_alone(self) -> None:
        schema = toy({"tags": {"type": "array", "default": ["a"]}})

        input_template(schema)["tags"].append("b")  # type: ignore[attr-defined]

        assert input_template(schema) == {"tags": ["a"]}
        assert schema.defaults("tags") == (["a"],)

    def test_a_schema_with_nothing_required_or_defaulted_gives_an_empty_input(self) -> None:
        assert input_template(toy({"a": STRING})) == {}

    @pytest.mark.parametrize("schema", ["x", None, {"properties": {}}, 5])
    def test_something_that_is_not_an_input_schema_is_refused(self, schema: object) -> None:
        with pytest.raises(ValueError, match="schema must be an InputSchema"):
            input_template(schema)  # type: ignore[arg-type]

    def test_the_fields_left_to_fill_in_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        schema = toy({"prompt": STRING, "text": STRING}, required=["prompt", "text"])

        with caplog.at_level(logging.DEBUG, logger="falkit.inputs_template"):
            input_template(schema)

        assert "2 field(s) to fill in: ['prompt', 'text']" in caplog.text


class TestRequestTemplate:
    def test_it_is_a_request_of_the_contract_with_the_four_keys_in_order(self) -> None:
        template = request_template(PLAIN, "image")

        assert list(template) == ["id", "kind", "endpoint", "input"]
        assert template == {
            "id": "image-1",
            "kind": "image",
            "endpoint": ENDPOINT,
            "input": {"prompt": None, "n": 1},
        }

    @pytest.mark.parametrize("kind", KINDS)
    def test_the_id_is_the_kind_and_a_number(self, kind: str) -> None:
        template = request_template(PLAIN, kind)

        assert (template["id"], template["kind"]) == (f"{kind}-1", kind)

    @pytest.mark.parametrize("kind", ["audio", "", "Video", None, 5, ["image"]])
    def test_a_kind_the_contract_does_not_have_is_refused_with_the_four_it_has(
        self, kind: object
    ) -> None:
        with pytest.raises(ValueError, match="kind must be one of video, image, speech, music"):
            request_template(PLAIN, kind)  # type: ignore[arg-type]

    @pytest.mark.parametrize("schema", ["x", None, {"properties": {}}])
    def test_something_that_is_not_an_input_schema_is_refused(self, schema: object) -> None:
        with pytest.raises(ValueError, match="schema must be an InputSchema"):
            request_template(schema, "image")  # type: ignore[arg-type]


class TestTemplateText:
    def test_it_is_indented_json_that_reads_back_as_the_template(self) -> None:
        text = template_text(SKELETON)

        assert json.loads(text) == SKELETON
        assert text.startswith('{\n  "id": "image-1",\n  "kind": "image",\n')

    def test_the_keys_stay_in_the_order_they_were_built(self) -> None:
        keys = list(json.loads(template_text(SKELETON)))

        assert keys == ["id", "kind", "endpoint", "input"]

    def test_null_is_written_as_null_and_the_text_ends_with_one_newline(self) -> None:
        text = template_text(SKELETON)

        assert '"prompt": null' in text
        assert text.endswith("}\n")

    def test_letters_of_other_scripts_are_kept_as_they_are(self) -> None:
        text = template_text({"voice": "Ольга", "note": "café"})

        assert '"Ольга"' in text
        assert '"café"' in text

    def test_a_character_that_could_steer_a_terminal_is_written_as_an_escape(self) -> None:
        value = f"a{BIDI_OVERRIDE}b\x1b[2J{NEXT_LINE}c"
        text = template_text({"x": value})

        assert BIDI_OVERRIDE not in text
        assert "\x1b" not in text
        assert NEXT_LINE not in text
        assert json.loads(text) == {"x": value}

    def test_a_line_break_inside_a_text_stays_an_escape_and_does_not_split_the_line(self) -> None:
        text = template_text({"x": "one\ntwo"})

        assert '"x": "one\\ntwo"' in text


@pytest.mark.parametrize("endpoint", MESHES)
class TestMeshTemplates:
    def test_the_input_holds_every_required_field_and_every_field_with_a_default(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        partners = {schema.needs(name) for name in schema.properties if schema.defaults(name)}
        wanted = [
            name
            for name in schema.ordered_properties
            if name in schema.required or schema.defaults(name) or name in partners
        ]

        assert list(input_template(schema)) == wanted

    def test_a_request_template_is_refused_because_a_plan_cannot_request_a_mesh(
        self, endpoint: str
    ) -> None:
        with pytest.raises(ValueError, match="kind must be one of"):
            request_template(shipped_schema(endpoint), "mesh")


@pytest.mark.parametrize("endpoint", PLANNABLE)
class TestShippedTemplates:
    def test_it_is_a_valid_request_of_the_generation_plan_contract(self, endpoint: str) -> None:
        template = request_template(shipped_schema(endpoint), SHIPPED_KIND[endpoint])

        assert parsed(plan(template)).steps[0].endpoint == endpoint

    def test_it_holds_every_required_field_and_every_field_with_a_default(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        partners = {schema.needs(name) for name in schema.properties if schema.defaults(name)}
        wanted = [
            name
            for name in schema.ordered_properties
            if name in schema.required or schema.defaults(name) or name in partners
        ]

        assert list(input_template(schema)) == wanted

    def test_each_default_is_the_one_the_schema_states(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)
        values = input_template(schema)

        assert all(
            values[name] == schema.defaults(name)[0] for name in values if schema.defaults(name)
        )

    def test_the_check_refuses_it_where_a_value_is_null_and_nowhere_else(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        values = input_template(schema)
        # A null partner of a nullable type is refused where it is needed: at the field it pairs.
        refused = sorted(
            f"input/{name}"
            for name, value in values.items()
            if (value is None and name in schema.required)
            or (value is not None and values.get(schema.needs(name) or "", 0) is None)
        )

        assert sorted(problem.path for problem in check_input(schema, values)) == refused

    def test_the_check_accepts_it_once_the_blanks_are_filled(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)
        filled = fill_blanks(schema, input_template(schema))

        assert [str(problem) for problem in check_input(schema, filled)] == []

    def test_the_filled_request_is_still_a_valid_request_of_the_contract(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        template = request_template(schema, SHIPPED_KIND[endpoint])
        filled = {**template, "input": fill_blanks(schema, input_template(schema))}

        assert parsed(plan(filled)).steps[0].input == filled["input"]


class TestShippedFacts:
    @pytest.mark.parametrize(
        ("endpoint", "values"),
        [
            (
                "fal-ai/nano-banana-pro",
                {
                    "prompt": None,
                    "num_images": 1,
                    "aspect_ratio": "1:1",
                    "output_format": "png",
                    "safety_tolerance": "4",
                    "resolution": "1K",
                    "sync_mode": False,
                    "enable_web_search": False,
                },
            ),
            ("fal-ai/elevenlabs/tts/eleven-v4", {"text": None, "voice": "Rachel"}),
            ("bytedance/seedance-2.5/image-to-video", {"image_url": None, "duration": "auto"}),
        ],
        ids=["image", "speech", "video"],
    )
    def test_the_input_of_an_endpoint_holds_what_the_pinned_document_says(
        self, endpoint: str, values: dict[str, object]
    ) -> None:
        actual = input_template(shipped_schema(endpoint))

        assert {name: actual[name] for name in values} == values

    def test_a_schema_that_requires_nothing_gives_a_template_with_nothing_to_fill_in(
        self,
    ) -> None:
        schema = shipped_schema("bytedance/seedance-2.5/reference-to-video")

        assert None not in input_template(schema).values()

    def test_the_music_template_leaves_the_prompt_its_instrumental_default_needs(self) -> None:
        values = input_template(shipped_schema("fal-ai/elevenlabs/music"))

        assert [name for name, value in values.items() if value is None] == ["prompt"]
