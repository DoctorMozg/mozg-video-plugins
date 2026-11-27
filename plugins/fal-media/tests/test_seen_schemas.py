"""The input schemas that fal sent, read out of the answers the Post hook saved.
UNTESTED against a real MCP answer: the shapes below are the ones the reader guesses at.
"""

from __future__ import annotations

from datetime import date

import pytest
from fal_drift_docs import FIELDS, OTHER, PROMPT, TODAY, TOY, fields_of, save_schema
from fal_inputs_docs import PRICED, SHIPPED
from fal_ledger_docs import FakeClock
from fal_schema_docs import openapi_document
from fal_seen_docs import FAL_KEY, PRICING, SCHEMA, music_body
from falkit.schemas import read_input
from falkit.schemas_index import SchemaDataError
from falkit.seen_schemas import (
    MAX_KEYS_SHOWN,
    WRAPPER_KEYS,
    NoSavedSchemaError,
    SavedSchemas,
    read_saved_input,
)
from falkit.seen_store import SeenStore

NODE = {"type": "object", "properties": {"prompt": PROMPT, "seed": {"type": "integer"}}}
OTHER_NODE = {"type": "object", "properties": {"mood": {"type": "string"}}}
DAY = 86_400.0


@pytest.fixture
def saved(seen_store: SeenStore) -> SavedSchemas:
    return SavedSchemas(seen_store, lambda: TODAY)


class TestKnownShapes:
    def test_a_queue_document_gives_its_submit_input(self) -> None:
        node = read_saved_input(TOY, openapi_document(TOY, FIELDS))

        assert fields_of(node) == ("prompt", "seed")

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_a_pinned_document_is_read_as_the_pin_reads_it(self, endpoint: str) -> None:
        document = SHIPPED.document(endpoint)

        assert read_saved_input(endpoint, document) == read_input(endpoint, document)

    @pytest.mark.parametrize("key", WRAPPER_KEYS)
    def test_an_input_schema_beside_an_output_schema_is_read(self, key: str) -> None:
        answer = {key: NODE, "output_schema": OTHER_NODE}

        assert fields_of(read_saved_input(TOY, answer)) == ("prompt", "seed")

    def test_the_named_input_schema_wins_over_a_bare_input(self) -> None:
        answer = {"input": OTHER_NODE, "input_schema": NODE}

        assert fields_of(read_saved_input(TOY, answer)) == ("prompt", "seed")

    def test_a_bare_object_schema_is_read(self) -> None:
        assert fields_of(read_saved_input(TOY, NODE)) == ("prompt", "seed")

    def test_a_reference_is_followed_inside_the_answer(self) -> None:
        answer = {"input_schema": {"$ref": "#/$defs/Input"}, "$defs": {"Input": NODE}}

        node = read_saved_input(TOY, answer)

        assert fields_of(node) == ("prompt", "seed")
        assert "$ref" not in str(node)


class TestWhatIsRefused:
    def test_a_document_of_another_endpoint_is_refused(self) -> None:
        with pytest.raises(SchemaDataError, match=r"is for 'toy/other', not for 'toy/endpoint'"):
            read_saved_input(TOY, openapi_document(OTHER, FIELDS))

    def test_a_reference_that_dangles_is_refused(self) -> None:
        answer = {"input_schema": {"$ref": "#/$defs/Gone"}}

        with pytest.raises(SchemaDataError, match=r"Gone"):
            read_saved_input(TOY, answer)

    @pytest.mark.parametrize("body", [[], [NODE], "text", 5, None])
    def test_an_answer_that_is_no_object_is_refused(self, body: object) -> None:
        with pytest.raises(SchemaDataError, match=r"not a JSON object"):
            read_saved_input(TOY, body)

    @pytest.mark.parametrize(
        "body",
        [
            {"input": {"prompt": "a cat"}},
            {"input_schema": "text"},
            {"inputSchema": None},
            {"input_schema": {"properties": ["a"]}},
            {"properties": ["a"]},
        ],
        ids=["an example", "a text", "null", "a list of properties", "bare list of properties"],
    )
    def test_a_schema_without_properties_is_refused(self, body: dict[str, object]) -> None:
        with pytest.raises(SchemaDataError, match=r"has no properties"):
            read_saved_input(TOY, body)

    def test_a_document_that_lacks_its_parts_is_refused(self) -> None:
        with pytest.raises(SchemaDataError, match=r"has no info"):
            read_saved_input(TOY, {"openapi": "3.0.4"})

    def test_an_unknown_shape_is_refused_with_the_keys_it_has(self) -> None:
        with pytest.raises(SchemaDataError) as caught:
            read_saved_input(TOY, {"title": "x", "description": "y"})

        assert str(caught.value) == (
            "no input schema is recognised in the answer; its keys are title, description"
        )

    def test_an_empty_object_has_no_keys_to_name(self) -> None:
        with pytest.raises(SchemaDataError, match=r"its keys are none$"):
            read_saved_input(TOY, {})

    def test_only_the_first_keys_are_named(self) -> None:
        body = {f"key{number}": number for number in range(MAX_KEYS_SHOWN + 4)}

        with pytest.raises(SchemaDataError) as caught:
            read_saved_input(TOY, body)

        shown = ", ".join(f"key{number}" for number in range(MAX_KEYS_SHOWN))
        assert str(caught.value).endswith(f"its keys are {shown}, ...")

    def test_a_key_is_folded_and_cut_before_it_is_shown(self) -> None:
        body = {"a\x1b[31m\nb": 1, "k" * 200: 2}

        with pytest.raises(SchemaDataError) as caught:
            read_saved_input(TOY, body)

        message = str(caught.value)
        assert "\x1b" not in message
        assert "\n" not in message
        assert "k" * 100 not in message
        assert "a?[31m b" in message


