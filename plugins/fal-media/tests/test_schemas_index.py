"""The index of pinned documents: file names, address, canonical text, entries, reading."""

from __future__ import annotations

import dataclasses
import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fal_schema_docs import (
    DAY,
    FIRST,
    MISSING,
    SECOND,
    digest_of,
    entry_for,
    entry_json,
    index_json,
    sha256,
    with_entries,
    with_entry,
)
from falkit.config import STALE_AFTER_DAYS
from falkit.errors import FalError
from falkit.schemas_index import (
    ENDPOINT_ID,
    FAL_HOST,
    INDEX_NAME,
    OPENAPI_URL,
    IndexEntry,
    NotPinnedError,
    SchemaDataError,
    canonical_text,
    endpoint_of,
    file_name,
    index_text,
    parse_document,
    parse_index,
    read_index,
    require_endpoint,
    schema_url,
    sha256_hex,
)

WriteFile = Callable[[str, bytes | str], Path]

PRICED_ENDPOINTS = [
    "bytedance/seedance-2.5/text-to-video",
    "bytedance/seedance-2.5/image-to-video",
    "bytedance/seedance-2.5/reference-to-video",
    "google/nano-banana-2.1",
    "google/nano-banana-2.1/edit",
    "fal-ai/nano-banana-2",
    "fal-ai/nano-banana-pro/edit",
    "openai/gpt-image-2",
    "fal-ai/elevenlabs/tts/turbo-v2.5",
    "fal-ai/elevenlabs/text-to-dialogue/eleven-v3",
    "fal-ai/elevenlabs/music",
    "elevenlabs/music/v2.5",
]

BAD_ENDPOINTS = [
    "",
    " ",
    "/vendor/model",
    "vendor/model/",
    "vendor//model",
    "vendor/./model",
    "vendor/../model",
    ".hidden/model",
    "-vendor/model",
    "vendor/mo_del",
    "vendor__model",
    "vendor/mo del",
    "vendor/model\n",
    "vendor/mödel",
    "vendor/model?x=1",
    "vendor/model#top",
    "vendor/model%2Fedit",
    "https://fal.ai/vendor/model",
]


