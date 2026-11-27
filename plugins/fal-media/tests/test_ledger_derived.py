"""A file made here from a fetched one, such as a crop of a take, is recorded against its call and
exported with `derived_from`, so the edit can bind it to the call's request."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fal_ledger_cli_docs import rows_of_kind, run
from fal_ledger_docs import NOON, PutRows, entry_of, event, state_of
from fal_ledger_export_docs import HARBOUR_PLAN, entries_by_id, export_of, file_record, with_files
from fal_plan_docs import Call
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.ledger_derived import DERIVED_TOPIC, DerivedFile
from falkit.ledger_events import Event
from falkit.ledger_state import LedgerState
from falkit.plan_loader import read_plan

TAKE = b"the take as fal made it"
CROP = b"the take cropped to the speaker"
TAKE_SHA = hashlib.sha256(TAKE).hexdigest()
CROP_SHA = hashlib.sha256(CROP).hexdigest()
CALL = Call("toolu_s02", "fal-ai/flux/dev", {"prompt": "a gull"}, started=NOON - 3000)


def fetched_rows(path: str = "/srv/out/s02.mp4") -> list[Event]:
    return with_files(CALL.rows(), [file_record(path=path, sha256=TAKE_SHA)])


def derived_row(sha256: str = CROP_SHA, source: str = TAKE_SHA, how: str = "crop") -> Event:
    made = {"path": "/srv/out/s02_crop.mp4", "bytes": len(CROP), "sha256": sha256}
    return event(
        "note",
        NOON,
        topic=DERIVED_TOPIC,
        tool_use_id="toolu_s02",
        from_sha256=source,
        how=how,
        **made,
    )


CROP_FILE = {
    "path": "/srv/out/s02_crop.mp4",
    "bytes": len(CROP),
    "sha256": CROP_SHA,
    "derived_from": {"sha256": TAKE_SHA, "how": "crop"},
}


class TestTheFold:
    def test_the_crop_joins_the_call_beside_the_files_fal_made(self) -> None:
        entry = entry_of(state_of(*fetched_rows(), derived_row()), "toolu_s02")

        assert entry.derived == (CROP_FILE,)
        assert [file["sha256"] for file in entry.files] == [TAKE_SHA]

    def test_a_source_the_call_never_fetched_is_an_anomaly_and_nothing_is_kept(self) -> None:
        state = state_of(*fetched_rows(), derived_row(source="d" * 64))

        assert entry_of(state, "toolu_s02").derived == ()
        assert any("does not hold" in anomaly for anomaly in state.anomalies)

    def test_the_same_file_recorded_again_replaces_its_row(self) -> None:
        state = state_of(*fetched_rows(), derived_row(how="scale"), derived_row())

        assert entry_of(state, "toolu_s02").derived == (CROP_FILE,)

    def test_a_refetch_of_the_take_keeps_the_crop(self) -> None:
        state = state_of(*fetched_rows(), derived_row(), *fetched_rows()[-1:])

        assert entry_of(state, "toolu_s02").derived == (CROP_FILE,)

    def test_the_checkpoint_keeps_the_crop(self) -> None:
        state = state_of(*fetched_rows(), derived_row())

        again = LedgerState.from_record(state.as_record())

        assert entry_of(again, "toolu_s02").derived == (CROP_FILE,)

    def test_a_file_with_the_bytes_of_its_source_is_no_derived_file(self) -> None:
        with pytest.raises(ValueError, match="nothing was derived"):
            DerivedFile("toolu_s02", "/srv/x.mp4", 1, TAKE_SHA, TAKE_SHA, "crop")


class TestTheExport:
    def test_the_crop_follows_the_take_with_its_source_and_how(self) -> None:
        export = export_of(read_plan(HARBOUR_PLAN), *fetched_rows(), derived_row())

        files = entries_by_id(export.document)["toolu_s02"]["files"]

        assert isinstance(files, list)
        assert [file["sha256"] for file in files] == [TAKE_SHA, CROP_SHA]
        assert files[1] == CROP_FILE
        assert export.files_left_out == 0


@pytest.fixture
def command(ledger: Ledger) -> LedgerCommand:
    return LedgerCommand(lambda: ledger)


@pytest.fixture
def films(tmp_path: Path) -> Path:
    (tmp_path / "s02.mp4").write_bytes(TAKE)
    (tmp_path / "s02_crop.mp4").write_bytes(CROP)
    return tmp_path


class TestTheCommand:
    def test_it_records_the_crop_against_the_call(
        self, command: LedgerCommand, ledger: Ledger, put_rows: PutRows, films: Path
    ) -> None:
        put_rows(*fetched_rows(str(films / "s02.mp4")))
        crop, take = str(films / "s02_crop.mp4"), str(films / "s02.mp4")

        result = run(command, "derive", "toolu_s02", crop, "--from", take, "--how", "crop")

        assert result.status == EXIT_OK, result.err
        assert "s02_crop.mp4 is recorded as a crop of s02.mp4 (toolu_s02)" in result.out
        [row] = rows_of_kind(ledger, "note")
        assert (row.fields["sha256"], row.fields["from_sha256"]) == (CROP_SHA, TAKE_SHA)
        assert entry_of(ledger.snapshot(), "toolu_s02").derived[0]["path"] == crop

    def test_a_source_the_call_did_not_fetch_is_refused_and_nothing_written(
        self, command: LedgerCommand, ledger: Ledger, put_rows: PutRows, films: Path
    ) -> None:
        put_rows(*fetched_rows())
        (films / "other.mp4").write_bytes(b"another take")
        crop, other = str(films / "s02_crop.mp4"), str(films / "other.mp4")

        result = run(command, "derive", "toolu_s02", crop, "--from", other, "--how", "crop")

        assert result.status == EXIT_REFUSED
        assert "other.mp4 is no file that toolu_s02 fetched" in result.err
        assert rows_of_kind(ledger, "note") == []

    def test_a_missing_file_or_an_unknown_call_is_refused(
        self, command: LedgerCommand, ledger: Ledger, put_rows: PutRows, films: Path
    ) -> None:
        put_rows(*fetched_rows())
        take = str(films / "s02.mp4")

        missing = run(
            command, "derive", "toolu_s02", str(films / "no.mp4"), "--from", take, "--how", "crop"
        )
        unknown = run(
            command,
            "derive",
            "toolu_x",
            str(films / "s02_crop.mp4"),
            "--from",
            take,
            "--how",
            "crop",
        )

        assert (missing.status, unknown.status) == (EXIT_REFUSED, EXIT_REFUSED)
        assert "no.mp4 is not a file" in missing.err
        assert "no call with the id 'toolu_x'" in unknown.err
