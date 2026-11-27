"""Upload records of a frame cut from a fetched video: its row, its lookup, and its damage."""

from __future__ import annotations

import pytest
from fal_upload_records_docs import (
    FILE_URL,
    OTHER_URL,
    PLATE,
    VIDEO_URL,
    a_prepared,
    a_tail,
    an_upload,
    put_raw,
    rows_in,
    sha,
    upload_row,
)
from falkit.upload_records import FrameOrigin, RecordError, Records, UploadRecords, parse_records

FRAME_URL = "https://v3.fal.media/files/heron/frame.png"


def a_frame(request: str = "s02", seconds: float = 4.5, source: str = "s02 output") -> FrameOrigin:
    return FrameOrigin(request, seconds, sha(source))


def frame_row(seconds: object = 4.5, request: object = '"s02"') -> bytes:
    """An `uploaded` row of a frame, with the origin fields written as given."""
    origin = (
        f'{{"kind":"frame","request":{request},"seconds":{seconds},'
        f'"source_sha256":"{sha("s02 output")}"}}'
    )
    return upload_row(origin=origin, url=f'"{FRAME_URL}"')


class TestAFrameOrigin:
    @pytest.mark.parametrize("seconds", [0, 0.0, 4.5, 99999.999])
    def test_a_frame_names_a_second_from_0_on(self, seconds: float) -> None:
        assert FrameOrigin("s02", seconds, PLATE).seconds == seconds

    @pytest.mark.parametrize("seconds", [-0.04, float("nan"), float("inf"), True, "3", None])
    def test_the_second_of_a_frame_is_a_number_0_or_more(self, seconds: object) -> None:
        with pytest.raises(RecordError, match=r"^seconds must be a number, 0 or more"):
            FrameOrigin("s02", seconds, PLATE)  # type: ignore[arg-type]

    @pytest.mark.parametrize("request_id", ["", "  ", None, 5])
    def test_the_request_is_a_non_empty_text(self, request_id: object) -> None:
        with pytest.raises(RecordError, match=r"^request must be a non-empty text"):
            FrameOrigin(request_id, 4.5, PLATE)  # type: ignore[arg-type]

    @pytest.mark.parametrize("digest", ["", "abc", PLATE.upper(), None])
    def test_the_source_is_a_sha256(self, digest: object) -> None:
        with pytest.raises(RecordError, match=r"^source_sha256 must be 64 lowercase hex digits"):
            FrameOrigin("s02", 4.5, digest)  # type: ignore[arg-type]


class TestTheRowOfAFrame:
    def test_the_row_says_the_request_the_second_and_the_source(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(seconds=4.5000004), FRAME_URL, "frame"))

        (row,) = rows_in(upload_records)

        assert (
            f'"origin":{{"kind":"frame","request":"s02","seconds":4.5,'
            f'"source_sha256":"{sha("s02 output")}"}}'
        ).encode() in row

    def test_an_upload_and_a_prepared_file_survive_a_round_trip(
        self, upload_records: UploadRecords
    ) -> None:
        upload = an_upload(a_frame(), FRAME_URL, "frame")
        prepared = a_prepared(a_frame(), path="/home/media/frame-1.png")
        upload_records.add_upload(upload)
        upload_records.add_prepared(prepared)

        records = upload_records.read()

        assert (records.uploads, records.prepared) == ((upload,), (prepared,))
        assert records.intact

    def test_a_frame_at_second_0_is_read_back(self) -> None:
        records = parse_records(frame_row(seconds=0))

        assert records.uploads[0].origin == a_frame(seconds=0.0)

    @pytest.mark.parametrize(
        ("row", "message"),
        [
            (frame_row(seconds='"x"'), "line 1: seconds must be a number, got 'x'"),
            (frame_row(seconds=-1), "line 1: seconds must be a number, 0 or more"),
            (frame_row(request='""'), "line 1: request must be a non-empty text"),
            (frame_row(request="null"), "line 1: request must be a non-empty text"),
        ],
        ids=["seconds that are no number", "a negative second", "an empty request", "no request"],
    )
    def test_a_frame_row_that_breaks_the_format_is_damaged_and_named(
        self, row: bytes, message: str
    ) -> None:
        records = parse_records(row)

        assert records.uploads == ()
        assert records.damaged[0].startswith(message)

    def test_a_damaged_frame_row_loses_no_row_around_it(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(label="before"))
        put_raw(upload_records, frame_row(seconds='"x"'))
        upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "after"))

        records = upload_records.read()

        assert [record.url for record in records.uploads] == [FILE_URL, FRAME_URL]
        assert not records.intact


class TestFindingAFrame:
    @pytest.mark.parametrize("seconds", [4.5, 4.5000001, 4.4999996])
    def test_a_frame_is_found_by_its_source_and_its_second(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(seconds=4.5), FRAME_URL, "frame"))

        found = upload_records.read().for_frame(sha("s02 output"), seconds)

        assert found is not None
        assert found.url == FRAME_URL

    @pytest.mark.parametrize("seconds", [0, 4.499, 4.501, 45])
    def test_a_frame_at_another_second_is_not_found(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(seconds=4.5), FRAME_URL, "frame"))

        assert upload_records.read().for_frame(sha("s02 output"), seconds) is None

    def test_a_frame_of_a_retaken_output_is_not_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "frame"))

        assert upload_records.read().for_frame(sha("a retake of s02"), 4.5) is None

    def test_a_frame_and_a_tail_of_the_same_second_of_one_file_are_two_uploads(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))
        upload_records.add_upload(an_upload(a_frame(seconds=3.0), FRAME_URL, "frame"))
        records = upload_records.read()

        assert records.for_tail(sha("s02 output"), 3.0).url == VIDEO_URL  # type: ignore[union-attr]
        assert records.for_frame(sha("s02 output"), 3.0).url == FRAME_URL  # type: ignore[union-attr]

    def test_a_frame_is_not_found_as_the_file_it_was_cut_from(self) -> None:
        records = Records(uploads=(an_upload(a_frame(source="plate"), FRAME_URL, "frame"),))

        assert records.for_file(PLATE) is None
        assert records.for_frame(PLATE, 4.5) is not None

    def test_the_same_frame_cut_twice_gives_the_newer_upload(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "first cut"))
        upload_records.add_upload(an_upload(a_frame(), OTHER_URL, "second cut"))

        found = upload_records.read().for_frame(sha("s02 output"), 4.5)

        assert found is not None
        assert found.url == OTHER_URL

    def test_frames_of_one_file_that_came_out_as_the_same_bytes_name_each_second(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_frame(seconds=4.5)))
        upload_records.add_prepared(a_prepared(a_frame(seconds=4.5000002)))
        upload_records.add_prepared(a_prepared(a_frame(seconds=4.52)))

        origins = upload_records.read().origins_of(sha("stripped plate"))

        assert origins == (a_frame(seconds=4.5), a_frame(seconds=4.52))
