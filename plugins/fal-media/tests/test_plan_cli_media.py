"""The plan commands on a plan with local forms: the uploads recorded for them are what is found."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_ledger_docs import NOON, FakeClock
from fal_media_check_docs import A_CLIP, ProbeByName
from fal_plan_cli_docs import Counting, PutRows, document_of, plan_command, run
from fal_plan_docs import (
    FROM_IMAGES,
    Call,
    Json,
    MakeFile,
    clip_from,
    plan,
    plate,
    request,
    rows_of,
    shipped_models,
    shot_payload,
    write_plan,
)
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING
from falkit.ledger import Ledger
from falkit.ledger_file import LedgerStorageError
from falkit.plan_cli import PlanCommand
from falkit.plan_media import PUBLIC_NOTICE
from falkit.upload_records import UploadRecords

SHOT_SENT = Call("s1", FROM_IMAGES, shot_payload(FILE_URL))


def shot_of(path: str = "plate.png") -> Json:
    """A clip that takes the file named by the form as its reference image."""
    return request(
        id="shot", endpoint=FROM_IMAGES, input={"duration": "4", "image_urls": [f"@file:{path}"]}
    )


def states_of(command: PlanCommand, plan_file: Path) -> list[tuple[object, object]]:
    result = run(command, "status", str(plan_file), "--json")
    requests = document_of(result)["requests"]
    assert isinstance(requests, list)
    return [(row["id"], row["state"]) for row in requests]


@pytest.fixture
def ledgers(ledger: Ledger) -> Counting[Ledger]:
    return Counting(lambda: ledger)


@pytest.fixture
def records(upload_records: UploadRecords) -> Counting[UploadRecords]:
    return Counting(lambda: upload_records)


@pytest.fixture
def command(ledgers: Counting[Ledger], records: Counting[UploadRecords]) -> PlanCommand:
    return plan_command(shipped_models, ledgers, uploads=records)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """A plan of one clip that takes plate.png, with the picture lying next to the plan."""
    make_file("film/plate.png", b"the plate")
    return write_plan(make_file, plan(shot_of()), "film/plan.json")


class TestStatusFindsTheCallsOfUploadedFiles:
    def test_a_request_is_found_by_the_upload_recorded_for_its_file(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords, put_rows: PutRows
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_rows(*rows_of(SHOT_SENT))

        assert states_of(command, film) == [("shot", "verified")]

    def test_a_file_that_was_never_uploaded_leaves_the_request_planned(
        self, command: PlanCommand, film: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(SHOT_SENT))

        assert states_of(command, film) == [("shot", "planned")]

    def test_a_file_changed_since_its_upload_is_not_found(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords, put_rows: PutRows
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_rows(*rows_of(SHOT_SENT))
        (film.parent / "plate.png").write_bytes(b"the plate, retouched")

        assert states_of(command, film) == [("shot", "planned")]

    def test_a_plan_moved_with_its_files_still_finds_the_call(
        self,
        command: PlanCommand,
        film: Path,
        make_file: MakeFile,
        upload_records: UploadRecords,
        put_rows: PutRows,
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_rows(*rows_of(SHOT_SENT))
        make_file("moved/plate.png", b"the plate")
        moved = write_plan(make_file, plan(shot_of()), "moved/plan.json")

        assert states_of(command, moved) == [("shot", "verified")]

    def test_a_path_from_the_folder_of_the_plan_is_found_whatever_the_working_folder(
        self,
        command: PlanCommand,
        make_file: MakeFile,
        upload_records: UploadRecords,
        put_rows: PutRows,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        make_file("film/pictures/plate.png", b"the plate")
        upload_file(upload_records, tmp_path / "film/pictures/plate.png", FILE_URL)
        put_rows(*rows_of(SHOT_SENT))
        path = write_plan(make_file, plan(shot_of("pictures/plate.png")), "film/plan.json")
        monkeypatch.chdir(tmp_path / "film/pictures")

        assert states_of(command, path) == [("shot", "verified")]


class TestTheRecordsAreOpenedOnlyWhenAPlanNeedsThem:
    def test_a_plan_without_local_media_never_opens_them(
        self, command: PlanCommand, records: Counting[UploadRecords], make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        result = run(command, "status", str(path))

        assert result.status == EXIT_OK
        assert records.calls == 0

    def test_a_plan_with_local_media_opens_them_once(
        self, command: PlanCommand, film: Path, records: Counting[UploadRecords]
    ) -> None:
        run(command, "status", str(film))

        assert records.calls == 1

    def test_records_that_cannot_be_read_stop_the_run_with_their_message(
        self, ledgers: Counting[Ledger], film: Path
    ) -> None:
        def broken() -> UploadRecords:
            raise LedgerStorageError("cannot read the upload records")

        result = run(plan_command(shipped_models, ledgers, uploads=broken), "status", str(film))

        assert result.status == EXIT_FAILED
        assert "cannot read the upload records" in result.err


def offered_input(command: PlanCommand, plan_file: Path) -> dict[str, object]:
    request = document_of(run(command, "next", str(plan_file), "--json"))["request"]
    assert isinstance(request, dict)
    return request


class TestNextOffersTheUploadedFile:
    def test_the_offered_input_carries_the_address_of_the_upload(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)

        request = offered_input(command, film)

        assert request["id"] == "shot"
        assert request["input"] == shot_payload(FILE_URL)

    def test_a_copy_of_the_uploaded_plate_in_another_folder_is_offered_the_same_address(
        self, command: PlanCommand, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        # The bytes decide, not the path: a plate copied into an episode is not uploaded again.
        original = make_file("library/plate.png", b"the plate")
        upload_file(upload_records, original, FILE_URL)
        episode = write_plan(make_file, plan(shot_of()), "episode/plan.json")
        make_file("episode/plate.png", b"the plate")

        request = offered_input(command, episode)

        assert request["input"] == shot_payload(FILE_URL)

    def test_a_call_made_with_exactly_the_offered_input_is_found_by_the_status(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords, put_rows: PutRows
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        sent = offered_input(command, film)["input"]
        assert isinstance(sent, dict)
        put_rows(*rows_of(Call("t1", FROM_IMAGES, sent)))

        assert states_of(command, film) == [("shot", "verified")]
        assert run(command, "next", str(film)).out == "every request is verified (1 request(s))\n"

    def test_the_upload_it_reuses_is_noted_with_its_age(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords, clock: FakeClock
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        clock.now = NOON + 4.5 * 86400

        result = run(command, "next", str(film))

        assert result.err == (
            "falkit: note: shot sends @file:plate.png as its earlier upload, "
            "uploaded 2026-10-24T12:00:00Z (4 d 12 h ago)\n"
        )

    def test_the_input_is_the_same_on_every_call(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)

        first, again = offered_input(command, film), offered_input(command, film)

        assert first == again


class TestNextWithAFileThatWasNotUploaded:
    def test_nothing_is_offered_and_the_exit_asks_to_come_back(
        self, command: PlanCommand, film: Path
    ) -> None:
        result = run(command, "next", str(film))

        assert result.status == EXIT_PENDING
        assert result.out == (
            "nothing to run now; a request waits for the upload of a file\n"
            "  shot: waits for an upload of @file:plate.png\n"
            f"to put the files of shot up: falkit media prepare {film} --step shot\n"
        )

    def test_the_document_names_the_wait(self, command: PlanCommand, film: Path) -> None:
        document = document_of(run(command, "next", str(film), "--json"))

        assert document["verdict"] == "waiting"
        assert document["request"] is None

    def test_another_ready_request_is_still_offered(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        make_file("film/plate.png", b"the plate")
        both = write_plan(make_file, plan(shot_of(), plate()), "film/plan.json")

        result = run(command, "next", str(both), "--json")

        assert result.status == EXIT_OK
        assert offered_input(command, both)["id"] == "plate"

    def test_status_says_the_same_in_its_table(self, command: PlanCommand, film: Path) -> None:
        result = run(command, "status", str(film))

        assert result.out.splitlines()[1] == "1 waiting for an upload"
        assert "waits for an upload of @file:plate.png" in result.out


class TestDamagedUploadRecords:
    @pytest.fixture
    def damaged(self, film: Path, upload_records: UploadRecords) -> UploadRecords:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        with upload_records.path.open("ab") as handle:
            handle.write(b"this is not a row\n")
        return upload_records

    def test_a_row_beside_the_damage_is_still_found(
        self, damaged: UploadRecords, film: Path, put_rows: PutRows, ledgers: Counting[Ledger]
    ) -> None:
        put_rows(*rows_of(SHOT_SENT))
        command = plan_command(shipped_models, ledgers, uploads=lambda: damaged)

        assert states_of(command, film) == [("shot", "verified")]

    @pytest.mark.parametrize("action", ["status", "next"])
    def test_every_plan_command_warns_and_keeps_its_exit(
        self, damaged: UploadRecords, film: Path, ledgers: Counting[Ledger], action: str
    ) -> None:
        command = plan_command(shipped_models, ledgers, uploads=lambda: damaged)

        result = run(command, action, str(film))

        reused = (
            "falkit: note: shot sends @file:plate.png as its earlier upload, "
            "uploaded 2026-10-24T12:00:00Z (under a minute ago)\n"
        )
        assert result.status == EXIT_OK
        assert result.err == (reused if action == "next" else "") + (
            "falkit: warning: the upload records have a line that could not be read; "
            "a file on it looks not uploaded, and uploading it again "
            "gives its request a new input\n"
        )

    def test_the_status_document_says_so(
        self, damaged: UploadRecords, film: Path, ledgers: Counting[Ledger]
    ) -> None:
        command = plan_command(shipped_models, ledgers, uploads=lambda: damaged)

        document = document_of(run(command, "status", str(film), "--json"))

        assert document["uploads"] == {"intact": False}

    def test_whole_records_bring_no_warning(
        self, command: PlanCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)

        assert run(command, "status", str(film)).err == ""

    def test_a_plan_without_local_media_is_not_warned_about_records_it_never_read(
        self, ledgers: Counting[Ledger], make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        upload_records.path.parent.mkdir(parents=True, exist_ok=True)
        upload_records.path.write_bytes(b"this is not a row\n")
        command = plan_command(shipped_models, ledgers, uploads=lambda: upload_records)
        path = write_plan(make_file, plan(plate()))

        assert run(command, "status", str(path)).err == ""


def check_text_of(path: Path, *problems: str) -> str:
    """What `plan check` prints for a plan of one request with the notice about public uploads."""
    head = (
        f"{path}: {len(problems)} problem(s), 1 note(s)\n"
        if problems
        else (f"{path}: ok, 1 request(s), 1 note(s)\n")
    )
    return head + "".join(f"  {problem}\n" for problem in problems) + f"  note: {PUBLIC_NOTICE}\n"


class TestCheckOfLocalFiles:
    def test_a_missing_file_fails_the_check_with_its_place_and_the_notice(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(shot_of("gone.png")), "film/plan.json")

        result = run(command, "check", str(path))

        gone = path.parent / "gone.png"
        assert result.status == EXIT_FAILED
        assert result.out == check_text_of(
            path, f'shot: input/image_urls[0] holds "@file:gone.png", but {gone} does not exist'
        )

    def test_a_file_that_is_there_passes_and_the_notice_is_still_given(
        self, command: PlanCommand, film: Path
    ) -> None:
        result = run(command, "check", str(film))

        assert (result.status, result.out) == (EXIT_OK, check_text_of(film))

    def test_the_json_document_carries_the_notice(self, command: PlanCommand, film: Path) -> None:
        document = document_of(run(command, "check", str(film), "--json"))

        assert (document["ok"], document["notes"]) == (True, [PUBLIC_NOTICE])

    def test_the_same_plan_moved_to_a_folder_without_the_file_fails(
        self, command: PlanCommand, film: Path, make_file: MakeFile
    ) -> None:
        moved = write_plan(make_file, plan(shot_of()), "moved/plan.json")

        assert run(command, "check", str(film)).status == EXIT_OK
        assert run(command, "check", str(moved)).status == EXIT_FAILED

    def test_a_file_of_the_wrong_kind_fails_the_check(
        self, ledgers: Counting[Ledger], film: Path
    ) -> None:
        clips = plan_command(shipped_models, ledgers, runner=lambda: ProbeByName({}, A_CLIP))

        result = run(clips, "check", str(film))

        plate_png = film.parent / "plate.png"
        assert result.status == EXIT_FAILED
        assert f"{plate_png} is a video, and image_urls takes a picture" in result.out

    def test_a_plan_without_local_media_starts_no_process(
        self, ledgers: Counting[Ledger], make_file: MakeFile
    ) -> None:
        strict = plan_command(shipped_models, ledgers, runner=lambda: ProbeByName({}))
        path = write_plan(make_file, plan(plate(), clip_from("plate")))

        assert run(strict, "check", str(path)).status == EXIT_OK


class TestNextAndStatusWithAFaultyFile:
    @pytest.fixture
    def broken(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, plan(shot_of("gone.png")), "film/plan.json")

    def test_a_plan_whose_only_request_has_a_faulty_file_is_refused(
        self, command: PlanCommand, broken: Path
    ) -> None:
        result = run(command, "next", str(broken))

        assert (result.status, result.out) == (EXIT_FAILED, "")
        assert "does not exist" in result.err

    def test_another_ready_request_is_still_offered(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        both = write_plan(make_file, plan(plate(), shot_of("gone.png")), "film/plan.json")

        result = run(command, "next", str(both), "--json")

        request_ = document_of(result)["request"]
        assert isinstance(request_, dict)
        assert (result.status, request_["id"]) == (EXIT_OK, "plate")

    def test_status_calls_the_request_stuck_and_says_why(
        self, command: PlanCommand, broken: Path
    ) -> None:
        result = run(command, "status", str(broken))

        assert result.status == EXIT_OK
        assert "1 stuck" in result.out
        assert "its input has 1 problem(s), the first: input/image_urls[0] holds" in result.out
