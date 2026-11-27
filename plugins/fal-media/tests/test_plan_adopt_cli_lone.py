"""`plan adopt --call`: a call made outside any plan stands for one request on the user's word."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_ledger_docs import PutRows
from fal_ledger_docs import rows_of as ledger_rows
from fal_ledger_export_docs import contract_errors, entry_in, export_of
from fal_plan_cli_docs import plan_command, run
from fal_plan_docs import (
    VOICE,
    Call,
    Json,
    MakeFile,
    parsed,
    plan,
    plate,
    rows_of,
    shipped_models,
    voice,
    write_plan,
)
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_events import Event

REASON = "voiced by hand before the plan; the owner keeps these takes"


def script() -> Json:
    """A plate and a line of voice tied to its narration line, as a package exports them."""
    return plan(
        plate(input={"prompt": "a pier at dawn"}),
        voice(links={"narration_id": "line_narrator_1"}),
    )


def by_hand(state: str = "verified") -> Call:
    """The line voiced without the plan: other words, and no marker of any plan."""
    return Call("v1", VOICE, {"text": "Good morning, said again"}, state, legacy=True)


class Rig:
    def __init__(self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> None:
        self.ledger = ledger
        self.command = plan_command(shipped_models, lambda: ledger)
        self.file = write_plan(make_file, script(), "r2/plan.json")
        self._put_rows = put_rows

    def put(self, *calls: Call) -> None:
        self._put_rows(*rows_of(*calls))

    def adopt(self, *argv: str) -> tuple[int, str, str]:
        result = run(self.command, "adopt", str(self.file), "--reason", REASON, *argv)
        return result.status, result.out, result.err

    def adopted(self) -> list[Event]:
        return [row for row in ledger_rows(self.ledger.path) if row.kind == "adopted"]


@pytest.fixture
def rig(make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> Rig:
    made = Rig(make_file, ledger, put_rows)
    made.put(by_hand())
    return made


class TestTheCallStands:
    def test_it_writes_one_adopted_row_with_no_old_plan_file(self, rig: Rig) -> None:
        status, out, _ = rig.adopt("--call", "v1", "--step", "voice")

        assert status == EXIT_OK
        assert out.splitlines()[0] == f"plan demo from the lone call v1: {REASON}"
        assert "voice  adopted  call v1; unjudged: nobody has looked at its file" in out
        [row] = rig.adopted()
        assert (row.fields["tool_use_id"], row.fields["step_id"]) == ("v1", "voice")
        assert "from_file" not in row.fields

    def test_a_dry_run_says_what_it_would_do_and_writes_nothing(self, rig: Rig) -> None:
        status, out, _ = rig.adopt("--call", "v1", "--step", "voice", "--dry-run")

        assert status == EXIT_OK
        assert out.splitlines()[-1].endswith("dry run, nothing written")
        assert rig.adopted() == []

    def test_the_document_names_the_lone_call_and_no_old_plan(self, rig: Rig) -> None:
        _, out, _ = rig.adopt("--call", "v1", "--step", "voice", "--json")

        document = json.loads(out)
        assert (document["lone_call"], document["from_file"]) == ("v1", None)
        assert document["counts"] == {"adopted": 1, "refused": 0, "skipped": 0}

    def test_the_export_ties_the_call_to_the_narration_line_of_the_request(self, rig: Rig) -> None:
        rig.adopt("--call", "v1", "--step", "voice")
        rows = [*rows_of(by_hand()), *rig.adopted()]

        export = export_of(parsed(script()), *rows)

        assert entry_in(export, "v1")["step_id"] == "voice"
        assert entry_in(export, "v1")["links"] == {"narration_id": "line_narrator_1"}
        assert contract_errors(export) == []


class TestItIsRefused:
    def test_a_call_not_yet_fetched_is_refused_and_nothing_is_written(
        self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows
    ) -> None:
        rig = Rig(make_file, ledger, put_rows)
        rig.put(by_hand("completed"))

        status, out, _ = rig.adopt("--call", "v1", "--step", "voice")

        assert status == EXIT_OK
        assert "voice  refused  the call v1 is completed, not verified" in out
        assert rig.adopted() == []

    def test_a_call_the_ledger_does_not_hold_is_refused(self, rig: Rig) -> None:
        status, _, err = rig.adopt("--call", "v9", "--step", "voice")

        assert status == EXIT_REFUSED
        assert "the ledger has no call 'v9'" in err

    @pytest.mark.parametrize("steps", [(), ("voice", "plate")])
    def test_anything_but_one_step_is_a_usage_error(self, rig: Rig, steps: tuple[str, ...]) -> None:
        named = [arg for step in steps for arg in ("--step", step)]

        status, _, err = rig.adopt("--call", "v1", *named)

        assert status == EXIT_USAGE
        assert "exactly one request" in err

    def test_a_call_with_from_is_a_usage_error(self, rig: Rig, tmp_path: Path) -> None:
        status, _, err = rig.adopt("--call", "v1", "--step", "voice", "--from", str(tmp_path))

        assert status == EXIT_USAGE
        assert "exactly one of --from OLD, --legacy and --call" in err
