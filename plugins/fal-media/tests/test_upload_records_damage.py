"""A damaged file of upload records: bad lines are skipped and named, the rest is kept."""

from __future__ import annotations

import logging

import pytest
from fal_upload_records_docs import FILE_URL, OTHER_URL, PLATE, an_upload, upload_row
from falkit.upload_records import UploadRecords, parse_records

# An origin of kind slice with the two numbers left to the case.
SLICE_WITH = (
    '{{"kind":"slice","path":"/a.wav","source_sha256":"' + PLATE + '","start":{start},"end":{end}}}'
)
PART_WITH = (
    '{{"kind":"part","request":"voice","source_sha256":"'
    + PLATE
    + '","start":{start},"end":{end}}}'
)


class TestADamagedFile:
    @pytest.mark.parametrize(
        ("line", "why"),
        [
            (b"not json\n", "line 1: the line is not valid JSON"),
            (b"[1,2]\n", "line 1: the row must be an object, got [1, 2]"),
            (b'{"v":2,"kind":"uploaded"}\n', "line 1: v must be 1, got 2"),
            (b'{"v":1,"kind":"uploaded","t":"now"}\n', "line 1: t must be a number, got 'now'"),
            (
                b'{"v":1,"t":1.0,"kind":"deleted"}\n',
                "line 1: kind must be 'uploaded' or 'prepared'",
            ),
            (
                upload_row(sha256='"xyz"'),
                "line 1: sha256 must be 64 lowercase hex digits, got 'xyz'",
            ),
            (upload_row(bytes=0), "line 1: bytes must be a whole number of bytes, 1 or more"),
            (
                upload_row(url='"https://example.com/a.png"'),
                "line 1: https://example.com/a.png is refused",
            ),
            (
                upload_row(url=f'"{FILE_URL}?sig=1"'),
                f"line 1: {FILE_URL} is refused: a file address has a path and no query",
            ),
            (upload_row(duration_s='"long"'), "line 1: duration_s must be a number or null"),
            (upload_row(origin='{"kind":"url"}'), "line 1: source_sha256 must be 64 lowercase"),
            (
                upload_row(origin=f'{{"kind":"url","source_sha256":"{PLATE}"}}'),
                "line 1: origin kind must be 'file', 'tail', 'slice', 'part' or 'frame', got 'url'",
            ),
            (upload_row(origin="5"), "line 1: origin must be an object, got 5"),
            (
                upload_row(origin=f'{{"kind":"tail","source_sha256":"{PLATE}","seconds":"x"}}'),
                "line 1: seconds must be a number, got 'x'",
            ),
            (
                upload_row(origin=f'{{"kind":"file","source_sha256":"{PLATE}","path":""}}'),
                "line 1: path must be a non-empty text",
            ),
            (
                upload_row(origin=SLICE_WITH.format(start="1", end='"x"')),
                "line 1: end must be a number, got 'x'",
            ),
            (
                upload_row(origin=SLICE_WITH.format(start="4", end="3")),
                "line 1: end must be after start, got 4 to 3",
            ),
            (
                upload_row(origin=SLICE_WITH.format(start="-1", end="3")),
                "line 1: start must be a number, 0 or more",
            ),
            (
                upload_row(origin=PART_WITH.format(start="1", end='"x"')),
                "line 1: end must be a number, got 'x'",
            ),
            (
                upload_row(origin=PART_WITH.format(start="4", end="3")),
                "line 1: end must be after start, got 4 to 3",
            ),
            (
                upload_row(origin=PART_WITH.format(start="-1", end="3")),
                "line 1: start must be a number, 0 or more",
            ),
            (
                upload_row(origin=f'{{"kind":"part","source_sha256":"{PLATE}","start":1,"end":3}}'),
                "line 1: request must be a non-empty text",
            ),
            (b'{"v":1,"kind":"uploaded","t":1.0,"t":2.0}\n', "line 1: the line is not valid JSON"),
        ],
        ids=[
            "not json",
            "not an object",
            "other version",
            "time is not a number",
            "unknown kind",
            "bad hash",
            "no bytes",
            "address of another host",
            "signed address",
            "length is a word",
            "origin without a kind of its own hash",
            "unknown origin kind",
            "origin is no object",
            "seconds are no number",
            "path is empty",
            "slice end is no number",
            "slice ends before it starts",
            "slice starts before the file",
            "part end is no number",
            "part ends before it starts",
            "part starts before the file",
            "part names no request",
            "repeated key",
        ],
    )
    def test_a_line_that_breaks_the_format_is_skipped_and_said(self, line: bytes, why: str) -> None:
        records = parse_records(line)

        assert records.uploads == ()
        assert len(records.damaged) == 1
        assert records.damaged[0].startswith(why)
        assert not records.intact

    def test_the_rows_around_a_bad_line_are_all_kept(self) -> None:
        good, other = upload_row(), upload_row(url=f'"{OTHER_URL}"')

        records = parse_records(good + b"junk\n" + other + b"\n\n")

        assert [record.url for record in records.uploads] == [FILE_URL, OTHER_URL]
        assert records.damaged == (
            "line 2: the line is not valid JSON: Expecting value: line 1 column 1 (char 0)",
        )

    def test_the_number_of_a_bad_line_counts_the_blank_ones_before_it(self) -> None:
        records = parse_records(b"\n\n" + upload_row() + b"junk\n")

        assert records.damaged[0].startswith("line 4: ")

    def test_a_last_row_without_its_newline_is_taken_when_it_reads(self) -> None:
        records = parse_records(upload_row().rstrip(b"\n"))

        assert len(records.uploads) == 1
        assert records.intact

    def test_a_last_row_without_its_newline_that_does_not_read_is_a_cut_off_row(self) -> None:
        records = parse_records(upload_row() + b'{"v":1,"kind":"upl')

        assert len(records.uploads) == 1
        assert records.damaged == ()
        assert records.torn_tail == (
            "line 2: the line is not valid JSON: "
            "Unterminated string starting at: line 1 column 15 (char 14)"
        )
        assert not records.intact

    def test_the_number_of_a_cut_off_row_counts_the_blank_lines_before_it(self) -> None:
        records = parse_records(b"\n\n" + upload_row() + b"\n{cut")

        assert records.torn_tail is not None
        assert records.torn_tail.startswith("line 5: ")

    def test_a_blank_tail_is_no_cut_off_row(self) -> None:
        assert parse_records(upload_row() + b"   ").torn_tail is None

    def test_a_non_ascii_byte_is_damage_and_not_a_crash(self) -> None:
        records = parse_records(b"\xff\xfe\n" + upload_row())

        assert len(records.uploads) == 1
        assert len(records.damaged) == 1

    @pytest.mark.parametrize("data", [None, "text", bytearray(b"x"), 5])
    def test_what_is_no_bytes_is_refused(self, data: object) -> None:
        with pytest.raises(ValueError, match=r"^data must be bytes, got "):
            parse_records(data)  # type: ignore[arg-type]

    def test_damage_is_logged_with_its_count_when_the_file_is_read(
        self, upload_records: UploadRecords, caplog: pytest.LogCaptureFixture
    ) -> None:
        upload_records.add_upload(an_upload())
        with upload_records.path.open("ab") as handle:
            handle.write(b"junk\n{cut")
        caplog.set_level(logging.WARNING, logger="falkit.upload_records")

        upload_records.read()

        assert [record.getMessage() for record in caplog.records] == [
            f"{upload_records.path} has 1 damaged line(s) and a cut-off row"
        ]

    def test_an_intact_file_is_read_without_a_word(
        self, upload_records: UploadRecords, caplog: pytest.LogCaptureFixture
    ) -> None:
        upload_records.add_upload(an_upload())
        caplog.set_level(logging.DEBUG, logger="falkit.upload_records")

        upload_records.read()

        assert caplog.records == []
