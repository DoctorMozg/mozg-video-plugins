"""The index of the pinned OpenAPI documents: file names, digests, and one dated entry each."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from falkit.config import STALE_AFTER_DAYS
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, loads_strict, read_json_file
from falkit.text import quoted
from falkit.validate import is_sha256, is_whole, require_day

LOG = logging.getLogger(__name__)

INDEX_NAME = "index.json"
SCHEMA_VERSION = 1

FAL_HOST = "fal.ai"
OPENAPI_URL = f"https://{FAL_HOST}/api/openapi/queue/openapi.json"

_SUFFIX = ".openapi.json"
_SEPARATOR = "__"
# No underscore is allowed in an id, so the separator of the file name cannot be mistaken for one.
_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9.-]*"
ENDPOINT_ID = re.compile(rf"{_SEGMENT}(?:/{_SEGMENT})*")


class SchemaDataError(FalError):
    """A pinned schema, its index or the document inside breaks a rule; the message names where."""


class NotPinnedError(SchemaDataError):
    """No schema is pinned for the endpoint, so nothing can be said about its input."""


def require_endpoint(endpoint: object) -> str:
    if not isinstance(endpoint, str) or not ENDPOINT_ID.fullmatch(endpoint):
        raise ValueError(f"endpoint must be an id like vendor/model/name, got {quoted(endpoint)}")
    return endpoint


def schema_url(endpoint: str) -> str:
    """The keyless documentation address of the queue OpenAPI document of an endpoint."""
    query = urlencode({"endpoint_id": require_endpoint(endpoint)}, safe="/")
    return f"{OPENAPI_URL}?{query}"


def file_name(endpoint: str) -> str:
    """`vendor/model/name` becomes `vendor__model__name.openapi.json`: flat, and reversible."""
    return require_endpoint(endpoint).replace("/", _SEPARATOR) + _SUFFIX


def endpoint_of(name: str) -> str | None:
    """The endpoint a pinned file is named for; None for a name `file_name` cannot have made."""
    if not isinstance(name, str):
        raise ValueError(f"name must be a text, got {quoted(name)}")
    candidate = name.removesuffix(_SUFFIX).replace(_SEPARATOR, "/")
    if not ENDPOINT_ID.fullmatch(candidate) or file_name(candidate) != name:
        return None
    return candidate


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_text(document: object) -> str:
    """The document as the repository's pretty-format-json hook writes it, so a commit keeps it."""
    return json.dumps(document, indent=2, ensure_ascii=True) + "\n"


def parse_document(data: bytes, what: str) -> dict[str, object]:
    """A document read strictly: UTF-8, no repeated key, no NaN, and an object at the top."""
    try:
        document = loads_strict(data.decode("utf-8"))
    except ValueError as error:
        raise SchemaDataError(f"{what} is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise SchemaDataError(f"{what} must be a JSON object, got {quoted(document)}")
    return document


@dataclass(frozen=True)
class IndexEntry:
    """Where a pinned document came from, when, and the digests of what was fetched and stored."""

    endpoint: str
    url: str
    fetched_on: date
    body_bytes: int
    body_sha256: str
    file_bytes: int
    file_sha256: str

    def age_days(self, today: date) -> int:
        return (require_day(today, "today") - self.fetched_on).days

    def is_stale(self, today: date) -> bool:
        return self.age_days(today) > STALE_AFTER_DAYS

    def as_json(self) -> dict[str, object]:
        return {
            "url": self.url,
            "fetched_on": self.fetched_on.isoformat(),
            "body_bytes": self.body_bytes,
            "body_sha256": self.body_sha256,
            "file_bytes": self.file_bytes,
            "file_sha256": self.file_sha256,
        }


def index_text(entries: Iterable[IndexEntry]) -> str:
    """The index document for these entries, sorted by endpoint so that a re-run changes nothing."""
    ordered = sorted(entries, key=lambda entry: entry.endpoint)
    schemas = {entry.endpoint: entry.as_json() for entry in ordered}
    return canonical_text({"schema_version": SCHEMA_VERSION, "schemas": schemas})


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, SchemaDataError)

    def index(self, document: object) -> dict[str, IndexEntry]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "schemas"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        table = self.as_object(top["schemas"], "schemas")
        if not table:
            raise self.failure("schemas", "must name at least one endpoint")
        return {endpoint: self._entry(endpoint, raw) for endpoint, raw in table.items()}

    def _entry(self, endpoint: str, raw: object) -> IndexEntry:
        where = f"schemas/{endpoint}"
        if not ENDPOINT_ID.fullmatch(endpoint):
            raise self.failure(where, "is not a usable endpoint id")
        body = self.as_object(raw, where)
        self.require_keys(
            body,
            where,
            ("url", "fetched_on", "body_bytes", "body_sha256", "file_bytes", "file_sha256"),
        )
        return IndexEntry(
            endpoint=endpoint,
            url=self._fal_url(body, where),
            fetched_on=self.require_day(body, "fetched_on", where),
            body_bytes=self._size(body, "body_bytes", where),
            body_sha256=self._digest(body, "body_sha256", where),
            file_bytes=self._size(body, "file_bytes", where),
            file_sha256=self._digest(body, "file_sha256", where),
        )

    def _fal_url(self, body: Mapping[str, object], where: str) -> str:
        url = self.require_url(body, "url", where)
        if urlsplit(url).hostname != FAL_HOST:
            raise self.failure(
                f"{where}/url", f"must be an address on {FAL_HOST}, got {quoted(url)}"
            )
        return url

    def _size(self, body: Mapping[str, object], key: str, where: str) -> int:
        value = body[key]
        if not is_whole(value) or value < 1:
            raise self.failure(
                f"{where}/{key}", f"must be a whole number, 1 or more, got {quoted(value)}"
            )
        return value

    def _digest(self, body: Mapping[str, object], key: str, where: str) -> str:
        value = body[key]
        if not is_sha256(value):
            raise self.failure(
                f"{where}/{key}", f"must be 64 lower-case hex digits, got {quoted(value)}"
            )
        return value


def parse_index(document: object, origin: str = "schema index") -> dict[str, IndexEntry]:
    return _Reader(origin).index(document)


def read_index(path: Path) -> dict[str, IndexEntry]:
    """The entries of an index file; a file that is absent, not JSON or not an index raises."""
    try:
        document = read_json_file(path, "schema index")
    except (StrictJsonError, OSError) as error:
        LOG.warning("schema index %s cannot be read: %s", path, error)
        raise SchemaDataError(str(error)) from error
    entries = parse_index(document, str(path))
    LOG.debug("schema index %s: %d pinned endpoints", path, len(entries))
    return entries