class TestEndpointId:
    @pytest.mark.parametrize("endpoint", PRICED_ENDPOINTS)
    def test_the_ids_of_the_priced_endpoints_are_usable(self, endpoint: str) -> None:
        assert require_endpoint(endpoint) == endpoint

    @pytest.mark.parametrize("endpoint", BAD_ENDPOINTS)
    def test_an_id_that_would_make_a_wrong_name_or_address_is_refused(self, endpoint: str) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id like vendor/model/name"):
            require_endpoint(endpoint)

    @pytest.mark.parametrize("endpoint", [None, 12, b"vendor/model", ["vendor/model"]])
    def test_a_value_that_is_no_text_is_refused(self, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            require_endpoint(endpoint)

    def test_a_refusal_quotes_the_id_shortened(self) -> None:
        with pytest.raises(ValueError, match=r"\.\.\.$") as caught:
            require_endpoint("x" * 40 + "/" + "_" * 400)

        assert len(str(caught.value)) < 200


class TestSchemaUrl:
    def test_the_address_is_the_keyless_documentation_page_of_the_endpoint(self) -> None:
        assert schema_url("bytedance/seedance-2.5/text-to-video") == (
            "https://fal.ai/api/openapi/queue/openapi.json"
            "?endpoint_id=bytedance/seedance-2.5/text-to-video"
        )

    @pytest.mark.parametrize("endpoint", PRICED_ENDPOINTS)
    def test_every_address_is_on_fal_ai_and_names_its_endpoint(self, endpoint: str) -> None:
        assert schema_url(endpoint).startswith(f"https://{FAL_HOST}/")
        assert schema_url(endpoint).endswith(f"?endpoint_id={endpoint}")

    def test_the_base_address_is_the_one_in_the_research(self) -> None:
        assert OPENAPI_URL == "https://fal.ai/api/openapi/queue/openapi.json"

    @pytest.mark.parametrize("endpoint", ["", "a b", "a?b", "a&endpoint_id=b", "a#b", 3])
    def test_an_id_that_could_change_the_query_is_refused(self, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            schema_url(endpoint)  # type: ignore[arg-type]


class TestFileName:
    @pytest.mark.parametrize(
        ("endpoint", "name"),
        [
            ("fal-ai/nano-banana-2", "fal-ai__nano-banana-2.openapi.json"),
            (
                "bytedance/seedance-2.5/text-to-video",
                "bytedance__seedance-2.5__text-to-video.openapi.json",
            ),
            ("elevenlabs/music/v2.5", "elevenlabs__music__v2.5.openapi.json"),
            ("a/b", "a__b.openapi.json"),
            ("A1/B2", "A1__B2.openapi.json"),
        ],
    )
    def test_slashes_become_double_underscores(self, endpoint: str, name: str) -> None:
        assert file_name(endpoint) == name

    @pytest.mark.parametrize("endpoint", [*PRICED_ENDPOINTS, "a/b/c/d/e", "a.b/c-d", "x"])
    def test_the_name_leads_back_to_the_endpoint(self, endpoint: str) -> None:
        assert endpoint_of(file_name(endpoint)) == endpoint

    @pytest.mark.parametrize("endpoint", PRICED_ENDPOINTS)
    def test_a_name_is_one_path_segment(self, endpoint: str) -> None:
        assert Path(file_name(endpoint)).name == file_name(endpoint)

    def test_two_endpoints_never_share_a_name(self) -> None:
        names = {file_name(endpoint) for endpoint in [*PRICED_ENDPOINTS, "a/b", "a/b/c"]}

        assert len(names) == len(PRICED_ENDPOINTS) + 2

    @pytest.mark.parametrize("endpoint", BAD_ENDPOINTS)
    def test_an_unusable_id_makes_no_name(self, endpoint: str) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            file_name(endpoint)


class TestEndpointOf:
    @pytest.mark.parametrize(
        "name",
        [
            "",
            INDEX_NAME,
            "fal-ai__nano-banana-2.json",
            "fal-ai__nano-banana-2.openapi.json.part",
            "fal-ai__nano-banana-2.openapi.yaml",
            ".openapi.json",
            "__.openapi.json",
            "a__.openapi.json",
            "__a.openapi.json",
            "a___b.openapi.json",
            "a____b.openapi.json",
            "a_b.openapi.json",
            "a/b.openapi.json",
            "../a.openapi.json",
            "a b.openapi.json",
            ".a.openapi.json",
            "Ä.openapi.json",
        ],
    )
    def test_a_name_that_file_name_cannot_have_made_is_no_endpoint(self, name: str) -> None:
        assert endpoint_of(name) is None

    @pytest.mark.parametrize("name", [None, 3, b"a.openapi.json", ["a.openapi.json"]])
    def test_a_value_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="name must be a text"):
            endpoint_of(name)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("name", "endpoint"),
        [
            ("a__b.openapi.json", "a/b"),
            ("a.openapi.json", "a"),
            ("a.openapi.openapi.json", "a.openapi"),
            ("x__y.openapi.openapi.json", "x/y.openapi"),
        ],
    )
    def test_only_the_last_suffix_is_removed(self, name: str, endpoint: str) -> None:
        assert endpoint_of(name) == endpoint
        assert file_name(endpoint) == name

    def test_the_pattern_forbids_what_the_separator_is_made_of(self) -> None:
        assert ENDPOINT_ID.fullmatch("a_b") is None
        assert ENDPOINT_ID.fullmatch("a/b") is not None


class TestCanonicalText:
    def test_it_is_what_the_json_hook_of_the_repository_writes(self) -> None:
        text = canonical_text({"b": [1, 2.5, None, True], "a": {"z": "text", "y": {}}})

        assert text == (
            '{\n  "b": [\n    1,\n    2.5,\n    null,\n    true\n  ],\n'
            '  "a": {\n    "z": "text",\n    "y": {}\n  }\n}\n'
        )

    def test_keys_keep_their_order(self) -> None:
        text = canonical_text({"b": 1, "a": 2})

        assert text.index('"b"') < text.index('"a"')

    def test_two_space_indent_and_one_final_newline(self) -> None:
        text = canonical_text({"a": {"b": [1]}})

        assert text == '{\n  "a": {\n    "b": [\n      1\n    ]\n  }\n}\n'

    def test_non_ascii_text_is_escaped_as_the_hook_does(self) -> None:
        assert canonical_text({"k": "é—😀"}) == '{\n  "k": "\\u00e9\\u2014\\ud83d\\ude00"\n}\n'

    def test_writing_a_second_time_changes_nothing(self) -> None:
        once = canonical_text({"a": [1.0, 1e3, 0.10], "b": "é"})

        assert canonical_text(json.loads(once)) == once

    def test_no_line_ends_with_a_space(self) -> None:
        text = canonical_text({"a": ["x ", " y"], "b": {"c": "d  "}})

        assert all(not line.endswith(" ") for line in text.splitlines())

    def test_a_value_json_cannot_hold_is_refused(self) -> None:
        with pytest.raises(TypeError):
            canonical_text({"a": {1, 2}})


