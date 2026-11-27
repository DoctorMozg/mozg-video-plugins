"""`falkit ledger export` with several plans: the retakes of a film are tied beside the plan."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_contract_docs import schema_errors
from fal_ledger_cli_docs import document_of, file_bytes, run_export_of_all
from fal_ledger_docs import PutRows, state_of
from fal_ledger_export_docs import entries_by_id, file_record, with_files
from fal_plan_cli_docs import PLATE_DONE, SHOT_DONE
from fal_plan_docs import (
    BED_INPUT,
    LINK,
    MUSIC,
    Call,
    MakeFile,
    bed,
    clip_from,
    loose_schemas,
    marker_in,
    plan,
    plan_of,
    plate,
    rows_of,
    shipped_schemas,
    shot_payload,
    write_plan,
)
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.ledger_export import export_document, series_tie
from falkit.plan_status import status_as_sent

BED_DONE = Call("b1", MUSIC, BED_INPUT)


@pytest.fixture
def command(ledger: Ledger) -> LedgerCommand:
    return LedgerCommand(lambda: ledger, loose_schemas)


@pytest.fixture
def film_plan(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(plate(), clip_from("plate")), "film.json")


@pytest.fixture
def retake_plan(make_file: MakeFile) -> Path:
    document = plan(bed(), plan_id="retakes")
    return write_plan(make_file, document, "retakes.json")


@pytest.fixture
def three_calls(put_rows: PutRows) -> None:
    put_rows(
        *with_files(rows_of(PLATE_DONE), [file_record(url=LINK)]),
        *with_files(rows_of(SHOT_DONE), [file_record(path="/srv/out/shot.mp4")]),
        *with_files(rows_of(BED_DONE), [file_record(path="/srv/out/bed.mp3")]),
    )


def exported(command: LedgerCommand, *plans: Path) -> dict[str, object]:
    argv = ["export"]
    for each in plans:
        argv += ["--plan", str(each)]
    result = run_export_of_all(command, *argv)
    assert (result.status, result.err) == (EXIT_OK, "")
    return document_of(result)


@pytest.mark.usefixtures("three_calls")
class TestSeveralPlans:
    def test_each_call_is_tied_to_the_plan_that_takes_it(
        self, command: LedgerCommand, film_plan: Path, retake_plan: Path
    ) -> None:
        entries = entries_by_id(exported(command, film_plan, retake_plan))

        assert {
            call: (entry.get("plan_id"), entry.get("step_id")) for call, entry in entries.items()
        } == {
            "p1": ("demo", "plate"),
            "s1": ("demo", "shot"),
            "b1": ("retakes", "bed"),
        }

    def test_the_first_plan_names_the_document(
        self, command: LedgerCommand, film_plan: Path, retake_plan: Path
    ) -> None:
        document = exported(command, film_plan, retake_plan)

        assert document["plan_id"] == "demo"
        assert str(document["ledger_id"]).startswith("demo-ledger-")

    def test_the_order_of_the_plans_changes_the_name_and_nothing_else(
        self, command: LedgerCommand, film_plan: Path, retake_plan: Path
    ) -> None:
        forward = exported(command, film_plan, retake_plan)
        backward = exported(command, retake_plan, film_plan)

        assert backward["plan_id"] == "retakes"
        assert entries_by_id(forward) == entries_by_id(backward)

    def test_a_call_that_two_plans_take_stays_with_the_first(
        self, command: LedgerCommand, make_file: MakeFile, film_plan: Path
    ) -> None:
        twin = write_plan(make_file, plan(plate(), plan_id="twin"), "twin.json")

        entries = entries_by_id(exported(command, film_plan, twin))

        assert entries["p1"]["plan_id"] == "demo"

    def test_the_same_plan_twice_changes_nothing(
        self, command: LedgerCommand, film_plan: Path
    ) -> None:
        once = exported(command, film_plan)

        assert entries_by_id(exported(command, film_plan, film_plan)) == entries_by_id(once)

    def test_one_plan_alone_leaves_the_other_plans_call_ad_hoc(
        self, command: LedgerCommand, film_plan: Path
    ) -> None:
        entry = entries_by_id(exported(command, film_plan))["b1"]

        assert "plan_id" not in entry
        assert "step_id" not in entry

    def test_the_document_fits_the_contract(
        self, command: LedgerCommand, film_plan: Path, retake_plan: Path
    ) -> None:
        document = exported(command, film_plan, retake_plan)

        assert schema_errors("generation-ledger", document) == []

    def test_the_summary_names_every_plan(
        self, command: LedgerCommand, film_plan: Path, retake_plan: Path, tmp_path: Path
    ) -> None:
        both = ["--plan", str(film_plan), "--plan", str(retake_plan)]
        target = tmp_path / "ledger.json"

        text = run_export_of_all(command, "export", *both, "--out", str(target))
        as_json = run_export_of_all(
            command, "export", *both, "--out", str(tmp_path / "again.json"), "--json"
        )

        assert text.out == (
            f"exported 3 call(s) to {target}: 3 tied to a request of demo, retakes, 0 ad hoc\n"
        )
        assert document_of(as_json)["plan_ids"] == ["demo", "retakes"]

    def test_a_plan_that_cannot_be_read_stops_the_export_before_anything_is_written(
        self, command: LedgerCommand, ledger: Ledger, film_plan: Path, tmp_path: Path
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{ not json")
        target = tmp_path / "ledger.json"
        before = file_bytes(ledger)

        result = run_export_of_all(
            command, "export", "--plan", str(film_plan), "--plan", str(broken), "--out", str(target)
        )

        assert result.status == EXIT_USAGE
        assert not target.exists()
        assert file_bytes(ledger) == before


class TestTheFold:
    def test_no_plan_at_all_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one plan"):
            export_document([], state_of(), 0.0)

    def test_a_single_status_gives_the_document_it_always_did(self) -> None:
        rows = rows_of(PLATE_DONE)
        state = state_of(*rows)
        status = status_as_sent(plan_of(plate()), state, shipped_schemas())

        export = export_document([status], state, 0.0)

        assert export.plan_ids == ("demo",)
        assert (export.matched, export.ad_hoc) == (1, 0)


TIDE = {"series_id": "tide", "bible": "../series/bible.json"}


class TestTheSeriesOfACall:
    @pytest.fixture
    def episode(self, make_file: MakeFile) -> Path:
        document = plan(plate(), clip_from("plate"), plan_id="e01", series=TIDE)
        return write_plan(make_file, document, "e01.json")

    @pytest.fixture(autouse=True)
    def calls(self, put_rows: PutRows, episode: Path) -> None:
        """The three calls, the shot sent under the marker the episode puts on it."""
        sent = {**shot_payload(LINK), "end_user_id": marker_in(episode, "shot")}
        put_rows(
            *with_files(rows_of(PLATE_DONE), [file_record(url=LINK)]),
            *with_files(
                rows_of(replace(SHOT_DONE, payload=sent)), [file_record(path="/srv/out/shot.mp4")]
            ),
            *with_files(rows_of(BED_DONE), [file_record(path="/srv/out/bed.mp3")]),
        )

    def test_a_call_carries_the_series_of_the_plan_that_takes_it(
        self, command: LedgerCommand, episode: Path, retake_plan: Path
    ) -> None:
        entries = entries_by_id(exported(command, episode, retake_plan))

        assert {call: entry.get("series_id") for call, entry in entries.items()} == {
            "p1": "tide",
            "s1": "tide",
            "b1": None,
        }

    def test_a_call_two_plans_take_carries_the_series_of_the_first(
        self, command: LedgerCommand, episode: Path, film_plan: Path
    ) -> None:
        ours = entries_by_id(exported(command, episode, film_plan))["p1"]
        theirs = entries_by_id(exported(command, film_plan, episode))["p1"]

        assert (ours["plan_id"], ours.get("series_id")) == ("e01", "tide")
        assert (theirs["plan_id"], theirs.get("series_id")) == ("demo", None)

    def test_an_ad_hoc_call_carries_no_series(self, command: LedgerCommand, episode: Path) -> None:
        entry = entries_by_id(exported(command, episode))["b1"]

        assert "series_id" not in entry

    def test_the_document_fits_the_contract(
        self, command: LedgerCommand, episode: Path, retake_plan: Path
    ) -> None:
        assert schema_errors("generation-ledger", exported(command, episode, retake_plan)) == []


class TestTheTieOfASeries:
    def test_it_names_each_episode_of_the_series_once_in_the_order_given(self) -> None:
        state = state_of(*rows_of(PLATE_DONE, BED_DONE))
        plans = [
            plan_of(plate(), plan_id="e01", series=TIDE),
            plan_of(bed(), plan_id="x01", series={"series_id": "ebb", "bible": "b.json"}),
            plan_of(plate(), plan_id="e01", series=TIDE),
            plan_of(bed(), plan_id="e02", series=TIDE),
        ]
        statuses = [status_as_sent(each, state, shipped_schemas()) for each in plans]

        tie = series_tie("tide", statuses)

        assert tie.plan_ids == ("e01", "e02")
        assert dict(tie.series_of) == {"p1": "tide", "b1": "ebb"}
