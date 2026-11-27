"""Reading a pinned document: the digest check, the submit input with its age, the stale warning."""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fal_schema_docs import (
    DAY,
    FIRST,
    SECOND,
    VALID_BODY_ONE,
    VALID_BODY_TWO,
    Doc,
    entry_for,
    openapi_document,
    sha256,
    write_pinned,
)
from falkit.schemas import PinnedSchemas, check_document, read_input
from falkit.schemas_index import (
    INDEX_NAME,
    SCHEMA_VERSION,
    IndexEntry,
    NotPinnedError,
    SchemaDataError,
    canonical_text,
    file_name,
    index_text,
)
from falkit.schemas_input import InputSchema

OTHER = "vendor/other"


def without(document: Doc, *keys: str) -> Doc:
    """A copy of the document with the nested key at the end of `keys` removed."""
    changed = copy.deepcopy(document)
    parent: dict[str, object] = changed
    for key in keys[:-1]:
        parent = parent[key]  # type: ignore[assignment]
    del parent[keys[-1]]
    return changed


def write_index_in_order(folder: Path, entries: Sequence[IndexEntry]) -> None:
    """An index with its entries in the order given, as a hand edit could leave it."""
    table = {entry.endpoint: entry.as_json() for entry in entries}
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"schema_version": SCHEMA_VERSION, "schemas": table}, indent=2)
    (folder / INDEX_NAME).write_text(text + "\n")


def with_input(document: Doc, replacement: object) -> Doc:
    changed = copy.deepcopy(document)
    changed["components"]["schemas"]["ToyInput"] = replacement  # type: ignore[index]
    return changed


SUBMIT = ("paths", f"/{FIRST}", "post")
BODY = (*SUBMIT, "requestBody")
CONTENT = (*BODY, "content")
JSON_MEDIA = (*CONTENT, "application/json")
SCHEMA = (*JSON_MEDIA, "schema")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write_pinned(tmp_path / "schemas", {FIRST: VALID_BODY_ONE, SECOND: VALID_BODY_TWO}, DAY)
    return tmp_path / "schemas"


def pinned(folder: Path, today: date = DAY) -> PinnedSchemas:
    return PinnedSchemas(folder, today=lambda: today)