class TestSha256:
    @pytest.mark.parametrize(
        ("data", "digest"),
        [
            (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        ],
    )
    def test_the_digest_is_the_sha256_in_lower_case_hex(self, data: bytes, digest: str) -> None:
        assert sha256_hex(data) == digest

    def test_one_byte_changes_it(self) -> None:
        assert sha256_hex(b"abc") != sha256_hex(b"abd")


class TestParseDocument:
    def test_a_json_object_is_read(self) -> None:
        assert parse_document(b'{"a": [1, {"b": null}]}', "the answer") == {"a": [1, {"b": None}]}

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (b"", "the answer is not valid JSON"),
            (b"<html>not found</html>", "the answer is not valid JSON"),
            (b'{"a": 1', "the answer is not valid JSON"),
            (b'{"a": 1, "a": 2}', "the key 'a' appears twice"),
            (b'{"a": NaN}', "NaN is not a finite JSON number"),
            (b'{"a": Infinity}', "Infinity is not a finite JSON number"),
            (b'{"a": 1e999}', "not a finite JSON number"),
            (b"\xff\xfe{}", "the answer is not valid JSON"),
            (b"\xef\xbb\xbf{}", "the answer is not valid JSON"),
            (b"[" * 100_000, "nested too deeply"),
            (b"[]", "the answer must be a JSON object, got []"),
            (b'"text"', "the answer must be a JSON object, got 'text'"),
            (b"3", "the answer must be a JSON object, got 3"),
            (b"null", "the answer must be a JSON object, got None"),
        ],
    )
    def test_anything_but_a_strict_json_object_is_refused(self, data: bytes, message: str) -> None:
        with pytest.raises(SchemaDataError, match=re.escape(message)):
            parse_document(data, "the answer")

    def test_the_refusal_is_a_fal_error_that_names_what_was_read(self) -> None:
        with pytest.raises(FalError, match=r"schema file x\.json is not valid JSON"):
            parse_document(b"", "schema file x.json")

    def test_the_text_may_be_non_ascii(self) -> None:
        assert parse_document('{"k": "é😀"}'.encode(), "x") == {"k": "é😀"}


class TestIndexEntry:
    def make(self) -> IndexEntry:
        return entry_for(FIRST)

    @pytest.mark.parametrize(
        ("offset", "age", "stale"),
        [
            (0, 0, False),
            (1, 1, False),
            (STALE_AFTER_DAYS - 1, STALE_AFTER_DAYS - 1, False),
            (STALE_AFTER_DAYS, STALE_AFTER_DAYS, False),
            (STALE_AFTER_DAYS + 1, STALE_AFTER_DAYS + 1, True),
            (400, 400, True),
            (-5, -5, False),
        ],
    )
    def test_a_schema_is_stale_after_ninety_days(self, offset: int, age: int, stale: bool) -> None:
        today = DAY + timedelta(days=offset)
        entry = self.make()

        assert (entry.age_days(today), entry.is_stale(today)) == (age, stale)

    def test_the_stale_limit_is_ninety_days(self) -> None:
        assert STALE_AFTER_DAYS == 90

    @pytest.mark.parametrize("today", [datetime(2026, 10, 24, 12, 0), "2026-10-24", None, 20261024])
    def test_a_day_that_is_no_plain_date_is_refused(self, today: object) -> None:
        with pytest.raises(ValueError, match="today must be a date without a time"):
            self.make().age_days(today)  # type: ignore[arg-type]

    def test_the_entry_is_a_value(self) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            self.make().url = "https://fal.ai/x"  # type: ignore[misc]

    def test_it_is_written_with_the_fields_in_a_fixed_order(self) -> None:
        entry = IndexEntry(FIRST, schema_url(FIRST), DAY, 10, digest_of("a"), 20, digest_of("b"))

        assert list(entry.as_json().items()) == [
            ("url", schema_url(FIRST)),
            ("fetched_on", "2026-10-24"),
            ("body_bytes", 10),
            ("body_sha256", digest_of("a")),
            ("file_bytes", 20),
            ("file_sha256", digest_of("b")),
        ]


