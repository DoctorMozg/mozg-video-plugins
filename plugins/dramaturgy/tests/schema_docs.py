"""Helpers of the contract validator tests: small schemas, the shipped contracts and examples."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from dramakit.contract_schema import DIALECT, ContractSchema, Problem
from dramakit.strict_json import read_json_file
from fixtures_package import CONTRACTS_DIR

CONTRACT_NAMES = (
    "production-package",
    "generation-plan",
    "assembly-manifest",
    "generation-ledger",
    "series-bible",
)

Pair = tuple[str, str]


def small_schema(**keywords: object) -> ContractSchema:
    """A contract schema of the given top-level keywords, with the dialect it must name."""
    return ContractSchema({"$schema": DIALECT, **keywords}, "a small schema")


def pairs(problems: Sequence[Problem]) -> list[Pair]:
    """What a test compares: the place and the keyword of each problem."""
    return [(problem.path, problem.keyword) for problem in problems]


def schema_file(contract: str) -> Path:
    return CONTRACTS_DIR / contract / "schema.json"


def example_files(contract: str) -> list[Path]:
    return sorted((CONTRACTS_DIR / contract / "examples").glob("*.json"))


def read_document(path: Path) -> object:
    return read_json_file(path, f"the document {path.name}")


EXAMPLES = [
    pytest.param(name, path, id=f"{name}/{path.stem}")
    for name in CONTRACT_NAMES
    for path in example_files(name)
]
