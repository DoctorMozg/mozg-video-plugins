"""Checks an assembly manifest: its schema first, then the rules a schema cannot state."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

from dvrkit.manifest_checks import Finding, file_findings, media_path, semantic_findings
from dvrkit.manifest_lift import (
    RemovedField,
    lift_manifest,
    lifts_to,
    read_minors,
    removed_fields,
    version_parts,
    without_removed,
)
from dvrkit.optional import require_package
from dvrkit.paths import DATA_DIR
from dvrkit.report import and_list, clipped, quoted
from dvrkit.strict_json import loads_strict
from dvrkit.validate import is_number

__all__ = [
    "MAX_DEPTH",
    "SCHEMA_PATH",
    "CheckReport",
    "Finding",
    "ManifestChecker",
    "media_path",
    "not_json_report",
    "strict_validator",
]

logger = logging.getLogger("dvrkit.manifest")

SCHEMA_PATH = DATA_DIR / "contracts" / "assembly-manifest.schema.json"
# A manifest nests five levels deep; this is far past that and well short of the parser's limit.
MAX_DEPTH = 32
# The version the schema pins is read, and so are every earlier minor of its major and 0.1 to 0.4:
# a minor only adds fields, so an older one means the same. A schema of 1.0 or later has such a
# document lifted to its own version, see manifest_lift.
TOO_DEEP = "too_deep"
REMOVED_FIELD = "removed_field"
_INDEX = re.compile(r"[0-9]{1,18}")


def _segment_key(segment: str) -> tuple[int, int, str]:
    """Indexes sort as numbers and before names, so /shots/2 comes before /shots/10."""
    return (0, int(segment), "") if _INDEX.fullmatch(segment) else (1, 0, segment)


def _order(finding: Finding) -> tuple[tuple[tuple[int, int, str], ...], str, str, str]:
    keys = tuple(_segment_key(segment) for segment in finding.path.split("/"))
    # The raw path comes last: "7" and "007" are one number, and key order in a file means nothing.
    return keys, finding.code, finding.message, finding.path


@dataclass(frozen=True)
class CheckReport:
    """What the checks found in one manifest; the findings come in a fixed order."""

    manifest_id: str | None
    findings: tuple[Finding, ...]

    def __post_init__(self) -> None:
        if self.manifest_id is not None and not isinstance(self.manifest_id, str):
            raise ValueError(f"manifest_id must be a text or None, got {quoted(self.manifest_id)}")
        for finding in self.findings:
            if not isinstance(finding, Finding):
                raise ValueError(f"findings must hold Finding objects, got {quoted(finding)}")
        object.__setattr__(self, "findings", tuple(sorted(self.findings, key=_order)))

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)

    @property
    def warned(self) -> bool:
        return any(finding.level == "warn" for finding in self.findings)

    @property
    def counts(self) -> dict[str, int]:
        return {
            level: sum(1 for finding in self.findings if finding.level == level)
            for level in ("fail", "warn")
        }


def not_json_report(message: str) -> CheckReport:
    """The report for text that is no JSON at all: one failure that carries the parser's words."""
    return CheckReport(None, (Finding("fail", "json", "", message),))


def _pointer(trail: Iterable[object]) -> str:
    """A JSON Pointer; keys come from the file and can be anything, so the result is cut."""
    text = "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in trail)
    return clipped(text)


def _unfit_number(value: object) -> str | None:
    """Why a number cannot be worked with: JSON Schema bounds let all of these through."""
    if isinstance(value, bool) or not isinstance(value, int | float) or is_number(value):
        return None
    if isinstance(value, int):
        return f"an integer of {value.bit_length()} bits is too large to be a number"
    return f"{value!r} is not a finite number"