class TestIndexText:
    def entries(self) -> list[IndexEntry]:
        return [entry_for("b/two"), entry_for("a/one"), entry_for("c/three")]

    def test_entries_are_sorted_by_endpoint(self) -> None:
        document = json.loads(index_text(self.entries()))

        assert list(document["schemas"]) == ["a/one", "b/two", "c/three"]

    def test_the_order_given_does_not_matter(self) -> None:
        entries = self.entries()

        assert index_text(entries) == index_text(reversed(entries))

    def test_the_text_is_canonical(self) -> None:
        text = index_text(self.entries())

        assert text == canonical_text(json.loads(text))

    def test_it_reads_back_as_the_same_entries(self) -> None:
        entries = self.entries()

        parsed = parse_index(json.loads(index_text(entries)))

        assert parsed == {entry.endpoint: entry for entry in entries}

    def test_it_carries_the_schema_version(self) -> None:
        assert json.loads(index_text(self.entries()))["schema_version"] == 1

    def test_it_accepts_any_iterable(self) -> None:
        assert index_text(iter(self.entries())) == index_text(self.entries())


class TestParseIndex:
    def test_a_valid_index_gives_typed_entries(self) -> None:
        parsed = parse_index(index_json())

        assert list(parsed) == [FIRST, SECOND]
        assert parsed[FIRST] == IndexEntry(
            endpoint=FIRST,
            url=schema_url(FIRST),
            fetched_on=date(2026, 10, 24),
            body_bytes=1200,
            body_sha256=digest_of("a"),
            file_bytes=1500,
            file_sha256=digest_of("b"),
        )

    @pytest.mark.parametrize(
        ("document", "message"),
        [
            ([], r"schema index: the file: must be an object, got \[\]"),
            ("text", "the file: must be an object"),
            (index_json(schema_version=MISSING), "the file: lacks schema_version"),
            (index_json(schemas=MISSING), "the file: lacks schemas"),
            (index_json(extra=1), "the file: has unexpected extra"),
            (index_json(schema_version=2), "schema_version: must be 1, got 2"),
            (index_json(schema_version="1"), "schema_version: must be 1, got '1'"),
            (index_json(schema_version=True), "schema_version: must be 1, got True"),
            (index_json(schema_version=1.0), "schema_version: must be 1, got 1.0"),
            (with_entries({}), "schemas: must name at least one endpoint"),
            (with_entries([]), "schemas: must be an object"),
            (with_entries({"bad_id": entry_json()}), "schemas/bad_id: is not a usable endpoint id"),
            (with_entries({"a/b/": entry_json()}), "schemas/a/b/: is not a usable endpoint id"),
            (with_entries({FIRST: "text"}), f"schemas/{FIRST}: must be an object"),
            (with_entries({FIRST: []}), f"schemas/{FIRST}: must be an object"),
        ],
    )
    def test_a_document_that_is_no_index_is_refused_with_the_place(
        self, document: object, message: str
    ) -> None:
        with pytest.raises(SchemaDataError, match=message):
            parse_index(document)

    @pytest.mark.parametrize(
        "field",
        ["url", "fetched_on", "body_bytes", "body_sha256", "file_bytes", "file_sha256"],
    )
    def test_a_missing_field_is_named(self, field: str) -> None:
        with pytest.raises(SchemaDataError, match=f"schemas/{FIRST}: lacks {field}"):
            parse_index(with_entry(**{field: MISSING}))

    def test_an_unexpected_field_is_named(self) -> None:
        with pytest.raises(SchemaDataError, match=f"schemas/{FIRST}: has unexpected file"):
            parse_index(with_entry(file="x.json"))

    @pytest.mark.parametrize(
        "url",
        [
            "http://fal.ai/api/openapi/queue/openapi.json?endpoint_id=vendor/model",
            "https://example.com/api/openapi/queue/openapi.json?endpoint_id=vendor/model",
            "https://fal.ai.example.com/openapi.json",
            "https://notfal.ai/openapi.json",
            "https://sub.fal.ai/openapi.json",
            "ftp://fal.ai/openapi.json",
            "//fal.ai/openapi.json",
            "fal.ai/openapi.json",
            "https://fal.ai/a b",
            "",
            None,
            5,
        ],
    )
    def test_the_address_must_be_https_on_fal_ai(self, url: object) -> None:
        with pytest.raises(SchemaDataError, match=f"schemas/{FIRST}/url: must be an"):
            parse_index(with_entry(url=url))

    @pytest.mark.parametrize(
        "day",
        ["2026-13-01", "2026-02-30", "24.10.2026", "2026-1-5", "20261024", "", 20261024, None],
    )
    def test_the_date_must_be_a_real_calendar_day(self, day: object) -> None:
        with pytest.raises(
            SchemaDataError, match=f"schemas/{FIRST}/fetched_on: must be a date written YYYY-MM-DD"
        ):
            parse_index(with_entry(fetched_on=day))

    @pytest.mark.parametrize("field", ["body_bytes", "file_bytes"])
    @pytest.mark.parametrize("size", [0, -1, 1.5, 12.0, "12", True, None, [1]])
    def test_a_size_is_a_whole_count_of_one_or_more(self, field: str, size: object) -> None:
        with pytest.raises(
            SchemaDataError, match=f"schemas/{FIRST}/{field}: must be a whole number, 1 or more"
        ):
            parse_index(with_entry(**{field: size}))

    @pytest.mark.parametrize("field", ["body_sha256", "file_sha256"])
    @pytest.mark.parametrize(
        "digest",
        [
            "",
            "a" * 63,
            "a" * 65,
            "A" * 64,
            "g" * 64,
            " " + "a" * 63,
            "a" * 64 + "\n",
            5,
            int("1" * 64),
            None,
        ],
    )
    def test_a_digest_is_64_lower_case_hex_digits(self, field: str, digest: object) -> None:
        with pytest.raises(
            SchemaDataError, match=f"schemas/{FIRST}/{field}: must be 64 lower-case hex digits"
        ):
            parse_index(with_entry(**{field: digest}))

    def test_the_origin_leads_every_message(self) -> None:
        with pytest.raises(SchemaDataError, match=r"^/tmp/x/index.json: schemas: must name"):
            parse_index(with_entries({}), "/tmp/x/index.json")

    def test_a_size_of_one_is_enough(self) -> None:
        assert parse_index(with_entry(body_bytes=1, file_bytes=1))[FIRST].body_bytes == 1


