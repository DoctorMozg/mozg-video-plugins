"""The `keep_out` and `prompt_source` fields of a request: read, refused, in the schema."""

from __future__ import annotations

import json
from typing import Any

import jsonschema
import pytest
from fal_plan_docs import Json, plan, plate
from falkit.config import PLUGIN_ROOT
from falkit.plan_loader import parse_plan

SOURCE: Json = {"by": "agent", "agent": "stills-writer", "draft_sha256": "a" * 64, "attempt": 2}
SHEET = json.loads((PLUGIN_ROOT / "data" / "contracts" / "generation-plan.schema.json").read_text())


def read(**changes: object) -> tuple[Any, tuple[str, ...]]:
    parsed = parse_plan(
        plan(plate(**changes), contract_version=SHEET["properties"]["contract_version"]["const"])
    )
    return parsed.plan, parsed.problems


class TestPromptSource:
    def test_an_agent_source_is_read_with_its_try(self) -> None:
        found, problems = read(prompt_source=SOURCE)

        assert problems == ()
        source = found.steps[0].prompt_source
        assert (source.by, source.agent, source.attempt) == ("agent", "stills-writer", 2)

    def test_a_source_of_the_code_has_no_agent_and_no_try(self) -> None:
        found, problems = read(prompt_source={"by": "code", "draft_sha256": "b" * 64})

        assert problems == ()
        assert found.steps[0].prompt_source.agent is None

    @pytest.mark.parametrize(
        "bad",
        [
            {"by": "agent", "draft_sha256": "a" * 64, "attempt": 1},
            {"by": "agent", "agent": "x", "draft_sha256": "a" * 64},
            {"by": "agent", "agent": "x", "draft_sha256": "short", "attempt": 1},
            {"by": "code", "agent": "x", "draft_sha256": "a" * 64},
            {"by": "robot", "draft_sha256": "a" * 64},
            "agent",
        ],
    )
    def test_a_source_that_breaks_its_shape_is_a_problem(self, bad: object) -> None:
        _, problems = read(prompt_source=bad)

        assert problems
        assert "prompt_source" in problems[0]


class TestTheContractFile:
    @pytest.mark.parametrize(
        "fields",
        [
            {"keep_out": [{"what": "lamp", "instead": "The shelf is bare."}]},
            {"prompt_source": SOURCE},
            {"prompt_source": {"by": "code", "draft_sha256": "b" * 64}},
        ],
    )
    def test_the_fields_validate(self, fields: Json) -> None:
        document = plan(
            plate(**fields), contract_version=SHEET["properties"]["contract_version"]["const"]
        )

        jsonschema.validate(document, SHEET)

    def test_a_source_with_a_short_hash_does_not_validate(self) -> None:
        document = plan(
            plate(prompt_source=SOURCE | {"draft_sha256": "abc"}),
            contract_version=SHEET["properties"]["contract_version"]["const"],
        )

        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(document, SHEET)
