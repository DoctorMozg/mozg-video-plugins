"""Checks JSON against a contract schema, on the standard library, with the keywords contracts use.
A schema with any other keyword is refused on load, so a contract that outgrows this breaks a test.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import NoReturn

from pubkit.errors import DataFileError
from pubkit.schema_keywords import (
    Check,
    Problem,
    Schema,
    fits_all,
    fits_any,
    fits_conditionally,
    fits_items,
    fits_members,
    fits_none,
    fits_other_members,
    has_at_least_items,
    has_at_least_members,
    has_members,
    has_no_other_members,
    has_type,
    has_unique_items,
    is_above,
    is_at_least,
    is_at_most,
    is_equal_to,
    is_long_enough,
    is_one_of,
    is_short_enough,
    matches,
    needs_together,
    never,
    refers_to,
)
from pubkit.schema_pattern import compile_pattern
from pubkit.schema_values import TYPE_NAMES, integer_of, number_of
from pubkit.strict_json import read_json_file
from pubkit.text import clipped
from pubkit.validate import require_text

__all__ = [
    "BUNDLED_DIR",
    "DIALECT",
    "SUPPORTED_KEYWORDS",
    "ContractSchema",
    "Problem",
    "SchemaError",
    "bundled_contract",
    "pinned_version",
]

LOG = logging.getLogger(__name__)

DIALECT = "https://json-schema.org/draft/2020-12/schema"
BUNDLED_DIR = Path(__file__).resolve().parents[2] / "data" / "contracts"
SCHEMA_SUFFIX = ".schema.json"

# How much of a forbidden schema one message spells out.
_SHOWN_SCHEMA = 120
_ROOT = "#"
# References stay inside the contract: a definition under the top-level `$defs`, nothing else.
_REFERENCE = re.compile(r"#/\$defs/(?P<name>[A-Za-z0-9_.-]+)")
_CONTRACT_NAME = re.compile(r"[a-z][a-z0-9-]*")


class SchemaError(DataFileError):
    """A schema cannot be used: it is not JSON, or it uses what the validator does not read."""


@dataclass(frozen=True)
class _Use:
    """A keyword as one schema uses it: the schema, where it sits, and what it applies alike to."""

    keyword: str
    schema: Mapping[str, object]
    pointer: str
    # The definitions this schema also applies to the same instance, to find loops that never end.
    same: set[str]

    @property
    def value(self) -> object:
        return self.schema[self.keyword]

    @property
    def where(self) -> str:
        return f"{self.pointer}/{_escaped(self.keyword)}"


class _Compiler:
    """Turns a decoded schema into checks, refusing whatever it cannot be sure to read right."""

    def __init__(self, source: str) -> None:
        self._source = source
        self.definitions: dict[str, Schema] = {}
        self._same: dict[str, set[str]] = {}
        self._wanted: list[tuple[str, str]] = []

    def compile(self, document: object) -> Schema:
        if not isinstance(document, dict):
            self._refuse(_ROOT, "a contract schema must be a JSON object")
        if "$schema" not in document:
            self._refuse(_ROOT, f"a contract names its dialect with $schema, {DIALECT}")
        same: set[str] = set()
        root = self._schema(document, _ROOT, same)
        self._same[_ROOT] = same
        self._require_defined_references()
        self._require_no_idle_loop()
        return root

    def _schema(self, raw: object, pointer: str, same: set[str]) -> Schema:
        if raw is True:
            return Schema()
        if raw is False:
            return Schema((never(pointer),))
        if not isinstance(raw, dict):
            self._refuse(pointer, "must be an object, or true or false")
        checks: list[Check] = []
        for keyword in raw:
            handler = _HANDLERS.get(keyword)
            if handler is None:
                known = ", ".join(sorted(_HANDLERS))
                self._refuse(
                    f"{pointer}/{_escaped(keyword)}",
                    f"the keyword {keyword!r} is not one the validator reads; it reads {known}",
                )
            check = handler(self, _Use(keyword, raw, pointer, same))
            if check is not None:
                checks.append(check)
        return Schema(tuple(checks))

    def _refuse(self, where: str, reason: str) -> NoReturn:
        message = f"{self._source}: {where} {reason}"
        LOG.warning("refusing a schema: %s", message)
        raise SchemaError(message)

    def _require_root(self, use: _Use) -> None:
        if use.pointer != _ROOT:
            self._refuse(use.where, "belongs at the top of a contract, not in a subschema")

    def _text(self, use: _Use) -> str:
        if not isinstance(use.value, str):
            self._refuse(use.where, "must be text")
        return use.value

    def _object(self, use: _Use) -> dict[str, object]:
        if not isinstance(use.value, dict):
            self._refuse(use.where, "must be an object")
        return use.value

    def _list(self, use: _Use) -> list[object]:
        if not isinstance(use.value, list):
            self._refuse(use.where, "must be a list")
        return use.value

    def _texts(self, use: _Use, value: object) -> tuple[str, ...]:
        if isinstance(value, list):
            texts = tuple(item for item in value if isinstance(item, str))
            if len(texts) == len(value) and len(set(texts)) == len(texts):
                return texts
        self._refuse(use.where, "must be a list of texts, none twice")

    def _count(self, use: _Use) -> int:
        count = integer_of(use.value)
        if count is None or count < 0:
            self._refuse(use.where, "must be a whole number, 0 or more")
        return count

    def _number(self, use: _Use) -> int | float:
        number = number_of(use.value)
        if number is None:
            self._refuse(use.where, "must be a number")
        return number

    def _subschemas(self, use: _Use) -> tuple[Schema, ...]:
        items = self._list(use)
        if not items:
            self._refuse(use.where, "must list at least one schema")
        return tuple(
            self._schema(item, f"{use.where}/{index}", use.same) for index, item in enumerate(items)
        )

    def _require_defined_references(self) -> None:
        for name, where in self._wanted:
            if name not in self.definitions:
                self._refuse(where, f"refers to #/$defs/{name}, which the schema does not define")

    def _require_no_idle_loop(self) -> None:
        """A loop of references that looks at no more of the instance would never end."""
        finished: set[str] = set()

        def walk(name: str, trail: tuple[str, ...]) -> None:
            if name in trail:
                loop = (*trail[trail.index(name) :], name)
                self._refuse(
                    _ROOT, "has references that loop without looking deeper: " + _spelled(loop)
                )
            if name in finished:
                return
            for target in sorted(self._same.get(name, ())):
                walk(target, (*trail, name))
            finished.add(name)

        for name in self._same:
            walk(name, ())

    def dialect(self, use: _Use) -> None:
        self._require_root(use)
        if use.value != DIALECT:
            self._refuse(use.where, f"must be {DIALECT}, the one dialect the validator reads")

    def identifier(self, use: _Use) -> None:
        self._require_root(use)
        self._text(use)

    def note(self, use: _Use) -> None:
        self._text(use)

    def declare(self, use: _Use) -> None:
        self._require_root(use)
        for name, raw in self._object(use).items():
            same: set[str] = set()
            self.definitions[name] = self._schema(raw, f"{use.where}/{_escaped(name)}", same)
            self._same[name] = same

    def reference(self, use: _Use) -> Check:
        found = _REFERENCE.fullmatch(self._text(use))
        if found is None:
            self._refuse(
                use.where, f"must be a local reference such as #/$defs/name, got {use.value!r}"
            )
        use.same.add(found["name"])
        self._wanted.append((found["name"], use.where))
        return refers_to(found["name"], self.definitions)

    def type_of(self, use: _Use) -> Check:
        names = self._texts(use, [use.value] if isinstance(use.value, str) else use.value)
        if not names or any(name not in TYPE_NAMES for name in names):
            self._refuse(use.where, f"must name types from {list(TYPE_NAMES)}")
        return has_type(names, use.where)

    def enum(self, use: _Use) -> Check:
        return is_one_of(tuple(self._list(use)), use.where)

    def const(self, use: _Use) -> Check:
        return is_equal_to(use.value, use.where)

    def properties(self, use: _Use) -> Check:
        return fits_members(
            {
                name: self._schema(raw, f"{use.where}/{_escaped(name)}", set())
                for name, raw in self._object(use).items()
            }
        )

    def required(self, use: _Use) -> Check:
        return has_members(self._texts(use, use.value), use.where)

    def additional_properties(self, use: _Use) -> Check | None:
        sibling = use.schema.get("properties")
        known = frozenset(sibling) if isinstance(sibling, dict) else frozenset()
        if use.value is True:
            return None
        if use.value is False:
            return has_no_other_members(known, use.where)
        return fits_other_members(known, self._schema(use.value, use.where, set()))

    def items(self, use: _Use) -> Check:
        if isinstance(use.value, list):
            self._refuse(
                use.where, "must be one schema; a list of them is the form of older drafts"
            )
        return fits_items(self._schema(use.value, use.where, set()))

    def min_items(self, use: _Use) -> Check:
        return has_at_least_items(self._count(use), use.where)

    def min_properties(self, use: _Use) -> Check:
        return has_at_least_members(self._count(use), use.where)

    def unique_items(self, use: _Use) -> Check | None:
        if not isinstance(use.value, bool):
            self._refuse(use.where, "must be true or false")
        return has_unique_items(use.where) if use.value else None

    def min_length(self, use: _Use) -> Check:
        return is_long_enough(self._count(use), use.where)

    def max_length(self, use: _Use) -> Check:
        return is_short_enough(self._count(use), use.where)

    def pattern(self, use: _Use) -> Check:
        text = self._text(use)
        try:
            compiled = compile_pattern(text)
        except ValueError as error:
            self._refuse(use.where, str(error))
        return matches(text, compiled, use.where)

    def minimum(self, use: _Use) -> Check:
        return is_at_least(self._number(use), use.where)

    def maximum(self, use: _Use) -> Check:
        return is_at_most(self._number(use), use.where)

    def exclusive_minimum(self, use: _Use) -> Check:
        return is_above(self._number(use), use.where)

    def all_of(self, use: _Use) -> Check:
        return fits_all(self._subschemas(use))

    def any_of(self, use: _Use) -> Check:
        return fits_any(self._subschemas(use), use.where)

    def not_(self, use: _Use) -> Check:
        schema = self._schema(use.value, use.where, use.same)
        described = clipped(
            json.dumps(use.value, sort_keys=True, ensure_ascii=False), _SHOWN_SCHEMA
        )
        return fits_none(schema, described, use.where)

    def if_(self, use: _Use) -> Check:
        test = self._schema(use.value, use.where, use.same)
        return fits_conditionally(test, self._branch(use, "then"), self._branch(use, "else"))

    def branch_without_test(self, use: _Use) -> None:
        # Without an `if` they do nothing, but the keywords inside must still be ones we know.
        if "if" not in use.schema:
            self._schema(use.value, use.where, set())

    def _branch(self, use: _Use, keyword: str) -> Schema | None:
        if keyword not in use.schema:
            return None
        return self._schema(use.schema[keyword], f"{use.pointer}/{keyword}", use.same)

    def dependent_required(self, use: _Use) -> Check:
        return needs_together(
            {name: self._texts(use, names) for name, names in self._object(use).items()},
            use.where,
        )


_Handler = Callable[[_Compiler, _Use], Check | None]

# The only keywords a contract may use; one that is added here must come with a test of its meaning.
_HANDLERS: Mapping[str, _Handler] = {
    "$schema": _Compiler.dialect,
    "$id": _Compiler.identifier,
    "$defs": _Compiler.declare,
    "$ref": _Compiler.reference,
    "title": _Compiler.note,
    "description": _Compiler.note,
    "type": _Compiler.type_of,
    "enum": _Compiler.enum,
    "const": _Compiler.const,
    "properties": _Compiler.properties,
    "required": _Compiler.required,
    "additionalProperties": _Compiler.additional_properties,
    "minProperties": _Compiler.min_properties,
    "items": _Compiler.items,
    "minItems": _Compiler.min_items,
    "uniqueItems": _Compiler.unique_items,
    "minLength": _Compiler.min_length,
    "maxLength": _Compiler.max_length,
    "pattern": _Compiler.pattern,
    "minimum": _Compiler.minimum,
    "maximum": _Compiler.maximum,
    "exclusiveMinimum": _Compiler.exclusive_minimum,
    "allOf": _Compiler.all_of,
    "anyOf": _Compiler.any_of,
    "not": _Compiler.not_,
    "if": _Compiler.if_,
    "then": _Compiler.branch_without_test,
    "else": _Compiler.branch_without_test,
    "dependentRequired": _Compiler.dependent_required,
}

SUPPORTED_KEYWORDS = frozenset(_HANDLERS)


class ContractSchema:
    """A contract's JSON Schema, compiled once; `validate` lists every way an instance breaks it."""

    def __init__(self, document: object, source: str) -> None:
        require_text(source, "the source of a schema")
        self.source = source
        compiler = _Compiler(source)
        self._root = compiler.compile(document)
        LOG.debug("compiled %s with %d definitions", source, len(compiler.definitions))

    @classmethod
    def load(cls, path: Path) -> ContractSchema:
        try:
            document = read_json_file(path, "the contract schema")
        except (ValueError, OSError) as error:
            raise SchemaError(str(error)) from error
        return cls(document, str(path))

    def validate(self, instance: object) -> list[Problem]:
        """Every problem of the instance, in the order the schema states its keywords."""
        return self._root.problems(instance, "")