class TestReadIndex:
    def test_a_file_is_read(self, make_file: WriteFile) -> None:
        path = make_file("schemas/index.json", json.dumps(index_json()))

        assert list(read_index(path)) == [FIRST, SECOND]

    def test_a_missing_file_is_a_data_error_that_names_the_path(self, tmp_path: Path) -> None:
        with pytest.raises(SchemaDataError, match=r"schema index not found: .*absent\.json"):
            read_index(tmp_path / "absent.json")

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"", "is not valid JSON"),
            (b"{", "is not valid JSON"),
            (b"\xff", "is not UTF-8 text"),
            (b'{"schema_version": 1, "schema_version": 1, "schemas": {}}', "appears twice"),
            (b'{"schema_version": 1, "schemas": {}}', "schemas: must name at least one"),
        ],
    )
    def test_a_file_that_is_no_index_is_refused(
        self, make_file: WriteFile, content: bytes, message: str
    ) -> None:
        with pytest.raises(SchemaDataError, match=message):
            read_index(make_file("index.json", content))

    def test_a_refusal_leads_with_the_path_of_the_file(self, make_file: WriteFile) -> None:
        path = make_file("index.json", b'{"schema_version": 1, "schemas": {}}')

        with pytest.raises(SchemaDataError, match=rf"^{re.escape(str(path))}: schemas: must name"):
            read_index(path)

    def test_the_number_of_pinned_endpoints_is_logged(
        self, make_file: WriteFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = make_file("schemas/index.json", json.dumps(index_json()))

        with caplog.at_level(logging.DEBUG):
            read_index(path)

        assert f"schema index {path}: 2 pinned endpoints" in caplog.text

    def test_a_folder_in_place_of_the_file_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(SchemaDataError, match="schema index is not a file"):
            read_index(tmp_path)

    def test_the_failure_is_logged_with_the_path(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with pytest.raises(SchemaDataError):
            read_index(tmp_path / "absent.json")

        assert "absent.json cannot be read" in caplog.text


class TestPlaces:
    def test_the_index_has_a_fixed_name(self) -> None:
        assert INDEX_NAME == "index.json"

    def test_not_pinned_is_a_kind_of_data_error(self) -> None:
        assert issubclass(NotPinnedError, SchemaDataError)
        assert issubclass(SchemaDataError, FalError)

    def test_the_digest_helper_of_the_tests_agrees_with_the_code(self) -> None:
        assert sha256(b"abc") == sha256_hex(b"abc")
