"""Example documents of the contracts: each one fits the schema of its contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"
EXAMPLES = sorted(CONTRACTS_DIR.glob("*/examples/*.json"))


def _label(path: Path) -> str:
    return f"{path.parent.parent.name}/{path.name}"


class TestExamples:
    def test_the_search_finds_examples(self) -> None:
        # A moved folder would make every parametrized test below vanish without a failure.
        assert EXAMPLES

    @pytest.mark.parametrize("path", EXAMPLES, ids=_label)
    def test_an_example_fits_the_schema_of_its_contract(self, path: Path) -> None:
        schema = json.loads((path.parent.parent / "schema.json").read_text(encoding="utf-8"))
        document = json.loads(path.read_text(encoding="utf-8"))

        errors = [error.message for error in Draft202012Validator(schema).iter_errors(document)]

        assert errors == []

    @pytest.mark.parametrize("path", EXAMPLES, ids=_label)
    def test_an_example_names_no_path_of_a_machine(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8")

        assert "/home/" not in text
        assert "/Users/" not in text
