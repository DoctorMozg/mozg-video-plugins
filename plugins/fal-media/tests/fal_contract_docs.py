"""Reads the repository's contract examples and schemas, and fits documents to a schema."""

from __future__ import annotations

from pathlib import Path

from falkit.config import PLUGIN_ROOT
from falkit.strict_json import read_json_file
from jsonschema import Draft202012Validator

CONTRACTS_DIR = PLUGIN_ROOT.parents[1] / "contracts"

Json = dict[str, object]


def as_object(value: object, what: str) -> Json:
    if not isinstance(value, dict):
        raise TypeError(f"{what} must be a JSON object, got {type(value).__name__}")
    return value


def as_list(value: object, what: str) -> list[object]:
    if not isinstance(value, list):
        raise TypeError(f"{what} must be a JSON list, got {type(value).__name__}")
    return value


def example_files(contract: str, contracts_dir: Path = CONTRACTS_DIR) -> list[Path]:
    """The example documents of a contract in name order; a missing folder is an error."""
    folder = contracts_dir / contract / "examples"
    if not folder.is_dir():
        raise FileNotFoundError(f"no examples folder for the contract {contract}: {folder}")
    return sorted(folder.glob("*.json"))


def load_example(path: Path) -> Json:
    """Reads an example as falkit reads a plan: a repeated key or a NaN is refused."""
    return as_object(read_json_file(path, "example"), f"the example {path.name}")


def contract_schema(contract: str, contracts_dir: Path = CONTRACTS_DIR) -> Json:
    """The schema of a contract as the repository holds it: the source of every plugin's copy."""
    path = contracts_dir / contract / "schema.json"
    return as_object(read_json_file(path, "contract schema"), f"the schema of {contract}")


def qc_values(field: str) -> set[object]:
    """The values the ledger contract's QC record allows in one of its enumerated fields."""
    defs = as_object(contract_schema("generation-ledger")["$defs"], "$defs")
    properties = as_object(as_object(defs["qc_record"], "qc_record")["properties"], "properties")
    return set(as_list(as_object(properties[field], field)["enum"], f"{field}.enum"))


def pinned_version(contract: str, contracts_dir: Path = CONTRACTS_DIR) -> str:
    """The contract_version a schema pins with const, which is the one its writers write."""
    properties = as_object(contract_schema(contract, contracts_dir)["properties"], "properties")
    version = as_object(properties["contract_version"], "contract_version")["const"]
    if not isinstance(version, str):
        raise TypeError(f"the schema of {contract} must pin contract_version to a text")
    return version


def schema_errors(
    contract: str, document: object, contracts_dir: Path = CONTRACTS_DIR
) -> list[str]:
    """One `path: message` line per complaint of the contract's schema; empty means it fits."""
    validator = Draft202012Validator(contract_schema(contract, contracts_dir))
    return sorted(
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in validator.iter_errors(document)
    )


def _join(prefix: str, name: str) -> str:
    return f"{prefix}.{name}" if prefix else name


class _SchemaWalker:
    """Collects the property paths a schema names, following its local `$ref` links."""

    def __init__(self, schema: Json) -> None:
        self._definitions = as_object(schema.get("$defs", {}), "$defs")
        self.paths: set[str] = set()

    def walk(self, node: object, prefix: str) -> None:
        schema = as_object(node, f"the schema at {prefix or '<root>'}")
        reference = schema.get("$ref")
        if isinstance(reference, str):
            self.walk(self._definitions[reference.removeprefix("#/$defs/")], prefix)
            return
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for name, child in properties.items():
                self.paths.add(_join(prefix, name))
                self.walk(child, _join(prefix, name))
        if "items" in schema:
            self.walk(schema["items"], f"{prefix}[]")


def schema_property_paths(schema: Json) -> set[str]:
    """Dotted paths of every named property; a list adds `[]`, as in `requests[].expect.fps`."""
    walker = _SchemaWalker(schema)
    walker.walk(schema, "")
    return walker.paths


def document_property_paths(document: object, prefix: str = "") -> set[str]:
    """The same dotted paths, for the keys a document really has."""
    found: set[str] = set()
    if isinstance(document, dict):
        for name, child in document.items():
            found.add(_join(prefix, name))
            found |= document_property_paths(child, _join(prefix, name))
    elif isinstance(document, list):
        for child in document:
            found |= document_property_paths(child, f"{prefix}[]")
    return found
