"""Holds the document of a section to the contract schema; without jsonschema nothing is written."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from dvrkit.manifest import strict_validator
from dvrkit.optional import require_package
from dvrkit.paths import DATA_DIR
from dvrkit.report import clipped, quoted
from dvrkit.strict_json import loads_strict

LOG = logging.getLogger(__name__)

SCHEMA_PATH = DATA_DIR / "contracts" / "review-page.schema.json"
ROOT = "(document)"


@dataclass(frozen=True)
class SchemaCheck:
    """What the schema said of a document."""

    problems: tuple[str, ...] = ()


def _place(path: tuple[object, ...]) -> str:
    return "/" + "/".join(str(part) for part in path) if path else ROOT


def check_section(document: Mapping[str, object]) -> SchemaCheck:
    """The problems the schema finds in a document, each with the place it is at; a missing
    jsonschema is a MissingPackageError, so an unchecked page is never written."""
    if not isinstance(document, Mapping):
        raise ValueError(f"document must be a mapping, got {quoted(document)}")
    jsonschema = require_package("jsonschema", "checking the page data against its schema")
    schema = loads_strict(SCHEMA_PATH.read_text(encoding="utf-8"))
    if not isinstance(schema, dict):
        raise ValueError(f"{SCHEMA_PATH} must hold a JSON object")
    validator = strict_validator(jsonschema)(schema)
    errors = sorted(
        validator.iter_errors(document), key=lambda error: [str(p) for p in error.absolute_path]
    )
    problems = tuple(
        f"{_place(tuple(error.absolute_path))}: {clipped(error.message)}" for error in errors
    )
    LOG.info("schema check: %d problem(s)", len(problems))
    return SchemaCheck(problems)
