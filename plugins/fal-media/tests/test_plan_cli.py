"""The plan command as a whole: the command line, the parts it opens, its log."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_plan_cli_docs import (
    PLATE_DONE,
    Counting,
    PutRows,
    document_of,
    run,
)
from fal_plan_cli_docs import chain_plan as chain_plan  # the fixtures
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import full_plan as full_plan
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_docs import (
    PIER,
    PLATE,
    Call,
    MakeFile,
    plan,
    plate,
    rows_of,
    write_plan,
)
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.plan_cli import PlanCommand


class TestOnTheCommandLine:
    def test_main_runs_the_command_and_returns_its_status(
        self, command: PlanCommand, full_plan: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main(["plan", "check", str(full_plan)], commands=(command,))

        shown = capsys.readouterr()
        assert (status, shown.out) == (EXIT_OK, f"{full_plan}: ok, 3 request(s)\n")
        assert shown.err.startswith("falkit: ledger ")

    @pytest.mark.parametrize(
        "argv",
        [["plan"], ["plan", "check"], ["plan", "bogus", "plan.json"], ["plan", "status", "a", "b"]],
        ids=["no action", "no plan", "unknown action", "two plans"],
    )
    def test_a_call_that_does_not_fit_is_refused_by_the_parser(
        self, command: PlanCommand, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert "error: " in capsys.readouterr().err

    @pytest.mark.parametrize("action", ["check", "status"])
    def test_the_step_goes_with_next_only(
        self, command: PlanCommand, full_plan: Path, capsys: pytest.CaptureFixture[str], action: str
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(["plan", action, str(full_plan), "--step", "plate"], commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert "unrecognized arguments: --step plate" in capsys.readouterr().err


class TestWithoutInjectedParts:
    def test_the_shipped_prices_and_the_default_ledger_are_used(
        self, full_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        result = run(PlanCommand(), "next", str(full_plan), "--json")

        request = document_of(result)["request"]
        assert isinstance(request, dict)
        assert (result.status, request["id"]) == (EXIT_OK, "shot")


class TestOpeningWhatARunNeeds:
    def test_the_price_data_is_read_once_for_every_action(
        self, command: PlanCommand, full_plan: Path, models: Counting[Models]
    ) -> None:
        run(command, "check", str(full_plan))
        run(command, "next", str(full_plan))
        run(command, "status", str(full_plan))

        assert models.calls == 3

    def test_a_plan_that_is_not_there_is_found_missing_before_anything_is_opened(
        self,
        command: PlanCommand,
        tmp_path: Path,
        models: Counting[Models],
        ledgers: Counting[Ledger],
    ) -> None:
        run(command, "status", str(tmp_path / "nowhere.json"))

        assert (models.calls, ledgers.calls) == (0, 0)

    def test_a_plan_with_problems_leaves_the_ledger_closed_for_next(
        self, command: PlanCommand, make_file: MakeFile, ledgers: Counting[Ledger]
    ) -> None:
        run(command, "next", str(write_plan(make_file, plan(plate(endpoint="vendor/unknown")))))

        assert ledgers.calls == 0


class TestLogging:
    def test_a_plan_that_cannot_be_used_is_logged_as_a_warning(
        self, command: PlanCommand, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        with caplog.at_level(logging.INFO, logger="falkit.plan_cli"):
            run(command, "next", str(path))

        warnings = [
            r.getMessage()
            for r in caplog.records
            if r.levelno == logging.WARNING and r.name == "falkit.plan_cli"
        ]
        assert warnings == [f"plan {path}: 1 problem(s) stop it"]

    def test_a_job_that_is_out_is_logged(
        self,
        command: PlanCommand,
        chain_plan: Path,
        put_rows: PutRows,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "pending")))

        with caplog.at_level(logging.INFO, logger="falkit.plan_cli"):
            run(command, "status", str(chain_plan))

        assert "plan demo: a job is still out" in [r.getMessage() for r in caplog.records]

    def test_the_outcome_of_next_is_logged(
        self, command: PlanCommand, full_plan: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_cli"):
            run(command, "next", str(full_plan))

        assert "plan demo: next is offer" in [r.getMessage() for r in caplog.records]

    def test_a_file_that_holds_no_json_is_logged(
        self, command: PlanCommand, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = make_file("plan.json", "{not json")

        with caplog.at_level(logging.INFO, logger="falkit.plan_cli"):
            run(command, "check", str(path))

        assert f"plan {path} is not strict JSON" in caplog.text