class TestReadInput:
    def test_the_input_of_the_submit_comes_with_its_references_inlined(self) -> None:
        document = openapi_document(
            FIRST,
            fields={"size": {"$ref": "#/components/schemas/Size"}},
            components={"Size": {"type": "integer", "minimum": 1}},
            required=(),
        )

        assert read_input(FIRST, document) == {
            "type": "object",
            "properties": {"size": {"type": "integer", "minimum": 1}},
            "required": [],
        }

    def test_the_document_is_left_as_it_was(self) -> None:
        document = openapi_document(FIRST)
        before = copy.deepcopy(document)

        read_input(FIRST, document)

        assert document == before

    @pytest.mark.parametrize(
        ("keys", "missing"),
        [
            (("info",), "info"),
            (("info", "x-fal-metadata"), "info > x-fal-metadata"),
            (("info", "x-fal-metadata", "endpointId"), "info > x-fal-metadata > endpointId"),
            (("paths",), "paths"),
            ((*SUBMIT[:2],), f"paths > /{FIRST}"),
            (SUBMIT, f"paths > /{FIRST} > post"),
            (BODY, f"paths > /{FIRST} > post > requestBody"),
            (CONTENT, f"paths > /{FIRST} > post > requestBody > content"),
            (JSON_MEDIA, f"paths > /{FIRST} > post > requestBody > content > application/json"),
            (
                SCHEMA,
                f"paths > /{FIRST} > post > requestBody > content > application/json > schema",
            ),
        ],
    )
    def test_a_document_without_a_step_on_the_way_names_the_step(
        self, keys: tuple[str, ...], missing: str
    ) -> None:
        document = without(openapi_document(FIRST), *keys)

        with pytest.raises(SchemaDataError, match=rf"the document has no {re.escape(missing)}$"):
            read_input(FIRST, document)

    def test_a_document_of_another_endpoint_is_refused(self) -> None:
        with pytest.raises(SchemaDataError, match=r"the document is for 'vendor/other', not for"):
            read_input(FIRST, openapi_document(OTHER))

    def test_the_path_is_found_by_the_endpoint_and_not_by_the_first_post(self) -> None:
        document = openapi_document(FIRST)
        document["paths"] = {"/elsewhere": document["paths"][f"/{FIRST}"]}  # type: ignore[index]

        with pytest.raises(SchemaDataError, match=rf"no paths > /{FIRST}$"):
            read_input(FIRST, document)

    @pytest.mark.parametrize(
        "replacement",
        [
            {"type": "string"},
            {"type": "object"},
            {"type": "object", "properties": []},
            {"type": "object", "properties": "a"},
            "text",
            ["a"],
            None,
        ],
    )
    def test_an_input_that_is_no_object_with_properties_is_refused(
        self, replacement: object
    ) -> None:
        document = with_input(openapi_document(FIRST), replacement)

        with pytest.raises(
            SchemaDataError, match="the submit input of 'vendor/model' has no properties"
        ):
            read_input(FIRST, document)

    def test_a_reference_that_leads_nowhere_is_refused(self) -> None:
        document = with_input(
            openapi_document(FIRST),
            {"type": "object", "properties": {"a": {"$ref": "#/components/schemas/Gone"}}},
        )

        with pytest.raises(SchemaDataError, match="points at nothing: there is no 'Gone'"):
            read_input(FIRST, document)

    @pytest.mark.parametrize("endpoint", ["", "bad_id", "a b", None, 5])
    def test_an_endpoint_must_be_an_id(self, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            read_input(endpoint, openapi_document(FIRST))  # type: ignore[arg-type]

    @pytest.mark.parametrize("document", [[], "text", None, 5])
    def test_a_document_that_is_no_object_has_no_info(self, document: object) -> None:
        with pytest.raises(SchemaDataError, match="the document has no info"):
            read_input(FIRST, document)  # type: ignore[arg-type]


class TestCheckDocument:
    def test_the_document_of_the_endpoint_passes(self) -> None:
        check_document(FIRST, openapi_document(FIRST))

    def test_the_document_of_another_endpoint_does_not(self) -> None:
        with pytest.raises(SchemaDataError, match="the document is for 'vendor/other'"):
            check_document(FIRST, openapi_document(OTHER))

    def test_a_document_without_its_input_does_not(self) -> None:
        with pytest.raises(SchemaDataError, match="the document has no paths"):
            check_document(FIRST, {"info": {"x-fal-metadata": {"endpointId": FIRST}}})


class TestLoad:
    def test_the_endpoints_are_those_of_the_index_in_order(self, tmp_path: Path) -> None:
        write_pinned(tmp_path, {SECOND: VALID_BODY_TWO, FIRST: VALID_BODY_ONE})

        assert pinned(tmp_path).endpoints() == (FIRST, SECOND)

    def test_the_endpoints_are_sorted_whatever_the_order_of_the_index_file(
        self, tmp_path: Path
    ) -> None:
        write_index_in_order(tmp_path, [entry_for(SECOND), entry_for(FIRST)])

        assert pinned(tmp_path).endpoints() == (FIRST, SECOND)

    def test_an_entry_is_what_the_index_recorded(self, folder: Path) -> None:
        assert pinned(folder).entry(SECOND) == entry_for(SECOND, DAY, VALID_BODY_TWO)

    def test_an_endpoint_nobody_pinned_is_named_with_the_way_to_pin_it(self, folder: Path) -> None:
        with pytest.raises(
            NotPinnedError, match=r"no schema is pinned for 'vendor/other'; pin it with"
        ):
            pinned(folder).entry(OTHER)

    def test_an_unpinned_endpoint_is_a_schema_error_too(self, folder: Path) -> None:
        with pytest.raises(SchemaDataError):
            pinned(folder).document(OTHER)

    @pytest.mark.parametrize("endpoint", ["", "bad_id", None, 5])
    def test_an_endpoint_must_be_an_id(self, folder: Path, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            pinned(folder).entry(endpoint)  # type: ignore[arg-type]

    @pytest.mark.parametrize("content", [b"", b"{", b'{"schema_version": 1, "schemas": {}}'])
    def test_a_damaged_index_stops_the_load(self, tmp_path: Path, content: bytes) -> None:
        (tmp_path / INDEX_NAME).write_bytes(content)

        with pytest.raises(SchemaDataError):
            PinnedSchemas(tmp_path)

    def test_a_missing_index_stops_the_load(self, tmp_path: Path) -> None:
        with pytest.raises(SchemaDataError, match="not found"):
            PinnedSchemas(tmp_path)

    def test_the_index_is_read_once_when_the_loader_is_made(self, folder: Path) -> None:
        schemas = pinned(folder)
        (folder / INDEX_NAME).write_text("{")

        assert schemas.endpoints() == (FIRST, SECOND)


class TestDocument:
    def test_the_document_is_what_the_file_holds(self, folder: Path) -> None:
        document = pinned(folder).document(FIRST)

        assert document == json.loads(VALID_BODY_ONE)

    def test_every_call_gives_a_copy_of_its_own(self, folder: Path) -> None:
        schemas = pinned(folder)

        schemas.document(FIRST)["openapi"] = "changed"

        assert schemas.document(FIRST)["openapi"] == "3.0.4"

    def test_a_file_that_was_edited_is_refused_with_both_digests(self, folder: Path) -> None:
        path = folder / file_name(FIRST)
        original = path.read_bytes()
        recorded = sha256(original)
        edited = original + b" "
        path.write_bytes(edited)

        with pytest.raises(SchemaDataError) as caught:
            pinned(folder).document(FIRST)

        message = str(caught.value)
        assert f"the pinned file {file_name(FIRST)} is not what index.json recorded" in message
        assert f"it has {len(edited)} bytes, sha256 {sha256(edited)[:12]}" in message
        assert f"the index says {len(original)} bytes, sha256 {recorded[:12]}" in message
        assert "restore the file, or pin it again with --refresh" in message

    def test_a_file_of_the_same_length_but_other_content_is_refused(self, folder: Path) -> None:
        path = folder / file_name(FIRST)
        path.write_bytes(path.read_bytes().replace(b"3.0.4", b"3.0.5"))

        with pytest.raises(SchemaDataError, match=r"is not what index\.json recorded"):
            pinned(folder).document(FIRST)

    def test_a_file_of_another_length_is_refused_even_if_the_digest_agrees(
        self, folder: Path
    ) -> None:
        entry = entry_for(FIRST, DAY, VALID_BODY_ONE)
        wrong = dataclasses.replace(entry, file_bytes=entry.file_bytes + 1)
        (folder / INDEX_NAME).write_text(
            index_text([wrong, entry_for(SECOND, DAY, VALID_BODY_TWO)])
        )

        with pytest.raises(SchemaDataError, match=r"is not what index\.json recorded"):
            pinned(folder).document(FIRST)

    def test_a_file_that_is_gone_is_named_and_logged(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        (folder / file_name(FIRST)).unlink()
        named = rf"the pinned file {re.escape(file_name(FIRST))} cannot be read"

        with caplog.at_level(logging.WARNING), pytest.raises(SchemaDataError, match=named):
            pinned(folder).document(FIRST)

        assert f"the pinned file {file_name(FIRST)} cannot be read" in caplog.text

    def test_a_file_that_is_a_folder_is_named(self, folder: Path) -> None:
        (folder / file_name(FIRST)).unlink()
        (folder / file_name(FIRST)).mkdir()

        with pytest.raises(SchemaDataError, match="cannot be read"):
            pinned(folder).document(FIRST)

    def test_a_mismatch_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        (folder / file_name(FIRST)).write_text("{}\n")

        with caplog.at_level(logging.WARNING), pytest.raises(SchemaDataError):
            pinned(folder).document(FIRST)

        assert f"the pinned file {file_name(FIRST)} differs from index.json" in caplog.text

    @pytest.mark.parametrize(
        ("content", "problem"),
        [
            (b"{", "is not valid JSON"),
            (b"[1]\n", "must be a JSON object"),
            (b'{"a": 1, "a": 2}\n', "is not valid JSON: .*twice"),
        ],
    )
    def test_a_file_the_index_vouches_for_but_that_is_not_a_json_object_is_refused(
        self, folder: Path, content: bytes, problem: str
    ) -> None:
        entry = entry_for(FIRST, DAY)
        vouched = dataclasses.replace(entry, file_bytes=len(content), file_sha256=sha256(content))
        (folder / file_name(FIRST)).write_bytes(content)
        (folder / INDEX_NAME).write_text(
            index_text([vouched, entry_for(SECOND, DAY, VALID_BODY_TWO)])
        )

        named = re.escape(f"the pinned file {file_name(FIRST)}")
        with pytest.raises(SchemaDataError, match=rf"{named} {problem}"):
            pinned(folder).document(FIRST)


class TestInputSchema:
    def test_it_carries_the_endpoint_the_day_and_the_age(self, folder: Path) -> None:
        schema = pinned(folder, DAY + timedelta(days=7)).input_schema(FIRST)

        assert isinstance(schema, InputSchema)
        assert (schema.endpoint, schema.fetched_on, schema.age_days) == (FIRST, DAY, 7)

    def test_it_holds_the_input_of_the_submit(self, folder: Path) -> None:
        schema = pinned(folder).input_schema(SECOND)

        assert schema.properties == ("prompt",)
        assert schema.required == ("prompt",)
        assert schema.has_field("prompt")

    def test_the_age_is_counted_from_the_clock_of_the_call(self, folder: Path) -> None:
        now = [DAY]
        schemas = PinnedSchemas(folder, today=lambda: now[0])

        first = schemas.input_schema(FIRST).age_days
        now[0] = DAY + timedelta(days=30)

        assert (first, schemas.input_schema(FIRST).age_days) == (0, 30)

    @pytest.mark.parametrize("days", [0, 1, 89, 90])
    def test_up_to_ninety_days_old_is_quiet(
        self, folder: Path, caplog: pytest.LogCaptureFixture, days: int
    ) -> None:
        with caplog.at_level(logging.WARNING):
            schema = pinned(folder, DAY + timedelta(days=days)).input_schema(FIRST)

        assert caplog.text == ""
        assert schema.is_stale is False

    @pytest.mark.parametrize("days", [91, 92, 365])
    def test_older_than_ninety_days_warns_with_the_age_and_the_remedy(
        self, folder: Path, caplog: pytest.LogCaptureFixture, days: int
    ) -> None:
        with caplog.at_level(logging.WARNING):
            schema = pinned(folder, DAY + timedelta(days=days)).input_schema(FIRST)

        assert schema.is_stale is True
        assert (
            f"the pinned schema of {FIRST} is {days} days old (pinned 2026-10-24), "
            "older than 90 days; pin it again with scripts/pin_schemas.py --refresh"
        ) in caplog.text

    def test_only_the_endpoint_asked_for_is_warned_about(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            pinned(folder, DAY + timedelta(days=100)).input_schema(FIRST)

        assert SECOND not in caplog.text

    def test_a_clock_before_the_pin_gives_a_negative_age_and_no_warning(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            schema = pinned(folder, DAY - timedelta(days=2)).input_schema(FIRST)

        assert (schema.age_days, schema.is_stale, caplog.text) == (-2, False, "")

    @pytest.mark.parametrize("today", [datetime(2026, 10, 24, 9, 0), "2026-10-24", None])
    def test_a_clock_that_gives_no_plain_date_is_refused(self, folder: Path, today: object) -> None:
        with pytest.raises(ValueError, match="today must be a date without a time"):
            PinnedSchemas(folder, today=lambda: today).input_schema(FIRST)  # type: ignore[arg-type, return-value]

    def test_an_endpoint_nobody_pinned_is_refused(self, folder: Path) -> None:
        with pytest.raises(NotPinnedError):
            pinned(folder).input_schema(OTHER)

    def test_a_file_that_is_not_what_the_index_recorded_is_refused_before_anything_is_read_from_it(
        self, folder: Path
    ) -> None:
        (folder / file_name(FIRST)).write_text("{}\n")

        with pytest.raises(SchemaDataError, match=r"is not what index\.json recorded"):
            pinned(folder).input_schema(FIRST)

    def test_a_vouched_file_that_is_not_the_queue_document_of_its_endpoint_is_refused(
        self, tmp_path: Path
    ) -> None:
        write_pinned(tmp_path, {FIRST: json.dumps(openapi_document(OTHER)).encode()})

        with pytest.raises(SchemaDataError, match="the document is for 'vendor/other'"):
            pinned(tmp_path).input_schema(FIRST)


class TestStale:
    def write(self, folder: Path, days_old: dict[str, int]) -> None:
        # One folder holds several days, and the index keeps the order of `days_old`.
        folder.mkdir()
        entries = []
        for endpoint, age in days_old.items():
            body = json.dumps(openapi_document(endpoint)).encode()
            entries.append(entry_for(endpoint, DAY - timedelta(days=age), body))
            (folder / file_name(endpoint)).write_text(canonical_text(json.loads(body)))
        write_index_in_order(folder, entries)

    def test_nothing_is_stale_while_every_pin_is_ninety_days_old_or_less(
        self, tmp_path: Path
    ) -> None:
        self.write(tmp_path / "s", {FIRST: 0, SECOND: 90})

        assert pinned(tmp_path / "s").stale() == ()

    def test_the_entries_older_than_ninety_days_come_oldest_first(self, tmp_path: Path) -> None:
        self.write(tmp_path / "s", {"vendor/zeta": 91, FIRST: 91, SECOND: 200, OTHER: 90})

        stale = pinned(tmp_path / "s").stale()

        assert [entry.endpoint for entry in stale] == [SECOND, FIRST, "vendor/zeta"]

    def test_the_clock_of_the_call_decides(self, tmp_path: Path) -> None:
        self.write(tmp_path / "s", {FIRST: 0})

        assert [e.endpoint for e in pinned(tmp_path / "s", DAY + timedelta(days=91)).stale()] == [
            FIRST
        ]
        assert pinned(tmp_path / "s", DAY + timedelta(days=90)).stale() == ()

    @pytest.mark.parametrize("today", [datetime(2026, 10, 24, 9, 0), "2026-10-24", None])
    def test_a_clock_that_gives_no_plain_date_is_refused(
        self, tmp_path: Path, today: object
    ) -> None:
        self.write(tmp_path / "s", {FIRST: 0})

        with pytest.raises(ValueError, match="today must be a date without a time"):
            PinnedSchemas(tmp_path / "s", today=lambda: today).stale()  # type: ignore[arg-type, return-value]


class TestCheckHook:
    def test_it_has_the_shape_the_pinner_expects(self) -> None:
        hook: Callable[[str, Doc], None] = check_document

        hook(FIRST, openapi_document(FIRST))
