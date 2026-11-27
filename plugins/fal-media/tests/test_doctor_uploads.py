"""The doctor's look at the upload records: a file that reads, a bad line, a cut-off row."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_doctor_docs import tree_state
from fal_upload_records_docs import OTHER_URL, a_prepared, an_upload, put_raw
from falkit.config import UPLOADS_LOCK_NAME
from falkit.doctor_uploads import uploads_finding
from falkit.ledger_file import FileLock
from falkit.upload_records import UploadRecords

NOT_JSON = "the line is not valid JSON: Expecting value: line 1 column 1 (char 0)"


@pytest.fixture
def with_a_record(upload_records: UploadRecords) -> UploadRecords:
    """The records of the test home, holding one good upload as the first line."""
    upload_records.add_upload(an_upload())
    return upload_records


class TestAFileThatReads:
    def test_no_file_is_no_finding_and_nothing_is_made(
        self, upload_records: UploadRecords, fal_home: Path
    ) -> None:
        found = uploads_finding(upload_records)

        assert (found.check, found.status, found.fix) == ("uploads", "ok", "")
        assert found.detail == f"{upload_records.path} has no records yet"
        assert not fal_home.exists()

    @pytest.mark.parametrize(
        "content",
        [b"", b"\n", b"  \n\n \t\n"],
        ids=["empty", "one newline", "blank lines"],
    )
    def test_a_file_without_a_row_has_no_records_yet(
        self, upload_records: UploadRecords, content: bytes
    ) -> None:
        put_raw(upload_records, content)

        found = uploads_finding(upload_records)

        assert found.status == "ok"
        assert found.detail.endswith("has no records yet")

    def test_the_rows_are_counted_whatever_their_kind(self, with_a_record: UploadRecords) -> None:
        with_a_record.add_prepared(a_prepared())

        found = uploads_finding(with_a_record)

        assert (found.status, found.fix) == ("ok", "")
        assert found.detail == f"{with_a_record.path} has 2 record(s), none damaged"

    def test_a_last_row_that_reads_without_its_newline_is_no_damage(
        self, with_a_record: UploadRecords
    ) -> None:
        with_a_record.path.write_bytes(with_a_record.path.read_bytes().rstrip(b"\n"))

        assert uploads_finding(with_a_record).status == "ok"


class TestADamagedLine:
    def test_the_line_and_the_reason_are_named(self, with_a_record: UploadRecords) -> None:
        put_raw(with_a_record, b"junk\n")
        with_a_record.add_upload(an_upload(label="other", url=OTHER_URL))

        found = uploads_finding(with_a_record)

        assert (found.check, found.status) == ("uploads", "warn")
        assert found.detail == (
            f"{with_a_record.path} has 1 damaged line(s), the first is line 2: {NOT_JSON}"
        )

    def test_the_fix_says_that_the_repair_is_by_hand_and_what_the_damage_costs(
        self, with_a_record: UploadRecords
    ) -> None:
        put_raw(with_a_record, b"junk\n")

        fix = uploads_finding(with_a_record).fix

        assert "does not edit the records" in fix
        assert "repair or remove each bad line by hand" in fix
        assert "looks not uploaded" in fix
        assert "priced at the vendor's limit" in fix

    def test_several_bad_lines_are_counted_and_the_first_is_named(
        self, with_a_record: UploadRecords
    ) -> None:
        put_raw(with_a_record, b"junk\n[]\n{}\n")

        found = uploads_finding(with_a_record)

        assert found.detail == (
            f"{with_a_record.path} has 3 damaged line(s), the first is line 2: {NOT_JSON}"
        )

    def test_the_number_of_a_bad_line_counts_the_blank_ones_before_it(
        self, with_a_record: UploadRecords
    ) -> None:
        put_raw(with_a_record, b"\n\njunk\n")

        assert "the first is line 4: " in uploads_finding(with_a_record).detail

    @pytest.mark.parametrize(
        ("raw", "why"),
        [
            pytest.param(b"[]\n", "the row must be an object, got []", id="no object"),
            pytest.param(b'{"v":2}\n', "v must be 1, got 2", id="another version"),
            pytest.param(b'{"v":1,"t":"x"}\n', "t must be a number, got 'x'", id="no time"),
            pytest.param(
                '{"v":1,"t":1,"kind":"ключ"}\n'.encode(),
                "kind must be 'uploaded' or 'prepared', got 'ключ'",
                id="a kind in other letters",
            ),
            pytest.param(
                b"\xff\xfe\n",
                "the line is not valid JSON: 'utf-8' codec can't decode byte 0xff in position 0: "
                "invalid start byte",
                id="bytes that are no text",
            ),
        ],
    )
    def test_the_reason_is_the_one_the_reader_gives(
        self, with_a_record: UploadRecords, raw: bytes, why: str
    ) -> None:
        put_raw(with_a_record, raw)

        found = uploads_finding(with_a_record)

        assert found.status == "warn"
        assert found.detail.endswith(f"the first is line 2: {why}")

    def test_a_reason_that_runs_on_is_cut(self, with_a_record: UploadRecords) -> None:
        put_raw(with_a_record, b'{"v":1,"t":1,"kind":"' + b"x" * 5000 + b'"}\n')

        found = uploads_finding(with_a_record)

        assert "the first is line 2: kind must be 'uploaded'" in found.detail
        assert len(found.detail) < len(str(with_a_record.path)) + 200


class TestACutOffLastRow:
    def test_it_is_named_by_its_line_and_its_reason(self, with_a_record: UploadRecords) -> None:
        put_raw(with_a_record, b'{"v":1,"kind":"upl')

        found = uploads_finding(with_a_record)

        assert (found.check, found.status) == ("uploads", "warn")
        assert found.detail == (
            f"{with_a_record.path} has a cut-off last row, line 2: the line is not valid JSON: "
            "Unterminated string starting at: line 1 column 15 (char 14)"
        )

    def test_the_fix_says_that_the_next_upload_does_not_mend_it(
        self, with_a_record: UploadRecords
    ) -> None:
        put_raw(with_a_record, b'{"v":1,"kind":"upl')

        fix = uploads_finding(with_a_record).fix

        assert "ends a cut-off row with a newline, it does not mend it" in fix
        assert "by hand" in fix

    def test_it_comes_after_a_bad_line_in_one_finding(self, with_a_record: UploadRecords) -> None:
        put_raw(with_a_record, b"junk\n{cut")

        found = uploads_finding(with_a_record)

        assert found.detail == (
            f"{with_a_record.path} has 1 damaged line(s), the first is line 2: {NOT_JSON} "
            "and a cut-off last row, line 3: the line is not valid JSON: Expecting property "
            "name enclosed in double quotes: line 1 column 2 (char 1)"
        )

    def test_a_blank_tail_is_no_cut_off_row(self, with_a_record: UploadRecords) -> None:
        put_raw(with_a_record, b"   ")

        assert uploads_finding(with_a_record).status == "ok"


class TestAFileThatCannotBeRead:
    @pytest.fixture
    def a_folder_instead(self, upload_records: UploadRecords) -> UploadRecords:
        upload_records.path.mkdir(parents=True)
        return upload_records

    def test_the_error_is_the_finding(self, a_folder_instead: UploadRecords) -> None:
        found = uploads_finding(a_folder_instead)

        assert (found.check, found.status) == ("uploads", "warn")
        assert found.detail == (
            f"cannot read the upload records {a_folder_instead.path}: Is a directory"
        )

    def test_the_fix_says_what_stops_meanwhile(self, a_folder_instead: UploadRecords) -> None:
        fix = uploads_finding(a_folder_instead).fix

        assert fix.startswith("make it a file that you can read")
        assert "a plan that names local media stops" in fix
        assert "priced at the vendor's limit" in fix


class TestWhatTheLookLeavesAlone:
    def test_a_damaged_file_stays_as_it_is_and_no_lock_is_made(
        self, with_a_record: UploadRecords
    ) -> None:
        put_raw(with_a_record, b"junk\n{cut")
        folder = with_a_record.path.parent
        before = tree_state(folder)

        uploads_finding(with_a_record)

        assert tree_state(folder) == before

    def test_a_writer_that_holds_the_lock_is_not_waited_for(
        self, with_a_record: UploadRecords
    ) -> None:
        with FileLock(with_a_record.path.with_name(UPLOADS_LOCK_NAME)).hold():
            found = uploads_finding(with_a_record)

        assert found.status == "ok"


class TestTheInput:
    @pytest.mark.parametrize("uploads", [None, "uploads.jsonl", Path("/home/x/uploads.jsonl")])
    def test_what_is_no_upload_records_is_refused(self, uploads: object) -> None:
        with pytest.raises(ValueError, match=r"^uploads must be UploadRecords, got "):
            uploads_finding(uploads)  # type: ignore[arg-type]
