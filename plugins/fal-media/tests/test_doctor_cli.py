"""The `falkit doctor` command: its text, its JSON, its exit status and what it never prints."""

from __future__ import annotations

from pathlib import Path
from typing import Unpack

import pytest
from fal_cmd_docs import Result, document_of, object_at, objects_at, run
from fal_doctor_docs import CHECK_ORDER, Changes, machine, runner_without
from fal_ledger_docs import PutRows, budget_row, event
from fal_seen_docs import FAL_KEY
from falkit.doctor_checks import Probes
from falkit.doctor_cli import DoctorCommand

CHECKS = len(CHECK_ORDER)
NO_FFPROBE: Changes = {"runner": runner_without("ffprobe")}


@pytest.fixture
def ready(fal_home: Path, put_rows: PutRows) -> Path:
    put_rows(budget_row())
    return fal_home


def doctor(home: Path, *argv: str, **changes: Unpack[Changes]) -> Result:
    """Runs the command on a machine in order, with the changes, and returns what it printed."""
    return run(DoctorCommand(lambda: machine(home, **changes)), *argv)


class TestText:
    def test_a_machine_in_order_prints_a_line_for_each_check_and_exits_0(self, ready: Path) -> None:
        result = doctor(ready)

        assert result.status == 0
        assert result.err == ""
        assert result.out.splitlines()[0] == "falkit doctor"
        assert len(result.out.splitlines()) == CHECKS + 4
        assert result.out.splitlines()[-1] == f"{CHECKS} checks: {CHECKS} ok, 0 warn, 0 fail."

    def test_the_lines_come_in_the_order_of_the_checks(self, ready: Path) -> None:
        lines = doctor(ready).out.splitlines()[2 : 2 + CHECKS]

        assert [line.split()[1] for line in lines] == CHECK_ORDER
        assert lines[0].startswith("ok    python     Python 3.12.3")

    def test_a_failure_exits_4_and_still_prints_every_check(self, ready: Path) -> None:
        result = doctor(ready, **NO_FFPROBE)

        assert result.status == 4
        assert len(result.out.splitlines()) == CHECKS + 4
        assert "fail  ffprobe" in result.out
        assert "Fix the failures first" in result.out

    def test_a_warning_alone_exits_0(self, ready: Path) -> None:
        env = {"FAL_MEDIA_HOME": str(ready), "FAL_KEY": FAL_KEY}

        result = doctor(ready, env=env)

        assert result.status == 0
        assert "warn  key" in result.out

    def test_a_missing_budget_exits_4_and_says_how_to_set_one(self, fal_home: Path) -> None:
        result = doctor(fal_home)

        assert result.status == 4
        assert "falkit budget set --total USD" in result.out


class TestJson:
    def test_it_prints_the_status_the_counts_and_a_check_for_each_line(self, ready: Path) -> None:
        result = doctor(ready, "--json")
        document = document_of(result)

        assert result.status == 0
        assert document["status"] == "ok"
        assert object_at(document, "counts") == {"ok": CHECKS, "warn": 0, "fail": 0}
        assert len(objects_at(document, "checks")) == CHECKS

    def test_a_failure_shows_in_the_status_and_the_exit_code(self, ready: Path) -> None:
        result = doctor(ready, "--json", **NO_FFPROBE)
        checks = {c["check"]: c for c in objects_at(document_of(result), "checks")}

        assert result.status == 4
        assert document_of(result)["status"] == "fail"
        assert checks["ffprobe"]["status"] == "fail"
        assert checks["python"]["fix"] is None

    def test_the_document_is_ascii_even_when_a_name_in_it_is_not(
        self, ready: Path, put_rows: PutRows
    ) -> None:
        put_rows(event("denied", 100.0, tool="outil_été", rule="unaudited"))

        result = doctor(ready, "--json")

        assert result.out.isascii()
        assert "outil_\\u00e9t\\u00e9" in result.out


class TestTheKey:
    @pytest.mark.parametrize("argv", [(), ("--json",)])
    def test_it_is_never_printed_whatever_the_environment_holds(
        self, ready: Path, argv: tuple[str, ...]
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(ready), "FAL_KEY": FAL_KEY}

        result = doctor(ready, *argv, env=env)

        assert FAL_KEY not in result.out
        assert FAL_KEY.split(":")[1] not in result.out
        assert result.err == ""

    def test_it_is_not_printed_when_a_tool_name_in_the_ledger_carries_it(
        self, ready: Path, put_rows: PutRows
    ) -> None:
        put_rows(event("denied", 100.0, tool=f"leak_{FAL_KEY}", rule="unaudited"))

        result = doctor(ready)

        assert FAL_KEY not in result.out
        assert "leak_***" in result.out


class TestTheCommandLine:
    def test_an_unknown_option_is_refused_before_anything_is_looked_at(self) -> None:
        def never() -> Probes:
            raise AssertionError("the machine was looked at")

        with pytest.raises(SystemExit) as stop:
            run(DoctorCommand(never), "--bogus")

        assert stop.value.code == 2

    def test_the_command_has_a_name_and_a_summary_that_says_nothing_is_changed(self) -> None:
        command = DoctorCommand()

        assert command.name == "doctor"
        assert "nothing is sent to fal or changed" in command.summary