def bundled_contract(name: str) -> ContractSchema:
    """The plugin's own copy of a contract, `data/contracts/<name>.schema.json`."""
    if not _CONTRACT_NAME.fullmatch(name):
        raise ValueError(f"a contract name is lower case words joined by dashes, got {name!r}")
    return _bundled(name)


@cache
def _bundled(name: str) -> ContractSchema:
    return ContractSchema.load(BUNDLED_DIR / f"{name}{SCHEMA_SUFFIX}")


@cache
def pinned_version(name: str) -> str:
    """The contract_version a bundled contract pins with const, which is the one a writer writes."""
    if not _CONTRACT_NAME.fullmatch(name):
        raise ValueError(f"a contract name is lower case words joined by dashes, got {name!r}")
    path = BUNDLED_DIR / f"{name}{SCHEMA_SUFFIX}"
    document = read_json_file(path, f"the {name} contract")
    properties = document.get("properties") if isinstance(document, dict) else None
    member = properties.get("contract_version") if isinstance(properties, dict) else None
    pinned = member.get("const") if isinstance(member, dict) else None
    if not isinstance(pinned, str):
        raise ValueError(f"{path} pins no contract_version")
    return pinned


def _escaped(name: str) -> str:
    """A name as a step of a JSON pointer."""
    return name.replace("~", "~0").replace("/", "~1")


def _spelled(loop: tuple[str, ...]) -> str:
    return " -> ".join(_ROOT if name == _ROOT else f"#/$defs/{name}" for name in loop)


_VERSION = re.compile(r"(?P<major>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


def version_problem(version: object, contract: str) -> str | None:
    pinned = pinned_version(contract)
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    own = _VERSION.fullmatch(pinned)
    if found is None or own is None:
        return "contract_version must be three numbers"
    if found["major"] != own["major"]:
        return f"{version} is another major than this plugin reads ({pinned}): write it again"
    minor = found["minor"]
    if (len(minor), minor) > (len(own["minor"]), own["minor"]):
        return f"{version} is newer than this plugin reads ({pinned}): update the publish plugin"
    return None
