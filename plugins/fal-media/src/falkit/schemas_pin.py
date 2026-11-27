"""Pins the queue OpenAPI document of each priced endpoint: fetch, check, store, record."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Protocol, TextIO

from falkit.clock import Today
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_SETUP, configure_logging, refuse
from falkit.config import MODELS_PATH, SCHEMAS_DIR
from falkit.errors import FalError
from falkit.models import Models
from falkit.schemas import check_document
from falkit.schemas_http import FetchError, HttpsTransport
from falkit.schemas_index import (
    INDEX_NAME,
    IndexEntry,
    SchemaDataError,
    canonical_text,
    file_name,
    index_text,
    parse_document,
    read_index,
    require_endpoint,
    schema_url,
    sha256_hex,
)
from falkit.text import one_line, quoted
from falkit.validate import require_day

LOG = logging.getLogger(__name__)

PROG = "pin_schemas"
Status = Literal["new", "kept", "unchanged", "changed", "failed"]
STATUSES: tuple[Status, ...] = ("new", "kept", "unchanged", "changed", "failed")
# The checks an unusable document is refused by: raises SchemaDataError, returns nothing.
DocumentCheck = Callable[[str, Mapping[str, object]], None]
_DIGEST_SHOWN = 12


class Transport(Protocol):
    def get(self, url: str) -> bytes:
        """The body of an https answer from fal.ai; raises FetchError for anything else."""


@dataclass(frozen=True)
class PinOutcome:
    endpoint: str
    status: Status
    detail: str


def write_new(path: Path, data: bytes) -> None:
    """Creates the file and fails if the name is taken, so a pinned file is never overwritten."""
    with path.open("xb") as handle:
        handle.write(data)


def replace_file(path: Path, data: bytes) -> None:
    """Swaps the content in one step: a crash leaves the old file or the new one, never half."""
    part = path.with_name(f"{path.name}.part")
    try:
        part.write_bytes(data)
        os.replace(part, path)
    except OSError:
        part.unlink(missing_ok=True)
        raise


def _shown(digest: str) -> str:
    return digest[:_DIGEST_SHOWN]


class SchemaPinner:
    """Fetches the documents of endpoints and keeps the folder and its index in step."""

    def __init__(
        self,
        transport: Transport,
        folder: Path,
        today: Today = date.today,
        check: DocumentCheck | None = None,
    ) -> None:
        self._transport = transport
        self._folder = folder
        self._index_path = folder / INDEX_NAME
        self._today = today
        self._check = check

    def pin(self, endpoints: Sequence[str], refresh: bool = False) -> tuple[PinOutcome, ...]:
        """One outcome per endpoint; a pinned one is not fetched again unless `refresh` is set."""
        ids = [require_endpoint(endpoint) for endpoint in endpoints]
        if not ids:
            raise ValueError("endpoints must name at least one endpoint")
        if len(set(ids)) != len(ids):
            raise ValueError("endpoints must not repeat")
        day = require_day(self._today(), "today")
        self._folder.mkdir(parents=True, exist_ok=True)
        entries = read_index(self._index_path) if self._index_path.exists() else {}
        outcomes = []
        for endpoint in ids:
            outcomes.append(self._pin_one(endpoint, entries, day, refresh))
        return tuple(outcomes)

    def _pin_one(
        self, endpoint: str, entries: dict[str, IndexEntry], day: date, refresh: bool
    ) -> PinOutcome:
        try:
            return self._pin(endpoint, entries, day, refresh)
        except (FetchError, SchemaDataError, OSError) as error:
            LOG.warning("%s was not pinned: %s", endpoint, error)
            return PinOutcome(endpoint, "failed", one_line(str(error)))

    def _pin(
        self, endpoint: str, entries: dict[str, IndexEntry], day: date, refresh: bool
    ) -> PinOutcome:
        path = self._folder / file_name(endpoint)
        known = entries.get(endpoint)
        if path.exists() and not refresh:
            return self._kept(endpoint, path, known)
        url = schema_url(endpoint)
        body = self._transport.get(url)
        document = parse_document(body, f"the answer for {endpoint}")
        if self._check is not None:
            self._check(endpoint, document)
        data = canonical_text(document).encode("utf-8")
        entry = IndexEntry(
            endpoint, url, day, len(body), sha256_hex(body), len(data), sha256_hex(data)
        )
        status = self._store(path, data)
        entries[endpoint] = entry
        replace_file(self._index_path, index_text(entries.values()).encode("utf-8"))
        LOG.info("%s: %s", endpoint, status)
        return PinOutcome(endpoint, status, _describe(status, known, entry))

    @staticmethod
    def _kept(endpoint: str, path: Path, known: IndexEntry | None) -> PinOutcome:
        if known is None:
            raise SchemaDataError(
                f"{path.name} exists but {INDEX_NAME} has no entry for it; "
                "run with --refresh to fetch it again"
            )
        actual = sha256_hex(path.read_bytes())
        if actual != known.file_sha256:
            raise SchemaDataError(
                f"{path.name} (sha256 {_shown(actual)}) differs from {INDEX_NAME} "
                f"(sha256 {_shown(known.file_sha256)}); run with --refresh to pin it again"
            )
        LOG.info("%s is already pinned; no fetch", endpoint)
        return PinOutcome(endpoint, "kept", f"pinned on {known.fetched_on.isoformat()}")

    @staticmethod
    def _store(path: Path, data: bytes) -> Status:
        if not path.exists():
            write_new(path, data)
            return "new"
        if path.read_bytes() == data:
            return "unchanged"
        replace_file(path, data)
        return "changed"


def _describe(status: Status, old: IndexEntry | None, entry: IndexEntry) -> str:
    if status == "new":
        return f"{entry.file_bytes} bytes, sha256 {_shown(entry.file_sha256)}"
    if status == "unchanged":
        return f"same content, dated {entry.fetched_on.isoformat()} again"
    if old is None:
        return f"replaces a file the index did not list, sha256 {_shown(entry.file_sha256)}"
    return (
        f"sha256 {_shown(old.file_sha256)} -> {_shown(entry.file_sha256)}, "
        f"{old.file_bytes} -> {entry.file_bytes} bytes"
    )


def _line(outcome: PinOutcome) -> str:
    return f"{outcome.status:<9} {one_line(outcome.endpoint)}  {outcome.detail}"


def report_text(outcomes: Sequence[PinOutcome]) -> str:
    """A line per endpoint and a count per status at the end."""
    lines = [_line(outcome) for outcome in outcomes]
    counts = ", ".join(
        f"{sum(outcome.status == status for outcome in outcomes)} {status}" for status in STATUSES
    )
    noun = "endpoint" if len(outcomes) == 1 else "endpoints"
    lines.append(f"{len(outcomes)} {noun}: {counts}")
    return "\n".join(lines) + "\n"


def selected_endpoints(only: Sequence[str], known: Sequence[str]) -> tuple[str, ...]:
    """Every known endpoint, or the ones asked for; an id the price data lacks is refused."""
    if not only:
        return tuple(known)
    unknown = [endpoint for endpoint in only if endpoint not in known]
    if unknown:
        shown = ", ".join(quoted(endpoint) for endpoint in unknown)
        raise ValueError(f"not an endpoint of the price data: {shown}")
    return tuple(dict.fromkeys(only))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Pin the queue OpenAPI document of every endpoint in the price data from fal.ai's "
            "public documentation. No key is used. Existing files are kept unless --refresh."
        ),
    )
    parser.add_argument(
        "--refresh", action="store_true", help="fetch again and replace what is pinned"
    )
    parser.add_argument(
        "--only", action="append", default=[], metavar="ENDPOINT", help="pin this endpoint only"
    )
    parser.add_argument("--dir", type=Path, default=SCHEMAS_DIR, help="the folder of the documents")
    parser.add_argument("--models", type=Path, default=MODELS_PATH, help="the price data file")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    return parser


def main(
    argv: Sequence[str] | None = None,
    transport: Transport | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    out, err = sys.stdout if out is None else out, sys.stderr if err is None else err
    try:
        known = Models.load(args.models).endpoints()
        chosen = selected_endpoints(args.only, known)
    except ValueError as error:
        return refuse(PROG, err, error)
    except (FalError, OSError) as error:
        return refuse(PROG, err, error, EXIT_SETUP)
    pinner = SchemaPinner(
        HttpsTransport() if transport is None else transport, args.dir, check=check_document
    )
    try:
        outcomes = pinner.pin(chosen, args.refresh)
    except ValueError as error:
        LOG.warning("the pin was refused before any fetch: %s", error)
        return refuse(PROG, err, error)
    except (SchemaDataError, OSError) as error:
        return refuse(PROG, err, error, EXIT_SETUP)
    out.write(report_text(outcomes))
    failed = [outcome for outcome in outcomes if outcome.status == "failed"]
    if failed:
        err.write(f"{PROG}: {len(failed)} of {len(outcomes)} endpoints were not pinned\n")
        return EXIT_FAILED
    return EXIT_OK
