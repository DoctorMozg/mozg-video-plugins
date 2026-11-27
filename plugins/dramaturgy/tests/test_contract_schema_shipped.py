"""The shipped contracts through the validator: the examples fit, and a broken package is named."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.contract_schema import ContractSchema, bundled_contract
from schema_docs import EXAMPLES, Pair, pairs, read_document, schema_file

Json = dict[str, Any]

Edit = Callable[[Json], object]

PACKAGE_FAULTS = [
    pytest.param(lambda d: d.pop("brief"), [("brief", "required")], id="no brief"),
    pytest.param(
        lambda d: d.update(extra=1), [("extra", "additionalProperties")], id="an unknown member"
    ),
    pytest.param(
        lambda d: d["shots"][0].update(origin="movie"),
        [("shots[0].origin", "enum")],
        id="an origin nobody knows",
    ),
    pytest.param(
        lambda d: d["shots"][0].update(origin="footage"),
        [
            ("shots[0].clip_id", "required"),
            ("shots[0].in_s", "required"),
            ("shots[0].out_s", "required"),
        ],
        id="a footage shot with no clip",
    ),
    pytest.param(
        lambda d: d["shots"][0].update(clip_id="c1"),
        [("shots[0]", "not")],
        id="a generated shot with a clip",
    ),
    pytest.param(
        lambda d: d["brief"].update(runtime_s=0),
        [("brief.runtime_s", "exclusiveMinimum")],
        id="a runtime of nothing",
    ),
    pytest.param(
        lambda d: d["script"].update(sha256=d["script"]["sha256"] + "\n"),
        [("script.sha256", "pattern")],
        id="a hash that ends in a newline",
    ),
    pytest.param(
        lambda d: d["shots"][0].update(planned_s="2.5"),
        [("shots[0].planned_s", "type")],
        id="a planned length written as text",
    ),
    pytest.param(
        lambda d: d["shots"][0].update(planned_s=2.5), [], id="2.5 is a length of a windowed shot"
    ),
    pytest.param(
        lambda d: d["shots"][0].update(planned_s=4.0), [], id="4.0 is a whole number of seconds"
    ),
    pytest.param(
        lambda d: d["shots"][0].update(planned_s=True),
        [("shots[0].planned_s", "type")],
        id="true as a length",
    ),
    pytest.param(
        lambda d: d["tail"].update(findings=[{"rule": "SHT-011"}]),
        [("tail.findings[0].message", "required")],
        id="a finding with no message",
    ),
    pytest.param(
        lambda d: d["audio_cues"].append({"id": "a9"}),
        [("audio_cues[1].kind", "required"), ("audio_cues[1]", "anyOf")],
        id="a cue that names neither a shot nor a range",
    ),
    pytest.param(
        lambda d: (d["brief"].pop("family"), d["brief"].update(mode="both")),
        [("brief.family", "required"), ("brief.mode", "enum")],
        id="two faults in the brief",
    ),
]


class TestExamples:
    @pytest.mark.parametrize(("contract", "example"), EXAMPLES)
    def test_an_example_fits_the_contract_it_is_an_example_of(
        self, contract: str, example: Path
    ) -> None:
        schema = ContractSchema.load(schema_file(contract))

        assert schema.validate(read_document(example)) == []

    @pytest.mark.parametrize(
        ("contract", "example"),
        [each for each in EXAMPLES if each.values[0] != "generation-ledger"],
    )
    def test_the_copy_the_plugin_ships_reads_the_example_alike(
        self, contract: str, example: Path
    ) -> None:
        assert bundled_contract(contract).validate(read_document(example)) == []


class TestBrokenPackages:
    @pytest.mark.parametrize(("edit", "expected"), PACKAGE_FAULTS)
    def test_each_fault_is_named_by_its_place_and_keyword(
        self, harbour: Json, edit: Edit, expected: list[Pair]
    ) -> None:
        edit(harbour)

        assert pairs(bundled_contract("production-package").validate(harbour)) == expected

    def test_a_problem_points_at_the_keyword_in_the_contract(self, harbour: Json) -> None:
        harbour["brief"]["runtime_s"] = 0

        (problem,) = bundled_contract("production-package").validate(harbour)

        assert problem.schema_path == "#/$defs/brief/properties/runtime_s/exclusiveMinimum"
