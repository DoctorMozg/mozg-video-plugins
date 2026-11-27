"""The pinned OpenAPI documents: checked against the index on load, read for the submit input."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from falkit.clock import Today
from falkit.config import SCHEMAS_DIR, STALE_AFTER_DAYS
from falkit.schemas_index import (
    INDEX_NAME,
    IndexEntry,
    NotPinnedError,
    SchemaDataError,
    file_name,
    parse_document,
    read_index,
    require_endpoint,
    sha256_hex,
)
from falkit.schemas_input import InputSchema
from falkit.schemas_refs import Dereferencer
from falkit.text import quoted

LOG = logging.getLogger(__name__)

_SUBMIT = "post"
_MEDIA = "application/json"
_DIGEST_SHOWN = 12


def _reach(document: Mapping[str, object], keys: Sequence[str]) -> object:
    found: object = document
    for depth, key in enumerate(keys):
        if not isinstance(found, Mapping) or key not in found:
            raise SchemaDataError(f"the document has no {' > '.join(keys[: depth + 1])}")
        found = found[key]
    return found


def read_input(endpoint: str, document: Mapping[str, object]) -> dict[str, object]:
    """The input schema of the queue submit of `endpoint`, with every $ref inlined."""
    require_endpoint(endpoint)
    named = _reach(document, ("info", "x-fal-metadata", "endpointId"))
    if named != endpoint:
        raise SchemaDataError(f"the document is for {quoted(named)}, not for {quoted(endpoint)}")
    where = ("paths", f"/{endpoint}", _SUBMIT, "requestBody", "content", _MEDIA, "schema")
    inlined = Dereferencer(document).resolve(_reach(document, where))
    if not isinstance(inlined, dict) or not isinstance(inlined.get("properties"), Mapping):
        raise SchemaDataError(f"the submit input of {quoted(endpoint)} has no properties")
    return inlined


def check_document(endpoint: str, document: Mapping[str, object]) -> None:
    """Refuses a document that is not the queue OpenAPI of `endpoint`; used before pinning one."""
    read_input(endpoint, document)


class PinnedSchemas:
    """The documents of a folder, each read only if its file is the one the index recorded."""

    def __init__(self, folder: Path = SCHEMAS_DIR, today: Today = date.today) -> None:
        self._folder = folder
        self._today = today
        self._entries = read_index(folder / INDEX_NAME)

    def endpoints(self) -> tuple[str, ...]:
        return tuple(sorted(self._entries))

    def entry(self, endpoint: str) -> IndexEntry:
        found = self._entries.get(require_endpoint(endpoint))
        if found is None:
            raise NotPinnedError(
                f"no schema is pinned for {quoted(endpoint)}; "
                "pin it with scripts/pin_schemas.py after adding it to the price data"
            )
        return found

    def document(self, endpoint: str) -> dict[str, object]:
        """The pinned document; a file that is gone, or not as the index recorded it, raises."""
        entry = self.entry(endpoint)
        name = file_name(endpoint)
        try:
            data = (self._folder / name).read_bytes()
        except OSError as error:
            LOG.warning("the pinned file %s cannot be read: %s", name, error)
            raise SchemaDataError(f"the pinned file {name} cannot be read: {error}") from error
        actual = sha256_hex(data)
        if actual != entry.file_sha256 or len(data) != entry.file_bytes:
            LOG.warning("the pinned file %s differs from %s", name, INDEX_NAME)
            raise SchemaDataError(
                f"the pinned file {name} is not what {INDEX_NAME} recorded: it has "
                f"{len(data)} bytes, sha256 {actual[:_DIGEST_SHOWN]}; the index says "
                f"{entry.file_bytes} bytes, sha256 {entry.file_sha256[:_DIGEST_SHOWN]}; "
                "restore the file, or pin it again with --refresh"
            )
        return parse_document(data, f"the pinned file {name}")

    def input_schema(self, endpoint: str) -> InputSchema:
        """The submit input of an endpoint with its age; one older than 90 days is warned about."""
        schema = read_input(endpoint, self.document(endpoint))
        entry = self.entry(endpoint)
        today = self._today()
        if entry.is_stale(today):
            LOG.warning(
                "the pinned schema of %s is %d days old (pinned %s), older than %d days; "
                "pin it again with scripts/pin_schemas.py --refresh",
                endpoint,
                entry.age_days(today),
                entry.fetched_on.isoformat(),
                STALE_AFTER_DAYS,
            )
        return InputSchema(endpoint, entry.fetched_on, entry.age_days(today), schema)

    def stale(self) -> tuple[IndexEntry, ...]:
        """The entries older than 90 days today, oldest first."""
        today = self._today()
        old = [entry for entry in self._entries.values() if entry.is_stale(today)]
        return tuple(sorted(old, key=lambda entry: (entry.fetched_on, entry.endpoint)))
