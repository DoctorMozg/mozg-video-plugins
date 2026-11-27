"""The lengths of uploaded videos as the price rules get them from the upload records."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE
from fal_plan_cli_docs import Counting
from fal_upload_records_docs import FILE_URL, VIDEO_URL, a_file, a_prepared, a_tail, an_upload
from falkit.ledger_file import LedgerStorageError
from falkit.upload_lengths import UploadedLengths
from falkit.upload_records import UploadRecords

OTHER_VIDEO = "https://v3.fal.media/files/lion/other.mp4"


@pytest.fixture
def opened(upload_records: UploadRecords) -> Counting[UploadRecords]:
    return Counting(lambda: upload_records)


@pytest.fixture
def lengths(opened: Counting[UploadRecords]) -> UploadedLengths:
    return UploadedLengths(opened)


def append_raw(records: UploadRecords, data: bytes) -> None:
    records.path.parent.mkdir(parents=True, exist_ok=True)
    with records.path.open("ab") as handle:
        handle.write(data)


class TestFindingALength:
    def test_the_seconds_measured_at_upload_are_found_by_the_address(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.04))

        assert lengths.seconds_of(VIDEO_URL) == 3.04

    def test_an_address_that_was_never_recorded_has_no_length(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.04))

        assert lengths.seconds_of(OTHER_VIDEO) is None

    def test_an_upload_whose_length_was_not_measured_has_none(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_file(), FILE_URL, duration_s=None))

        assert lengths.seconds_of(FILE_URL) is None

    def test_the_newest_row_of_an_address_is_the_answer(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        upload_records.add_upload(an_upload(a_tail(seconds=4.0), VIDEO_URL, duration_s=4.0))

        assert lengths.seconds_of(VIDEO_URL) == 4.0

    def test_two_addresses_keep_their_own_seconds(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        upload_records.add_upload(an_upload(a_tail("s03"), OTHER_VIDEO, "other", duration_s=5.5))

        assert [lengths.seconds_of(VIDEO_URL), lengths.seconds_of(OTHER_VIDEO)] == [3.0, 5.5]

    def test_a_file_with_only_prepared_rows_has_no_length(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_tail()))

        assert lengths.seconds_of(VIDEO_URL) is None


class TestWhatIsNotAnAddress:
    @pytest.mark.parametrize(
        "text",
        ["@tail:clip:3", "@file:plate.png", "@ref:clip", "", "http://v3.fal.media/files/a/b.mp4"],
        ids=["a tail", "a file", "a reference", "nothing", "plain http"],
    )
    def test_it_has_no_length_and_the_records_are_not_opened_for_it(
        self, lengths: UploadedLengths, opened: Counting[UploadRecords], text: str
    ) -> None:
        assert lengths.seconds_of(text) is None
        assert opened.calls == 0


class TestOpeningTheRecords:
    def test_nothing_is_opened_before_the_first_address(
        self, lengths: UploadedLengths, opened: Counting[UploadRecords]
    ) -> None:
        assert opened.calls == 0

    def test_the_file_is_read_once_however_many_addresses_are_asked(
        self,
        lengths: UploadedLengths,
        opened: Counting[UploadRecords],
        upload_records: UploadRecords,
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))

        found = [lengths.seconds_of(VIDEO_URL), lengths.seconds_of(OTHER_VIDEO)]
        found += [lengths.seconds_of(VIDEO_URL)]

        assert (found, opened.calls) == ([3.0, None, 3.0], 1)

    def test_asking_never_creates_or_changes_a_file(
        self, lengths: UploadedLengths, upload_records: UploadRecords, fal_home: Path
    ) -> None:
        lengths.seconds_of(VIDEO_URL)

        assert not fal_home.exists()

    def test_a_file_that_is_there_is_left_as_it_is(
        self, lengths: UploadedLengths, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        before = upload_records.path.read_bytes()

        lengths.seconds_of(VIDEO_URL)

        assert upload_records.path.read_bytes() == before


class TestFailingClosed:
    @pytest.mark.parametrize("damage", [GARBAGE, CUT_OFF], ids=["a damaged line", "a cut-off row"])
    def test_a_file_that_is_not_whole_gives_no_length_even_to_a_good_row(
        self,
        lengths: UploadedLengths,
        upload_records: UploadRecords,
        caplog: pytest.LogCaptureFixture,
        damage: bytes,
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        append_raw(upload_records, damage)
        caplog.set_level(logging.WARNING)

        assert lengths.seconds_of(VIDEO_URL) is None
        assert "the upload records are damaged, so every video counts at the limit" in caplog.text

    def test_a_file_that_cannot_be_read_gives_no_length_and_no_error(
        self, upload_records: UploadRecords, caplog: pytest.LogCaptureFixture
    ) -> None:
        def broken() -> UploadRecords:
            raise LedgerStorageError("cannot read the upload records")

        caplog.set_level(logging.WARNING)

        assert UploadedLengths(broken).seconds_of(VIDEO_URL) is None
        assert "cannot read the upload records" in caplog.text

    def test_a_records_path_that_is_a_folder_cannot_be_read_and_gives_no_length(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.path.mkdir(parents=True)

        assert UploadedLengths(lambda: upload_records).seconds_of(VIDEO_URL) is None

    def test_a_failure_is_not_tried_again_within_a_run(self) -> None:
        tries = 0

        def broken() -> UploadRecords:
            nonlocal tries
            tries += 1
            raise LedgerStorageError("gone")

        lengths = UploadedLengths(broken)

        assert [lengths.seconds_of(VIDEO_URL), lengths.seconds_of(OTHER_VIDEO)] == [None, None]
        assert tries == 1

    def test_a_mistake_of_the_caller_is_not_hidden(self) -> None:
        def wrong() -> UploadRecords:
            raise ValueError("home must be a Path")

        with pytest.raises(ValueError, match=r"home must be a Path"):
            UploadedLengths(wrong).seconds_of(VIDEO_URL)