def _json_problems(document: object) -> list[Finding]:
    """Numbers that are not finite and nesting no manifest has, found without recursion."""
    found: list[Finding] = []
    pending: list[tuple[object, tuple[str, ...]]] = [(document, ())]
    while pending:
        node, trail = pending.pop()
        if isinstance(node, dict | list):
            if len(trail) >= MAX_DEPTH:
                message = f"nested deeper than {MAX_DEPTH} levels, which no manifest is"
                found.append(Finding("fail", TOO_DEEP, _pointer(trail), message))
                continue
            children = node.items() if isinstance(node, dict) else enumerate(node)
            pending.extend((child, (*trail, str(key))) for key, child in children)
            continue
        reason = _unfit_number(node)
        if reason is not None:
            found.append(Finding("fail", "non_finite_number", _pointer(trail), reason))
    return found


def _matches(pattern: str, text: str) -> bool:
    # ECMA 262 ends the text at a final `$` and reads \d as ASCII; Python lets "\n" follow `$`.
    body = pattern[:-1]
    if pattern.endswith("$") and (len(body) - len(body.rstrip("\\"))) % 2 == 0:
        pattern = body + r"\Z"
    return re.search(pattern, text, re.ASCII) is not None


class _SchemaError(Protocol):
    @property
    def message(self) -> str: ...

    @property
    def validator(self) -> object: ...

    @property
    def absolute_path(self) -> Iterable[object]: ...


class _Validator(Protocol):
    def iter_errors(self, instance: object) -> Iterable[_SchemaError]: ...


class _ValidatorClass(Protocol):
    def __call__(self, schema: Mapping[str, object]) -> _Validator: ...

    def check_schema(self, schema: Mapping[str, object]) -> None: ...


def strict_validator(jsonschema: ModuleType) -> _ValidatorClass:
    """Draft 2020-12 with the pattern keyword read the way the standard reads it."""

    def pattern(
        validator: object, wanted: str, instance: object, schema: object
    ) -> Iterator[object]:
        if isinstance(instance, str) and not _matches(wanted, instance):
            yield jsonschema.ValidationError(f"{instance!r} does not match {wanted!r}")

    extended = jsonschema.validators.extend(jsonschema.Draft202012Validator, {"pattern": pattern})
    return cast("_ValidatorClass", extended)


def _pinned_version(schema: Mapping[str, object]) -> str:
    properties = schema.get("properties")
    pinned = properties.get("contract_version") if isinstance(properties, Mapping) else None
    version = pinned.get("const") if isinstance(pinned, Mapping) else None
    if not isinstance(version, str) or not version:
        raise ValueError("the schema must pin properties.contract_version to a text with const")
    return version


def _removed_finding(field: RemovedField) -> Finding:
    message = (
        f"{field.name} was removed from the {field.holder} in assembly-manifest 1.0.0, "
        "and nothing read it; delete it"
    )
    return Finding("fail", REMOVED_FIELD, field.pointer, message)


def _manifest_id(document: object) -> str | None:
    found = document.get("manifest_id") if isinstance(document, dict) else None
    return found if isinstance(found, str) and found else None


def _folder_to_verify(base: Path | None, verify_files: bool) -> Path | None:
    """Checks the two arguments; gives the folder to look for files in, None to skip them."""
    if base is not None and not isinstance(base, Path):
        raise ValueError(f"base must be a Path or None, got {quoted(base)}")
    if not isinstance(verify_files, bool):
        raise ValueError(f"verify_files must be True or False, got {quoted(verify_files)}")
    if verify_files and base is None:
        raise ValueError("verify_files needs base, the folder of the manifest, to look in")
    return base if verify_files else None


