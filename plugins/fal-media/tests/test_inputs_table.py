"""The table of fields: what each cell says, how rows are ordered and laid out, and the notes."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_inputs_docs import DAY, ENDPOINT, PRICED, field, shipped_schema, toy
from falkit.config import STALE_AFTER_DAYS
from falkit.inputs_table import (
    DEFAULT_WIDTH,
    EMPTY,
    HEADINGS,
    IN_A_VARIANT,
    SUMMARY_WIDTH,
    TABLE_VALUES,
    FieldRow,
    field_rows,
    first_sentence,
    legend,
    schema_heading,
    schema_table,
    stale_notice,
    table_text,
)
from falkit.models import Models
from falkit.schemas_input import InputSchema

# Written with chr() so that no invisible character sits in the source itself.
BIDI_OVERRIDE = chr(0x202E)
STRING = {"type": "string"}
NULL = {"type": "null"}
FORM_WITH_DEFAULT_1 = {"type": "object", "properties": {"x": {"type": "integer", "default": 1}}}
FORM_WITH_DEFAULT_2 = {"type": "object", "properties": {"x": {"type": "integer", "default": 2}}}
OBJECT_WITH_K = {"type": "object", "properties": {"k": STRING, "m": STRING}, "required": ["k"]}
ROWS_OF_T = {
    "type": "array",
    "items": {"type": "object", "properties": {"t": {}}, "required": ["t"]},
}
PICK = {
    "oneOf": [
        {"type": "object", "properties": {"x": {}, "y": {}}, "required": ["x", "y"]},
        {"type": "object", "properties": {"x": {}}, "required": ["x"]},
    ]
}
NESTED = toy(
    {"top": STRING, "loose": STRING, "plan": OBJECT_WITH_K, "rows": ROWS_OF_T, "pick": PICK},
    required=["top"],
)
ORDERED = InputSchema(
    ENDPOINT,
    DAY,
    0,
    {
        "type": "object",
        "x-fal-order-properties": ["b", "ghost", "c"],
        "properties": {
            "a": {"type": "object", "properties": {"n": {}}},
            "b": {"type": "array", "items": {"type": "object", "properties": {"m": {}}}},
            "c": {},
        },
    },
)
MODELS = Models.load()
SHIPPED_KIND = {endpoint: MODELS.model_for(endpoint).kind for endpoint in PRICED}


def row_for(schema: InputSchema, path: str) -> FieldRow:
    return next(row for row in field_rows(schema) if row.path == path)


def cell(shape: Mapping[str, object], column: str) -> str:
    """One cell of the row of the field `x`, which has the given shape."""
    return str(getattr(row_for(field(shape), "x"), column))


def at_age(days: int, endpoint: str = ENDPOINT) -> InputSchema:
    return InputSchema(endpoint, DAY, days, {"properties": {"a": STRING}})


class TestFirstSentence:
    @pytest.mark.parametrize(
        ("text", "sentence"),
        [
            ("One. Two.", "One."),
            ("Is it? Yes.", "Is it?"),
            ("Stop! Go.", "Stop!"),
            ("Takes v2.5 of it. Then more.", "Takes v2.5 of it."),
            ("Scales 1.5x. More.", "Scales 1.5x."),
            ("No final stop", "No final stop"),
            ("Ends with a stop.", "Ends with a stop."),
            ("First line\nstill the first. Second.", "First line still the first."),
            ("Done.\nNext line", "Done."),
            ("Tab\tand   spaces. Next", "Tab and spaces."),
            ("Wait... more", "Wait..."),
            ("", ""),
            ("   ", ""),
            ("a\x1b[2Jb. c", "a?[2Jb."),
        ],
    )
    def test_the_text_is_cut_after_its_first_sentence(self, text: str, sentence: str) -> None:
        assert first_sentence(text) == sentence


class TestTypeCell:
    @pytest.mark.parametrize(
        ("shape", "text"),
        [
            (STRING, "string"),
            ({"anyOf": [STRING, NULL]}, "string or null"),
            ({"type": ["integer", "string"]}, "integer or string"),
            ({"anyOf": [STRING, {"type": "string", "enum": ["a"]}]}, "string"),
            ({"type": "array", "items": STRING}, "array"),
            ({}, "any"),
            ({"description": "says nothing about its type"}, "any"),
        ],
    )
    def test_the_types_the_field_may_take_are_named(
        self, shape: Mapping[str, object], text: str
    ) -> None:
        assert cell(shape, "types") == text


class TestRequiredCell:
    @pytest.mark.parametrize(
        ("path", "text"),
        [
            ("top", "yes"),
            ("loose", "no"),
            ("plan", "no"),
            ("plan.k", "yes"),
            ("plan.m", "no"),
            ("rows", "no"),
            ("rows[]", EMPTY),
            ("rows[].t", "yes"),
            ("pick", "no"),
            ("pick.x", "yes"),
            ("pick.y", IN_A_VARIANT),
        ],
    )
    def test_a_field_is_required_in_its_parent_or_in_some_forms_of_it(
        self, path: str, text: str
    ) -> None:
        assert row_for(NESTED, path).required == text


class TestDefaultCell:
    @pytest.mark.parametrize(
        ("default", "text"),
        [
            (0, "0"),
            (2.5, "2.5"),
            (False, "false"),
            (True, "true"),
            (None, "null"),
            ("auto", '"auto"'),
            ("", '""'),
            ([1, 2], "[1, 2]"),
            ({"a": 1}, '{"a": 1}'),
        ],
    )
    def test_the_default_is_shown_as_json(self, default: object, text: str) -> None:
        assert cell({"default": default}, "default") == text

    def test_a_field_without_a_default_has_a_dash(self) -> None:
        assert cell(STRING, "default") == EMPTY

    def test_a_field_with_a_default_in_more_than_one_form_shows_the_first(self) -> None:
        forms = {"oneOf": [FORM_WITH_DEFAULT_1, FORM_WITH_DEFAULT_2]}

        assert row_for(toy({"pick": forms}), "pick.x").default == "1"

    def test_a_long_default_is_cut_to_the_width_of_the_column(self) -> None:
        text = cell({"default": "x" * 100}, "default")

        assert (len(text), text[-3:]) == (DEFAULT_WIDTH, "...")

    def test_a_default_of_exactly_the_width_is_shown_whole(self) -> None:
        text = cell({"default": "x" * (DEFAULT_WIDTH - 2)}, "default")

        assert text == '"' + "x" * (DEFAULT_WIDTH - 2) + '"'


class TestAllowedCell:
    @pytest.mark.parametrize(
        ("shape", "text"),
        [
            ({"enum": ["a", "b"]}, '"a", "b"'),
            ({"const": "auto"}, '"auto"'),
            ({"enum": [1, 2.5]}, "1, 2.5"),
            ({"anyOf": [{"enum": ["a", "b"]}, {"enum": ["b", "c"]}, NULL]}, '"a", "b", "c"'),
            ({"enum": [1, 1.0, True]}, "1, true"),
            ({"minimum": 1, "maximum": 4}, ">= 1; <= 4"),
            ({"exclusiveMinimum": 0, "exclusiveMaximum": 10}, "> 0; < 10"),
            ({"minimum": 0.5}, ">= 0.5"),
            ({"minLength": 3, "maxLength": 50000}, "length >= 3; length <= 50000"),
            ({"minItems": 1, "maxItems": 16}, "items >= 1; items <= 16"),
            ({"enum": ["a", "b"], "maxLength": 5}, '"a", "b"; length <= 5'),
            ({"anyOf": [{"maximum": 5}, {"maximum": 5}, NULL]}, "<= 5"),
            ({"anyOf": [{"maximum": 5}, {"maximum": 9}, NULL]}, "<= 5; <= 9"),
            (STRING, EMPTY),
            ({}, EMPTY),
        ],
    )
    def test_the_values_and_limits_the_schema_allows_are_listed(
        self, shape: Mapping[str, object], text: str
    ) -> None:
        assert cell(shape, "allowed") == text

    def test_whole_numbers_in_a_row_are_cut_to_their_ends(self) -> None:
        shape = {"enum": ["auto", *(str(number) for number in range(4, 31))]}

        assert cell(shape, "allowed") == '"auto", "4", "5", ..., "30"'

    def test_a_list_of_exactly_the_table_limit_is_shown_whole(self) -> None:
        shape = {"enum": [f"v{number}" for number in range(TABLE_VALUES)]}

        assert "in all" not in cell(shape, "allowed")

    def test_a_longer_list_is_cut_with_the_count_of_all(self) -> None:
        shape = {"enum": [f"v{number}" for number in range(TABLE_VALUES + 5)]}

        assert cell(shape, "allowed").endswith(f"... ({TABLE_VALUES + 5} in all)")

    def test_the_values_are_not_cut_to_a_width(self) -> None:
        shape = {"enum": ["x" * 40, "y" * 40, "z" * 40]}

        assert len(cell(shape, "allowed")) > 3 * 40


class TestSummaryCell:
    def test_the_first_sentence_of_the_description_is_shown(self) -> None:
        shape = {"type": "string", "description": "The length. Measured in seconds."}

        assert cell(shape, "summary") == "The length."

    @pytest.mark.parametrize("description", [None, "", "  \n ", 5])
    def test_a_field_with_no_usable_description_has_a_dash(self, description: object) -> None:
        assert cell({"description": description}, "summary") == EMPTY

    def test_a_long_sentence_is_cut_to_the_width_of_the_column(self) -> None:
        text = cell({"description": "word " * 100}, "summary")

        assert (len(text), text[-3:]) == (SUMMARY_WIDTH, "...")

    def test_a_sentence_of_exactly_the_width_is_shown_whole(self) -> None:
        sentence = "a" * (SUMMARY_WIDTH - 1) + "."

        assert cell({"description": sentence + " More."}, "summary") == sentence

    def test_the_description_beside_a_choice_is_found(self) -> None:
        shape = {"anyOf": [STRING, NULL], "description": "Beside the choice."}

        assert cell(shape, "summary") == "Beside the choice."


class TestRowOrder:
    def test_the_fields_come_in_the_order_of_fal_and_the_others_after(self) -> None:
        paths = [row.path for row in field_rows(ORDERED)]

        assert [path for path in paths if "." not in path and "[" not in path] == ["b", "c", "a"]

    def test_what_lies_in_a_field_follows_it(self) -> None:
        assert [row.path for row in field_rows(ORDERED)] == ["b", "b[]", "b[].m", "c", "a", "a.n"]

    def test_every_path_of_the_schema_has_one_row(self) -> None:
        schema = NESTED

        assert sorted(row.path for row in field_rows(schema)) == sorted(schema.paths())

    def test_a_schema_without_fields_has_no_rows(self) -> None:
        assert field_rows(toy({})) == ()

    @pytest.mark.parametrize("schema", ["x", None, {"properties": {}}, 5])
    def test_something_that_is_not_an_input_schema_is_refused(self, schema: object) -> None:
        with pytest.raises(ValueError, match="schema must be an InputSchema"):
            field_rows(schema)  # type: ignore[arg-type]


class TestTableText:
    ROWS = (
        FieldRow("a", "string", "yes", EMPTY, "First.", '"x"'),
        FieldRow("long_name", "integer or null", "no", "0", EMPTY, EMPTY),
    )

    def test_the_columns_line_up_under_the_headings(self) -> None:
        header, first, second = table_text(self.ROWS).splitlines()

        assert first.index("string") == second.index("integer") == header.index("type")
        assert first.index("yes") == second.index("no") == header.index("required")
        assert first.index("-") == header.index("default")
        assert second.index("0") == header.index("default")
        assert first.index("First.") == header.index("description")
        assert first.index('"x"') == header.index("allowed")

    def test_the_header_comes_first_and_every_row_has_a_line(self) -> None:
        lines = table_text(self.ROWS).splitlines()

        assert lines[0].split() == list(HEADINGS)
        assert len(lines) == 3

    def test_the_gap_between_columns_is_two_blanks_after_the_widest_cell(self) -> None:
        header = table_text(self.ROWS).splitlines()[0]

        assert header.index("type") == len("long_name") + 2

    def test_no_line_ends_with_a_blank_and_the_text_ends_with_one_newline(self) -> None:
        text = table_text([*self.ROWS, FieldRow("last", "string", "no", EMPTY, EMPTY, "")])

        assert text.endswith("\n")
        assert not text.endswith("\n\n")
        assert all(line == line.rstrip() for line in text.splitlines())

    def test_no_rows_leave_the_header_alone(self) -> None:
        assert table_text(()).split() == list(HEADINGS)

    def test_a_cell_from_the_data_cannot_break_the_line_or_steer_the_terminal(self) -> None:
        row = FieldRow("a\nb", "t\x1b[2J", "yes", EMPTY, "line\r\nbreak", f"{BIDI_OVERRIDE}x")
        lines = table_text([row]).splitlines()

        assert len(lines) == 2
        assert "\x1b" not in lines[1]
        assert BIDI_OVERRIDE not in lines[1]
        assert lines[1].startswith("a b")

    def test_the_cells_of_a_row_are_in_the_order_of_the_headings(self) -> None:
        row = FieldRow("p", "t", "r", "d", "s", "a")

        assert row.cells() == ("p", "t", "r", "d", "s", "a")
        assert HEADINGS == ("field", "type", "required", "default", "description", "allowed")


class TestHeading:
    @pytest.mark.parametrize(
        ("days", "old"),
        [(0, "0 days old"), (1, "1 day old"), (2, "2 days old"), (91, "91 days old")],
    )
    def test_the_endpoint_the_kind_and_the_age_are_named(self, days: int, old: str) -> None:
        heading = schema_heading(at_age(days, "fal-ai/model"), "image")

        assert heading == f"fal-ai/model  (image; schema pinned {DAY.isoformat()}, {old})"


class TestLegend:
    def test_a_flat_schema_needs_no_note(self) -> None:
        assert legend(field_rows(toy({"a": STRING}, required=["a"]))) == ""

    def test_a_nested_field_is_explained(self) -> None:
        note = legend(field_rows(toy({"plan": OBJECT_WITH_K})))

        assert note == "note: a nested field is required only once its parent is sent\n"

    def test_a_field_required_in_a_variant_is_explained(self) -> None:
        note = legend(field_rows(toy({"pick": PICK})))

        assert "'in a variant' means only some forms of the parent object need it" in note
        assert note.startswith("note: a nested field is required only once its parent is sent; ")

    def test_an_array_of_texts_has_no_nested_field(self) -> None:
        assert legend(field_rows(toy({"names": {"type": "array", "items": STRING}}))) == ""


class TestSchemaTable:
    def test_a_flat_schema_is_the_heading_a_blank_line_and_the_table(self) -> None:
        schema = toy({"a": {"type": "string", "description": "Name."}}, required=["a"])
        lines = schema_table(schema, "speech").splitlines()

        assert lines[0] == schema_heading(schema, "speech")
        assert lines[1] == ""
        assert lines[2].split() == list(HEADINGS)
        assert lines[3].split()[:2] == ["a", "string"]
        assert len(lines) == 4

    def test_the_note_follows_the_table_after_a_blank_line(self) -> None:
        lines = schema_table(NESTED, "image").splitlines()

        assert lines[-2] == ""
        assert lines[-1] == legend(field_rows(NESTED)).strip()

    @pytest.mark.parametrize("schema", [toy({"a": STRING}), NESTED], ids=["flat", "nested"])
    def test_the_text_ends_with_one_newline(self, schema: InputSchema) -> None:
        text = schema_table(schema, "image")

        assert text.endswith("\n")
        assert not text.endswith("\n\n")


class TestStaleNotice:
    @pytest.mark.parametrize("days", [0, 1, STALE_AFTER_DAYS - 1, STALE_AFTER_DAYS])
    def test_a_schema_not_older_than_the_limit_gets_no_warning(self, days: int) -> None:
        assert stale_notice(at_age(days)) == ""

    def test_an_older_schema_is_warned_about_with_what_to_do(self) -> None:
        notice = stale_notice(at_age(STALE_AFTER_DAYS + 1, "fal-ai/model"))

        assert notice.startswith("falkit: warning: the schema of fal-ai/model was pinned on ")
        assert (
            f"{DAY.isoformat()}, {STALE_AFTER_DAYS + 1} days ago, over {STALE_AFTER_DAYS}" in notice
        )
        assert notice.endswith("scripts/pin_schemas.py --refresh\n")
        assert notice.count("\n") == 1


@pytest.mark.parametrize("endpoint", PRICED)
class TestShippedSchemas:
    def test_every_path_has_one_row_and_the_fields_keep_the_order_of_fal(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        paths = [row.path for row in field_rows(schema)]
        top = list(dict.fromkeys(path.partition(".")[0].removesuffix("[]") for path in paths))

        assert sorted(paths) == sorted(schema.paths())
        assert top == list(schema.ordered_properties)

    def test_the_fields_marked_required_at_the_top_are_the_required_ones(
        self, endpoint: str
    ) -> None:
        schema = shipped_schema(endpoint)
        rows = [row for row in field_rows(schema) if "." not in row.path and row.required == "yes"]

        assert [row.path for row in rows] == [
            n for n in schema.ordered_properties if n in schema.required
        ]

    def test_no_cell_is_empty_and_every_row_has_six_cells(self, endpoint: str) -> None:
        rows = field_rows(shipped_schema(endpoint))

        assert all(len(row.cells()) == 6 and all(row.cells()) for row in rows)

    def test_a_field_with_a_description_shows_a_sentence_of_it(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)
        rows = field_rows(schema)

        assert all(
            (row.summary == EMPTY) == (not schema.description(row.path).strip()) for row in rows
        )

    def test_the_table_has_one_line_for_each_row_and_no_stray_line_breaks(
        self, endpoint: str
    ) -> None:
        text = schema_table(shipped_schema(endpoint), SHIPPED_KIND[endpoint])
        table = text.split("\n\n")[1].splitlines()

        assert len(table) == len(field_rows(shipped_schema(endpoint))) + 1

    def test_the_heading_names_the_endpoint_and_its_kind(self, endpoint: str) -> None:
        text = schema_table(shipped_schema(endpoint), SHIPPED_KIND[endpoint])

        assert text.startswith(f"{endpoint}  ({SHIPPED_KIND[endpoint]}; schema pinned ")


class TestShippedFacts:
    @pytest.mark.parametrize(
        ("endpoint", "path", "column", "text"),
        [
            ("bytedance/seedance-2.5/text-to-video", "prompt", "required", "yes"),
            ("bytedance/seedance-2.5/text-to-video", "duration", "default", '"auto"'),
            (
                "bytedance/seedance-2.5/text-to-video",
                "duration",
                "allowed",
                '"auto", "4", "5", ..., "30"',
            ),
            (
                "bytedance/seedance-2.5/text-to-video",
                "resolution",
                "allowed",
                '"480p", "720p", "1080p"',
            ),
            ("fal-ai/nano-banana-pro", "num_images", "allowed", ">= 1; <= 4"),
            ("fal-ai/nano-banana-pro", "num_images", "default", "1"),
            ("fal-ai/nano-banana-pro", "prompt", "allowed", "length >= 3; length <= 50000"),
            ("fal-ai/nano-banana-pro", "history[].role", "required", "yes"),
            ("fal-ai/nano-banana-pro", "history[].parts[].text", "required", IN_A_VARIANT),
            ("fal-ai/nano-banana-pro", "history[].parts[].image_url", "required", IN_A_VARIANT),
            ("fal-ai/nano-banana-pro", "history[].parts[].type", "required", "yes"),
            ("fal-ai/elevenlabs/music", "composition_plan", "required", "no"),
            ("fal-ai/elevenlabs/music", "composition_plan.sections", "required", "yes"),
            (
                "fal-ai/elevenlabs/music",
                "composition_plan.sections[].duration_ms",
                "allowed",
                ">= 3000; <= 120000",
            ),
            ("fal-ai/elevenlabs/music", "composition_plan.sections[]", "required", EMPTY),
        ],
    )
    def test_a_cell_says_what_the_pinned_document_says(
        self, endpoint: str, path: str, column: str, text: str
    ) -> None:
        assert getattr(row_for(shipped_schema(endpoint), path), column) == text

    @pytest.mark.parametrize(
        "endpoint", ["fal-ai/elevenlabs/tts/eleven-v4", "elevenlabs/music/v2.5"]
    )
    def test_the_long_list_of_audio_formats_is_shown_to_its_last_value(self, endpoint: str) -> None:
        allowed = row_for(shipped_schema(endpoint), "output_format").allowed

        assert "in all" not in allowed
        assert allowed.endswith('"opus_48000_192"')

    @pytest.mark.parametrize(
        ("endpoint", "noted"),
        [
            ("bytedance/seedance-2.5/text-to-video", False),
            ("fal-ai/elevenlabs/tts/eleven-v4", False),
            ("fal-ai/elevenlabs/music", True),
            ("fal-ai/nano-banana-pro", True),
        ],
    )
    def test_only_a_schema_with_nested_fields_carries_the_note(
        self, endpoint: str, noted: bool
    ) -> None:
        text = schema_table(shipped_schema(endpoint), SHIPPED_KIND[endpoint])

        assert ("\nnote: " in text) is noted