class TestSavedSchemas:
    def test_it_lists_only_the_endpoints_that_have_a_saved_schema(
        self, seen_store: SeenStore, saved: SavedSchemas
    ) -> None:
        save_schema(seen_store, TOY)
        save_schema(seen_store, OTHER)
        seen_store.save(PRICING, "toy/priced-only", music_body())

        assert saved.endpoints() == (TOY, OTHER)

    def test_nothing_saved_lists_nothing(self, saved: SavedSchemas) -> None:
        assert saved.endpoints() == ()

    def test_the_newest_readable_answer_wins(
        self, seen_store: SeenStore, saved: SavedSchemas, clock: FakeClock
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT})
        clock.now += DAY
        newest = save_schema(seen_store, TOY, FIELDS)

        found = saved.latest(TOY)

        assert fields_of(found.schema.schema) == ("prompt", "seed")
        assert (found.day, found.name) == (date(2026, 10, 25), newest.name)
        assert found.schema.endpoint == TOY

    def test_an_answer_kept_as_text_is_passed_over(
        self, seen_store: SeenStore, saved: SavedSchemas, clock: FakeClock
    ) -> None:
        save_schema(seen_store, TOY)
        clock.now += DAY
        seen_store.save(SCHEMA, TOY, None, "an apology", "the answer holds no JSON object or list")

        found = saved.latest(TOY)

        assert (fields_of(found.schema.schema), found.day) == (("prompt", "seed"), TODAY)

    def test_an_answer_of_a_shape_not_known_is_passed_over(
        self, seen_store: SeenStore, saved: SavedSchemas, clock: FakeClock
    ) -> None:
        save_schema(seen_store, TOY)
        clock.now += DAY
        seen_store.save(SCHEMA, TOY, {"title": "something else"})

        assert saved.latest(TOY).day == TODAY

    def test_the_age_counts_from_the_day_the_answer_was_saved(self, seen_store: SeenStore) -> None:
        save_schema(seen_store, TOY)

        found = SavedSchemas(seen_store, lambda: date(2026, 10, 30)).latest(TOY)

        assert (found.schema.fetched_on, found.schema.age_days) == (TODAY, 6)

    def test_an_answer_dated_after_today_does_not_fail(self, seen_store: SeenStore) -> None:
        save_schema(seen_store, TOY)

        found = SavedSchemas(seen_store, lambda: date(2026, 10, 20)).latest(TOY)

        assert found.schema.age_days == -4

    def test_no_answer_at_all_is_said_so(self, saved: SavedSchemas) -> None:
        with pytest.raises(NoSavedSchemaError) as caught:
            saved.latest(TOY)

        assert str(caught.value) == "no saved answer for toy/endpoint can be read"

    def test_the_one_answer_that_cannot_be_read_gives_its_reason(
        self, seen_store: SeenStore, saved: SavedSchemas
    ) -> None:
        seen_store.save(SCHEMA, TOY, None, "an apology", "the answer holds no JSON object or list")

        with pytest.raises(NoSavedSchemaError) as caught:
            saved.latest(TOY)

        assert str(caught.value) == (
            "the saved answer for toy/endpoint has no input schema that can be read: "
            "the answer was kept as text, not as a body: the answer holds no JSON object or list"
        )

    def test_several_answers_give_the_reason_of_the_newest(
        self, seen_store: SeenStore, saved: SavedSchemas, clock: FakeClock
    ) -> None:
        seen_store.save(SCHEMA, TOY, {"title": "one"})
        clock.now += 1
        seen_store.save(SCHEMA, TOY, {"title": "two"})
        clock.now += 1
        seen_store.save(SCHEMA, TOY, None, "an apology", "a throttle")

        with pytest.raises(NoSavedSchemaError) as caught:
            saved.latest(TOY)

        assert str(caught.value) == (
            "none of the 3 saved answers for toy/endpoint holds an input schema that can be "
            "read; the newest: the answer was kept as text, not as a body: a throttle"
        )

    def test_an_answer_that_looked_like_a_secret_is_text_and_never_quoted(
        self, seen_store: SeenStore, saved: SavedSchemas
    ) -> None:
        seen_store.save(SCHEMA, TOY, {"input_schema": NODE, "note": FAL_KEY})

        with pytest.raises(NoSavedSchemaError) as caught:
            saved.latest(TOY)

        assert "masked: the answer looked like a secret" in str(caught.value)
        assert FAL_KEY not in str(caught.value)

    def test_a_name_that_is_no_endpoint_is_refused(self, saved: SavedSchemas) -> None:
        with pytest.raises(ValueError, match=r"endpoint must be an id"):
            saved.latest("not an id")

    def test_the_default_store_is_the_one_the_hook_writes_to(self, clock: FakeClock) -> None:
        SeenStore.at_default_home().save(SCHEMA, TOY, openapi_document(TOY, FIELDS))

        found = SavedSchemas.at_default_home().latest(TOY)

        assert fields_of(found.schema.schema) == ("prompt", "seed")