class ManifestChecker:
    """Checks manifests against one schema, and against the rules the schema cannot say."""

    def __init__(self, schema: Mapping[str, object]) -> None:
        if not isinstance(schema, Mapping):
            raise ValueError(f"schema must be a JSON object, got {quoted(schema)}")
        self._version = _pinned_version(schema)
        pinned = version_parts(self._version)
        self._lifts = lifts_to(self._version)
        self._minors = read_minors(self._version)
        # A version that is not three numbers can only be read as it is written.
        self._known = and_list(
            [f"{major}.{minor}.x" for major, minor in self._minors]
            + ([] if pinned else [quoted(self._version)])
        )
        jsonschema = require_package("jsonschema", "checking a manifest against its schema")
        validator_class = strict_validator(jsonschema)
        try:
            validator_class.check_schema(schema)
        except jsonschema.SchemaError as error:
            raise ValueError(
                f"the manifest schema is not a valid JSON Schema: {clipped(error.message)}"
            ) from error
        self._validator = validator_class(schema)

    @classmethod
    def bundled(cls) -> ManifestChecker:
        """The checker for the schema copy that ships with the plugin."""
        schema = loads_strict(SCHEMA_PATH.read_text(encoding="utf-8"))
        if not isinstance(schema, dict):
            raise ValueError(f"{SCHEMA_PATH} must hold a JSON object")
        return cls(schema)

    def lifted(self, document: Mapping[str, object]) -> Mapping[str, object]:
        """The document in the shape of the pinned version when it is an earlier one it lifts."""
        # An object lifts to an object; the cast only tells the type checker what the lift keeps.
        return cast("Mapping[str, object]", lift_manifest(document, self._version))

    def check_text(
        self, text: str, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport:
        """Checks JSON text; text that is no JSON is a finding and not an error."""
        if not isinstance(text, str):
            raise ValueError(f"text must be a str, got {quoted(text)}")
        folder = _folder_to_verify(base, verify_files)
        try:
            document = loads_strict(text)
        except ValueError as error:
            # Bad syntax, a repeated key and numbers past a float are all faults of the text.
            logger.warning("the text is not a manifest: %s", error)
            return not_json_report(str(error))
        return self.check_document(document, folder, verify_files)

    def check_document(
        self, document: object, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport:
        """Checks what json.loads gave; a bad document is a finding, a bad argument an error."""
        folder = _folder_to_verify(base, verify_files)
        manifest_id = _manifest_id(document)
        mismatch = self._version_mismatch(document)
        if mismatch is not None:
            logger.warning("%s; nothing else is checked", mismatch.message)
            return CheckReport(manifest_id, (mismatch,))
        if self._lifts:
            document = lift_manifest(document, self._version)
        problems = _json_problems(document)
        # A document too deep to read safely is not handed to the schema, whose messages quote it.
        if not any(problem.code == TOO_DEEP for problem in problems):
            problems += self._schema_problems(document)
        if problems:
            logger.info(
                "semantic checks skipped: %d problem(s) in the shape of the manifest", len(problems)
            )
            return CheckReport(manifest_id, tuple(problems))
        # The schema says the root is an object, and it passed.
        valid = cast("dict[str, object]", document)
        found = semantic_findings(valid)
        if folder is not None:
            found += file_findings(valid, folder)
        return CheckReport(manifest_id, tuple(found))

    def _version_mismatch(self, document: object) -> Finding | None:
        if not isinstance(document, dict) or "contract_version" not in document:
            return None
        found = document["contract_version"]
        if self._reads(found):
            return None
        return Finding(
            "fail",
            "contract_version",
            "/contract_version",
            f"manifest says {quoted(found)}, this checker reads {self._known}",
        )

    def _reads(self, version: object) -> bool:
        if version == self._version:
            return True
        minor = version_parts(version)
        return minor is not None and minor in self._minors

    def _schema_problems(self, document: object) -> list[Finding]:
        removed = removed_fields(document) if self._lifts else ()
        if removed:
            # Each one is named once, in words; the schema would only call it an extra key.
            logger.info("%d field(s) of a removed kind found", len(removed))
            document = without_removed(document)
        # An earlier minor that is read differs from the schema in the pinned version only.
        if isinstance(document, dict) and self._reads(document.get("contract_version")):
            document = {**document, "contract_version": self._version}
        schema_findings = [
            Finding(
                "fail", f"schema.{error.validator}", _pointer(error.absolute_path), error.message
            )
            for error in self._validator.iter_errors(document)
        ]
        return [*(_removed_finding(field) for field in removed), *schema_findings]
