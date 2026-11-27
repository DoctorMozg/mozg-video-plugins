"""Builders and fakes shared by the tests of the pinned schemas and of the pin script."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from falkit.schemas_http import FetchError
from falkit.schemas_index import (
    INDEX_NAME,
    IndexEntry,
    canonical_text,
    file_name,
    index_text,
    schema_url,
)
from falkit.schemas_pin import PinOutcome

DAY = date(2026, 10, 24)
FIRST = "vendor/model"
SECOND = "vendor/model/edit"
MISSING = object()

Doc = dict[str, object]


def sha256(data: bytes) -> str:
    """The digest made here, apart from the code under test, so that a test cannot agree by echo."""
    return hashlib.sha256(data).hexdigest()


def digest_of(character: str) -> str:
    return character * 64


def entry_json(**changes: object) -> Doc:
    """One valid index entry as it is written to the file; MISSING removes a field."""
    body: Doc = {
        "url": schema_url(FIRST),
        "fetched_on": "2026-10-24",
        "body_bytes": 1200,
        "body_sha256": digest_of("a"),
        "file_bytes": 1500,
        "file_sha256": digest_of("b"),
    }
    body.update(changes)
    return {key: value for key, value in body.items() if value is not MISSING}


def index_json(**changes: object) -> Doc:
    """A valid index document with two entries; MISSING removes a top-level field."""
    body: Doc = {
        "schema_version": 1,
        "schemas": {FIRST: entry_json(), SECOND: entry_json(url=schema_url(SECOND))},
    }
    body.update(changes)
    return {key: value for key, value in body.items() if value is not MISSING}


def with_entry(**changes: object) -> Doc:
    """An index with the one endpoint FIRST, whose entry has the given fields changed."""
    return index_json(schemas={FIRST: entry_json(**changes)})


def with_entries(table: object) -> Doc:
    return index_json(schemas=table)


def entry_for(endpoint: str, day: date = DAY, body: bytes = b"{}") -> IndexEntry:
    """The entry the pinner makes for a document whose answer was `body`."""
    data = canonical_text(json.loads(body)).encode("utf-8")
    return IndexEntry(
        endpoint, schema_url(endpoint), day, len(body), sha256(body), len(data), sha256(data)
    )


def compact(document: object) -> bytes:
    """A document as a server might send it: no indentation, so it differs from the pinned file."""
    return json.dumps(document, separators=(",", ":")).encode("utf-8")


def pretty(document: object) -> bytes:
    """A document already in the pinned form, so the answer and the file are the same bytes."""
    return canonical_text(document).encode("utf-8")


def pinned_document(endpoint: str = FIRST, **fields: object) -> Doc:
    """A small stand-in for an OpenAPI document; the pin logic does not look inside."""
    return {"openapi": "3.0.4", "info": {"title": endpoint}, **fields}


DOC_ONE = pinned_document(FIRST, paths={"/one": {}})
DOC_TWO = pinned_document(SECOND, paths={"/two": {}})
BODY_ONE = compact(DOC_ONE)
BODY_TWO = compact(DOC_TWO)

TEXT_FIELD: Doc = {"type": "string", "minLength": 1, "title": "Prompt"}


def openapi_document(
    endpoint: str = FIRST,
    fields: Mapping[str, object] | None = None,
    components: Mapping[str, object] | None = None,
    required: Sequence[str] = ("prompt",),
) -> Doc:
    """A document shaped like the real ones: metadata, the submit path, a $ref to the input."""
    properties = {"prompt": TEXT_FIELD} if fields is None else dict(fields)
    return {
        "openapi": "3.0.4",
        "info": {
            "title": f"Queue OpenAPI for {endpoint}",
            "x-fal-metadata": {"endpointId": endpoint},
        },
        "paths": {
            f"/{endpoint}": {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ToyInput"}
                            }
                        },
                    }
                }
            }
        },
        "components": {
            "schemas": {
                "ToyInput": {
                    "type": "object",
                    "properties": properties,
                    "required": list(required),
                },
                **(components or {}),
            }
        },
    }


VALID_ONE = openapi_document(FIRST)
VALID_TWO = openapi_document(SECOND)
VALID_BODY_ONE = compact(VALID_ONE)
VALID_BODY_TWO = compact(VALID_TWO)


def statuses(outcomes: Sequence[PinOutcome]) -> list[tuple[str, str]]:
    return [(outcome.endpoint, outcome.status) for outcome in outcomes]


def index_of(folder: Path) -> dict[str, dict[str, object]]:
    """The entries of the index file as plain JSON, read apart from the code under test."""
    schemas: dict[str, dict[str, object]] = json.loads((folder / INDEX_NAME).read_text())["schemas"]
    return schemas


def files_of(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def snapshot(folder: Path) -> dict[str, bytes]:
    """Every file of the folder with its bytes, to show that a run left them alone."""
    return {name: (folder / name).read_bytes() for name in files_of(folder)}


def stamps(folder: Path) -> dict[str, int]:
    return {name: (folder / name).stat().st_mtime_ns for name in files_of(folder)}


def write_pinned(folder: Path, documents: Mapping[str, bytes], day: date = DAY) -> None:
    """Lays out a folder as the pinner leaves it: the files of the answers and the index."""
    folder.mkdir(parents=True, exist_ok=True)
    entries = []
    for endpoint, body in documents.items():
        entry = entry_for(endpoint, day, body)
        (folder / file_name(endpoint)).write_bytes(canonical_text(json.loads(body)).encode("utf-8"))
        entries.append(entry)
    (folder / "index.json").write_text(index_text(entries), encoding="utf-8")


class FakeTransport:
    """Answers each endpoint's address from a table of bodies or errors and notes every request."""

    def __init__(self, answers: Mapping[str, bytes | Exception]) -> None:
        self.answers = {schema_url(endpoint): answer for endpoint, answer in answers.items()}
        self.requested: list[str] = []

    def get(self, url: str) -> bytes:
        self.requested.append(url)
        answer = self.answers.get(url, FetchError(f"no answer is canned for {url}"))
        if isinstance(answer, Exception):
            raise answer
        return answer
