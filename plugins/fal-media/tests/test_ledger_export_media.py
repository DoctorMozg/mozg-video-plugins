"""`falkit ledger export` on a plan with local forms: a call is tied to its request by upload."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_ledger_cli_docs import document_of, run_export_of_all
from fal_ledger_docs import PutRows
from fal_ledger_export_docs import entries_by_id
from fal_plan_cli_docs import Counting
from fal_plan_docs import (
    FROM_IMAGES,
    Call,
    MakeFile,
    loose_schemas,
    plan,
    plate,
    request,
    shot_payload,
    write_plan,
)
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.command import EXIT_OK
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.upload_records import UploadRecords

SHOT_SENT = Call("toolu_shot", FROM_IMAGES, shot_payload(FILE_URL))


@pytest.fixture
def records(upload_records: UploadRecords) -> Counting[UploadRecords]:
    return Counting(lambda: upload_records)


@pytest.fixture
def command(ledger: Ledger, records: Counting[UploadRecords]) -> LedgerCommand:
    return LedgerCommand(lambda: ledger, loose_schemas, records)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """A plan of one clip that takes plate.png, with the picture lying next to the plan."""
    make_file("film/plate.png", b"the plate")
    shot = request(
        id="shot", endpoint=FROM_IMAGES, input={"duration": "4", "image_urls": ["@file:plate.png"]}
    )
    return write_plan(make_file, plan(shot), "film/plan.json")


def entry_of_call(command: LedgerCommand, plan_file: Path, call: str) -> dict[str, object]:
    result = run_export_of_all(command, "export", "--plan", str(plan_file))
    assert result.status == EXIT_OK
    return entries_by_id(document_of(result))[call]


class TestTheEntryOfACallMadeWithAnUpload:
    def test_it_carries_the_request_the_plan_and_the_take(
        self, command: LedgerCommand, film: Path, upload_records: UploadRecords, put_rows: PutRows
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_rows(*SHOT_SENT.rows())

        entry = entry_of_call(command, film, "toolu_shot")

        assert (entry["step_id"], entry["plan_id"], entry["attempt"]) == ("shot", "demo", 1)

    def test_it_stays_off_the_plan_when_the_file_has_no_upload_on_record(
        self, command: LedgerCommand, film: Path, put_rows: PutRows
    ) -> None:
        put_rows(*SHOT_SENT.rows())

        entry = entry_of_call(command, film, "toolu_shot")

        assert "step_id" not in entry

    def test_it_stays_off_the_plan_when_the_file_changed_since_its_upload(
        self, command: LedgerCommand, film: Path, upload_records: UploadRecords, put_rows: PutRows
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_rows(*SHOT_SENT.rows())
        (film.parent / "plate.png").write_bytes(b"the plate, retouched")

        entry = entry_of_call(command, film, "toolu_shot")

        assert "step_id" not in entry


class TestTheRecordsAreOpenedOnlyWhenAPlanNeedsThem:
    def test_a_plan_without_local_media_never_opens_them(
        self, command: LedgerCommand, records: Counting[UploadRecords], make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        result = run_export_of_all(command, "export", "--plan", str(path))

        assert result.status == EXIT_OK
        assert records.calls == 0

    def test_a_plan_with_local_media_opens_them_once(
        self, command: LedgerCommand, film: Path, records: Counting[UploadRecords]
    ) -> None:
        run_export_of_all(command, "export", "--plan", str(film))

        assert records.calls == 1
