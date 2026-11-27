"""The plan check command: what it prints and how the run ends."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_plan_cli_docs import (
    Counting,
    Result,
    document_of,
    plan_command,
    run,
)
from fal_plan_cli_docs import command as command  # the fixtures
from fal_plan_cli_docs import full_plan as full_plan
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import pinned as pinned
from fal_plan_docs import (
    IMAGE_TO_VIDEO,
    MakeFile,
    clip_from,
    loose_schemas,
    plan,
    plate,
    request,
    vertical_plan,
    write_plan,
)
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.inputs_catalog import SchemaSource
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.plan_cli import PlanCommand
from falkit.schemas_index import SchemaDataError

ACCENTED = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"
VERTICAL_NOTE = (
    'shot: the plan default aspect_ratio "9:16" is left out; '
    'bytedance/seedance-2.5/image-to-video allows only "auto"'
)


def damaged_schemas() -> SchemaSource:
    raise SchemaDataError("the schema index is damaged")


@pytest.fixture
def vertical(make_file: MakeFile) -> Path:
    return write_plan(make_file, vertical_plan())


class TestCheck:
    def test_a_plan_without_problems_passes(self, command: PlanCommand, full_plan: Path) -> None:
        assert run(command, "check", str(full_plan)) == Result(
            EXIT_OK, f"{full_plan}: ok, 3 request(s)\n", ""
        )

    def test_every_problem_of_a_plan_is_listed_with_its_place(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown"), clip_from("ghost")))

        result = run(command, "check", str(path))

        lines = result.out.splitlines()
        assert result.status == EXIT_FAILED
        assert lines[0] == f"{path}: {len(lines) - 1} problem(s)"
        assert len(lines) >= 3
        assert any(line.startswith("  plate: ") for line in lines)
        assert any(line.startswith("  shot: ") for line in lines)
        assert result.err == ""

    def test_the_document_of_a_plan_without_problems(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(
            make_file, plan(plate(), clip_from("plate"), plan_id="pier-1", project="film")
        )

        result = run(command, "check", str(path), "--json")

        assert result.status == EXIT_OK
        assert document_of(result) == {
            "plan": str(path),
            "plan_id": "pier-1",
            "requests": 2,
            "ok": True,
            "problems": [],
            "notes": [],
        }

    @pytest.mark.parametrize("subcommand", ["check", "next", "status"])
    def test_a_path_outside_ascii_is_escaped_in_every_document_and_reads_back(
        self, command: PlanCommand, make_file: MakeFile, subcommand: str
    ) -> None:
        path = write_plan(make_file, plan(plate()), name=f"{ACCENTED}.json")

        result = run(command, subcommand, str(path), "--json")

        assert result.out.isascii()
        assert document_of(result)["plan"] == str(path)

    def test_the_document_of_a_plan_with_problems(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        result = run(command, "check", str(path), "--json")

        document = document_of(result)
        assert result.status == EXIT_FAILED
        assert (document["ok"], document["plan_id"], document["requests"]) == (False, "demo", 1)
        assert isinstance(document["problems"], list)
        assert document["problems"]

    def test_a_file_that_holds_no_json_is_a_problem_of_the_plan(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", "{not json")

        result = run(command, "check", str(path))

        assert result.status == EXIT_FAILED
        assert result.out.startswith(f"{path}: 1 problem(s)\n  plan {path} is not valid JSON")
        assert result.err == ""

    def test_the_document_of_a_file_that_holds_no_json(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", "{not json")

        document = document_of(run(command, "check", str(path), "--json"))

        assert (document["ok"], document["plan_id"], document["requests"]) == (False, None, 0)

    def test_a_plan_that_breaks_the_contract_lists_the_faults(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", json.dumps({"contract_version": "0.1.0", "requests": []}))

        result = run(command, "check", str(path))

        assert result.status == EXIT_FAILED
        assert "requests must be a list of at least one request" in result.out

    def test_a_plan_that_is_not_there_is_a_usage_error(
        self, command: PlanCommand, tmp_path: Path, models: Counting[Models]
    ) -> None:
        missing = tmp_path / "nowhere.json"

        assert run(command, "check", str(missing)) == Result(
            EXIT_USAGE, "", f"falkit: plan not found: {missing}\n"
        )
        assert models.calls == 0

    def test_the_ledger_is_not_opened_for_a_check(
        self, command: PlanCommand, full_plan: Path, ledgers: Counting[Ledger]
    ) -> None:
        run(command, "check", str(full_plan))

        assert ledgers.calls == 0


class TestInputsAndDefaults:
    def test_a_default_the_endpoint_does_not_allow_is_a_note_and_the_plan_passes(
        self, pinned: PlanCommand, vertical: Path
    ) -> None:
        assert run(pinned, "check", str(vertical)) == Result(
            EXIT_OK,
            f"{vertical}: ok, 3 request(s), 1 note(s)\n  note: {VERTICAL_NOTE}\n",
            "",
        )

    def test_the_note_is_in_the_document_and_the_plan_is_ok(
        self, pinned: PlanCommand, vertical: Path
    ) -> None:
        result = run(pinned, "check", str(vertical), "--json")

        document = document_of(result)
        assert result.status == EXIT_OK
        assert (document["ok"], document["problems"], document["notes"]) == (
            True,
            [],
            [VERTICAL_NOTE],
        )

    def test_a_misspelt_field_fails_the_check_and_names_the_request_and_the_field(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        body = request(input={"prompt": "a harbour", "aspect_raito": "9:16"})
        path = write_plan(make_file, plan(body))

        result = run(pinned, "check", str(path))

        assert result.status == EXIT_FAILED
        assert result.out == (
            f"{path}: 1 problem(s)\n"
            "  clip: input/aspect_raito is not a field of bytedance/seedance-2.5/text-to-video; "
            "did you mean 'aspect_ratio'?\n"
        )

    def test_problems_and_notes_are_listed_together_and_the_problems_decide_the_exit(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        shot = request(
            id="shot",
            endpoint=IMAGE_TO_VIDEO,
            input={"image_url": "https://v3.fal.media/files/p.png", "aspectratio": "auto"},
        )
        path = write_plan(make_file, plan(shot, defaults={"aspect_ratio": "9:16"}))

        result = run(pinned, "check", str(path))

        assert result.status == EXIT_FAILED
        assert result.out == (
            f"{path}: 1 problem(s), 1 note(s)\n"
            "  shot: input/aspectratio is not a field of bytedance/seedance-2.5/image-to-video; "
            "did you mean 'aspect_ratio'?\n"
            '  note: shot: the plan default aspect_ratio "9:16" is left out; '
            'bytedance/seedance-2.5/image-to-video allows only "auto"\n'
        )

    def test_the_schemas_are_not_opened_for_a_plan_that_is_not_there(
        self, models: Counting[Models], ledgers: Counting[Ledger], tmp_path: Path
    ) -> None:
        schemas = Counting(loose_schemas)

        result = run(plan_command(models, ledgers, schemas=schemas), "check", str(tmp_path / "x"))

        assert (result.status, schemas.calls) == (EXIT_USAGE, 0)

    def test_the_schemas_are_opened_once_for_a_check(
        self, models: Counting[Models], ledgers: Counting[Ledger], full_plan: Path
    ) -> None:
        schemas = Counting(loose_schemas)

        run(plan_command(models, ledgers, schemas=schemas), "check", str(full_plan))

        assert schemas.calls == 1

    def test_schemas_that_cannot_be_opened_stop_the_check_with_the_reason(
        self, models: Counting[Models], ledgers: Counting[Ledger], full_plan: Path
    ) -> None:
        result = run(
            plan_command(models, ledgers, schemas=damaged_schemas), "check", str(full_plan)
        )

        assert result == Result(EXIT_FAILED, "", "falkit: the schema index is damaged\n")
