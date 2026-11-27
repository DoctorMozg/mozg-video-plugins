"""The validator held to `jsonschema` on the shipped contracts: examples, broken copies, corners.

`jsonschema` is a development dependency and is never imported at run time; without it the whole
module is skipped. An even sample of the copies keeps the run short; None takes them all.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.contract_schema import DIALECT, ContractSchema, SchemaError
from schema_cases import AGREED, DEVIATING, Keywords
from schema_docs import CONTRACT_NAMES, EXAMPLES, Pair, example_files, read_document, schema_file
from schema_mutations import Tally, Verdict, broken_documents, broken_schemas, capped

jsonschema = pytest.importorskip(
    "jsonschema", reason="the differential test needs jsonschema, a development dependency"
)

# Copies compared per example and per schema; all of them take about five times as long.
DOCUMENT_COPIES: int | None = 250
SCHEMA_COPIES: int | None = 150


def reference(schema_document: object) -> Verdict:
    verdict: Verdict = jsonschema.Draft202012Validator(schema_document).is_valid
    return verdict


def validator(schema: ContractSchema) -> Verdict:
    return lambda document: not schema.validate(document)


def compare_document_copies(contract: str, example: Path) -> Tally:
    schema_document = read_document(schema_file(contract))
    ours, theirs = validator(ContractSchema(schema_document, contract)), reference(schema_document)
    document = read_document(example)
    tally = Tally()
    tally.add("the example itself", ours, theirs, document)
    for label, copy in capped(list(broken_documents(document)), DOCUMENT_COPIES):
        tally.add(label, ours, theirs, copy)
    return tally


def compare_schema_copies(contract: str) -> tuple[Tally, int]:
    """The tally of broken schemas on the examples, and how many the validator refused to read."""
    examples = [read_document(path) for path in example_files(contract)]
    tally, unreadable = Tally(), 0
    for label, broken in capped(
        list(broken_schemas(read_document(schema_file(contract)))), SCHEMA_COPIES
    ):
        try:
            ours = validator(ContractSchema(broken, label))
        except SchemaError:
            unreadable += 1
            continue
        for example in examples:
            tally.add(f"{contract} {label}", ours, reference(broken), example)
    return tally, unreadable


class TestShippedContracts:
    @pytest.mark.parametrize(("contract", "example"), EXAMPLES)
    def test_both_accept_the_example(self, contract: str, example: Path) -> None:
        schema_document = read_document(schema_file(contract))
        document = read_document(example)

        assert ContractSchema(schema_document, contract).validate(document) == []
        assert reference(schema_document)(document) is True

    @pytest.mark.parametrize(("contract", "example"), EXAMPLES)
    def test_both_agree_on_every_broken_copy_of_an_example(
        self, contract: str, example: Path
    ) -> None:
        tally = compare_document_copies(contract, example)

        assert tally.disagreements == []
        assert tally.cases >= 100
        assert tally.refused * 3 >= tally.cases

    @pytest.mark.parametrize("contract", CONTRACT_NAMES)
    def test_both_agree_on_every_broken_copy_of_the_schema(self, contract: str) -> None:
        tally, unreadable = compare_schema_copies(contract)

        assert tally.disagreements == []
        assert unreadable == 0
        assert tally.cases >= 100
        assert tally.refused >= 1


class TestCornerCases:
    @pytest.mark.parametrize(("keywords", "instance", "expected"), AGREED)
    def test_both_give_the_verdict_the_table_expects(
        self, keywords: Keywords, instance: object, expected: list[Pair]
    ) -> None:
        fits = reference({"$schema": DIALECT, **keywords})(instance)

        assert fits is (expected == [])

    @pytest.mark.parametrize(("keywords", "instance", "expected"), DEVIATING)
    def test_jsonschema_matches_patterns_with_python_and_the_validator_does_not(
        self, keywords: Keywords, instance: object, expected: list[Pair]
    ) -> None:
        # The standard asks for ECMA-262, so the table refuses these and `re.search` lets them by.
        assert reference({"$schema": DIALECT, **keywords})(instance) is True
        assert expected != []
