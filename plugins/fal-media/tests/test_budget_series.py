"""`falkit budget show --series`: the money of a series, tied through the plan of each call."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
from fal_budget_docs import DAY, FOOT, TODAY
from fal_ledger_cli_docs import document_of, run
from fal_ledger_docs import NOON, PutRows, budget_row
from fal_media_plan_docs import PLATE_FORM, sent_shot, shot
from fal_plan_docs import (
    BED_INPUT,
    CLIP,
    FROM_IMAGES,
    MUSIC,
    PIER,
    PLATE,
    Call,
    MakeFile,
    bed,
    loose_schemas,
    marker_in,
    plan,
    write_plan,
)
from fal_plan_docs import plate as plate_request
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.budget_cli import BudgetCommand
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.upload_records import UploadRecords

EVERY_CALL = "the caps and the guard count every call of this home, wherever it was made"
TIDE = {"series_id": "tide", "bible": "../series/bible.json"}
QUAY = {"prompt": "a quay at dusk"}


def made(
    tool_use_id: str, endpoint: str, payload: Mapping[str, object], amount: float, days_ago: int = 0
) -> list[Event]:
    started = NOON - DAY * days_ago - 60
    return Call(tool_use_id, endpoint, payload, started=started, charged_usd=amount).rows()


def episode(make_file: MakeFile, plan_id: str, *requests: object, **changes: object) -> Path:
    document = plan(*requests, plan_id=plan_id, contract_version="0.10.0", **changes)
    return write_plan(make_file, document, f"{plan_id}.json")


@pytest.fixture
def opened() -> list[Ledger]:
    """Each time the command opened the ledger."""
    return []


@pytest.fixture
def command(ledger: Ledger, opened: list[Ledger]) -> BudgetCommand:
    def open_ledger() -> Ledger:
        opened.append(ledger)
        return ledger

    return BudgetCommand(open_ledger, loose_schemas)


@pytest.fixture
def first(make_file: MakeFile) -> Path:
    return episode(make_file, "e01", plate_request(), series=TIDE)


@pytest.fixture
def second(make_file: MakeFile) -> Path:
    return episode(make_file, "e02", plate_request(input=QUAY), series=TIDE)


@pytest.fixture
def stray(make_file: MakeFile) -> Path:
    """An episode of another series, whose calls are tied but not to this series."""
    return episode(make_file, "x01", bed(), series={"series_id": "ebb", "bible": "b.json"})


@pytest.fixture
def plain(make_file: MakeFile) -> Path:
    """A plan of no series that takes the same plate as the first episode."""
    return episode(make_file, "plain", plate_request())


def show(command: BudgetCommand, *plans: Path, series: str = "tide") -> list[str]:
    argv = ["show", "--series", series]
    for each in plans:
        argv += ["--plan", str(each)]
    result = run(command, *argv)
    assert (result.status, result.err) == (EXIT_OK, "")
    return result.out.splitlines()


class TestOneSeries:
    def test_the_money_is_split_by_the_series_of_the_plan_that_takes_each_call(
        self, command: BudgetCommand, put_rows: PutRows, first: Path, second: Path, stray: Path
    ) -> None:
        put_rows(
            budget_row(50.0),
            *made("p1", PLATE, PIER, 3.0),
            *made("q1", PLATE, QUAY, 2.0, days_ago=1),
            *made("b1", MUSIC, BED_INPUT, 4.0),
            *made("h1", CLIP, {"prompt": "a harbour"}, 5.0),
        )

        lines = show(command, first, second, stray)

        assert lines[1:3] == [
            "total: cap $50.00, left $36.00; charged $14.00, held $0.00",
            f"today {TODAY}: no cap; charged $12.00, held $0.00",
        ]
        assert lines[3:7] == [
            "series tide: charged $5.00, held $0.00 in 2 call(s) of 2 plan(s); "
            "today: charged $3.00, held $0.00",
            "outside the series: charged $9.00, held $0.00 in 2 call(s), "
            "1 of them taken by no plan given",
            EVERY_CALL,
            FOOT,
        ]

    def test_a_call_two_plans_take_counts_for_the_series_of_the_first(
        self, command: BudgetCommand, put_rows: PutRows, first: Path, plain: Path
    ) -> None:
        put_rows(budget_row(50.0), *made("p1", PLATE, PIER, 3.0))

        ours = show(command, first, plain)[3:5]
        theirs = show(command, plain, first)[3:5]

        assert ours == [
            "series tide: charged $3.00, held $0.00 in 1 call(s) of 1 plan(s); "
            "today: charged $3.00, held $0.00",
            "outside the series: charged $0.00, held $0.00 in 0 call(s)",
        ]
        assert theirs == [
            "series tide: charged $0.00, held $0.00 in 0 call(s) of 1 plan(s); "
            "today: charged $0.00, held $0.00",
            "outside the series: charged $3.00, held $0.00 in 1 call(s)",
        ]

    def test_a_call_sent_with_the_address_of_an_upload_is_tied_through_the_records(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        make_file: MakeFile,
        upload_records: UploadRecords,
    ) -> None:
        upload_file(upload_records, make_file("plate.png", b"the plate"))
        local = episode(make_file, "e03", shot(PLATE_FORM), series=TIDE)
        command = BudgetCommand(lambda: ledger, loose_schemas, lambda: upload_records)
        sent = {**sent_shot(FILE_URL), "end_user_id": marker_in(local, "shot")}
        put_rows(budget_row(50.0), *made("t1", FROM_IMAGES, sent, 4.0))

        assert show(command, local)[3].startswith(
            "series tide: charged $4.00, held $0.00 in 1 call(s) of 1 plan(s);"
        )

    def test_an_episode_given_twice_is_one_plan(
        self, command: BudgetCommand, put_rows: PutRows, first: Path
    ) -> None:
        put_rows(budget_row(50.0), *made("p1", PLATE, PIER, 3.0))

        assert show(command, first, first)[3].startswith(
            "series tide: charged $3.00, held $0.00 in 1 call(s) of 1 plan(s);"
        )

    def test_a_call_before_the_budget_window_counts_nowhere(
        self, command: BudgetCommand, put_rows: PutRows, first: Path, second: Path
    ) -> None:
        put_rows(
            budget_row(50.0, since=TODAY),
            *made("p1", PLATE, PIER, 3.0),
            *made("q1", PLATE, QUAY, 7.0, days_ago=2),
            *made("h1", CLIP, {"prompt": "a harbour"}, 9.0, days_ago=2),
        )

        lines = show(command, first, second)

        assert lines[3].startswith("series tide: charged $3.00, held $0.00 in 1 call(s)")
        assert lines[4] == "outside the series: charged $0.00, held $0.00 in 0 call(s)"

    def test_with_the_project_both_splits_are_shown_and_the_caps_are_said_once(
        self, command: BudgetCommand, put_rows: PutRows, first: Path, tmp_path: Path
    ) -> None:
        put_rows(budget_row(50.0), *made("p1", PLATE, PIER, 3.0))

        result = run(
            command, "show", "--project", str(tmp_path), "--series", "tide", "--plan", str(first)
        )

        lines = result.out.splitlines()
        assert [line.split(" ", 1)[0] for line in lines[3:7]] == [
            "project",
            "elsewhere:",
            "series",
            "outside",
        ]
        assert lines[7:9] == [EVERY_CALL, FOOT]

    def test_the_document_holds_the_split(
        self, command: BudgetCommand, put_rows: PutRows, first: Path, second: Path
    ) -> None:
        put_rows(
            budget_row(50.0),
            *made("p1", PLATE, PIER, 3.0),
            *made("q1", PLATE, QUAY, 2.0, days_ago=1),
            *made("h1", CLIP, {"prompt": "a harbour"}, 1.5),
        )
        argv = ["show", "--series", "tide", "--plan", str(first), "--plan", str(second)]

        document = document_of(run(command, *argv, "--json"))

        assert document["series"] == {
            "series_id": "tide",
            "plans": ["e01", "e02"],
            "calls": 2,
            "charged_usd": 5.0,
            "held_usd": 0.0,
            "today": {"charged_usd": 3.0, "held_usd": 0.0},
            "elsewhere": {"calls": 1, "untied_calls": 1, "charged_usd": 1.5, "held_usd": 0.0},
        }
        assert list(document) == ["budget", "total", "today", "series", "guard", "ledger"]

    def test_without_the_option_no_series_is_shown(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *made("p1", PLATE, PIER, 3.0))

        assert "series" not in document_of(run(command, "show", "--json"))
        assert not any(line.startswith("series ") for line in run(command, "show").out.split("\n"))


class TestWhatIsRefused:
    def test_a_series_without_its_plans(self, command: BudgetCommand, opened: list[Ledger]) -> None:
        result = run(command, "show", "--series", "tide")

        assert result.status == EXIT_USAGE
        assert "--series tide needs the plans of its episodes" in result.err
        assert opened == []

    def test_plans_without_a_series(
        self, command: BudgetCommand, opened: list[Ledger], first: Path
    ) -> None:
        result = run(command, "show", "--plan", str(first))

        assert result.status == EXIT_USAGE
        assert "give --series too" in result.err
        assert opened == []

    def test_plans_none_of_which_makes_an_episode_of_the_series(
        self, command: BudgetCommand, opened: list[Ledger], first: Path, plain: Path
    ) -> None:
        result = run(command, "show", "--series", "ebb", "--plan", str(first), "--plan", str(plain))

        assert result.status == EXIT_USAGE
        assert (
            "no plan given makes an episode of the series ebb: e01 (tide), plain (no series)"
            in result.err
        )
        assert opened == []

    def test_a_plan_that_cannot_be_read(
        self, command: BudgetCommand, opened: list[Ledger], first: Path, tmp_path: Path
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{ not json")

        result = run(
            command, "show", "--series", "tide", "--plan", str(first), "--plan", str(broken)
        )

        assert result.status == EXIT_USAGE
        assert str(broken) in result.err
        assert opened == []

    def test_a_series_id_no_plan_could_carry(
        self, command: BudgetCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            run(command, "show", "--series", "a b", "--plan", "e01.json")

        assert stopped.value.code == EXIT_USAGE
        assert "the series id 'a b' must start with a letter or digit" in capsys.readouterr().err
