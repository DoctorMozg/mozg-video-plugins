"""The file of upload records: what a row looks like, how it is written, and what is read back."""

from __future__ import annotations

import logging
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, BrokenLock, FakeClock
from fal_upload_records_docs import (
    FILE_URL,
    OTHER_URL,
    PART_ORIGIN,
    PART_URL,
    PLATE,
    SLICE_ORIGIN,
    SOUND_URL,
    TAIL_ORIGIN,
    VIDEO_URL,
    a_file,
    a_part,
    a_prepared,
    a_slice,
    a_tail,
    an_upload,
    many_uploads,
    put_raw,
    rows_in,
    sha,
    unchecked_prepared,
    unchecked_upload,
    upload_row,
)
from falkit.fetch_policy import UrlRefusedError
from falkit.ledger_file import LedgerStorageError, LockTimeoutError
from falkit.upload_records import (
    FileOrigin,
    PartOrigin,
    PreparedRecord,
    RecordError,
    Records,
    SliceOrigin,
    TailOrigin,
    UploadRecords,
    require_file_url,
)


class TestTheAddressOfAnUpload:
    @pytest.mark.parametrize(
        "url",
        [
            FILE_URL,
            "https://fal.media/files/a/b.png",
            "https://cdn.fal.ai/x/y.mp4",
            "https://storage.googleapis.com/falserverless/up/a.png",
        ],
    )
    def test_a_file_on_one_of_fals_hosts_is_a_public_address(self, url: str) -> None:
        assert require_file_url(url) == url

    @pytest.mark.parametrize(
        "url",
        [
            "http://v3.fal.media/files/a.png",
            "https://example.com/files/a.png",
            "https://user:pw@v3.fal.media/files/a.png",
            "https://v3.fal.media:8443/files/a.png",
            "https://v3.fal.media",
            "https://v3.fal.media/",
            "https://storage.googleapis.com/elsewhere/a.png",
            "https://v3.fal.media/files/../a.png",
            "https://v3.fal.media/files/a b.png",
            "",
            None,
            5,
        ],
    )
    def test_any_other_address_is_refused(self, url: object) -> None:
        with pytest.raises(UrlRefusedError):
            require_file_url(url)

    @pytest.mark.parametrize("tail", ["?X-Goog-Signature=SECRET123", "#SECRET123", "?"])
    def test_an_address_with_a_query_or_a_fragment_is_refused_without_showing_it(
        self, tail: str
    ) -> None:
        with pytest.raises(UrlRefusedError) as raised:
            require_file_url(FILE_URL + tail)

        assert str(raised.value) == (
            f"{FILE_URL} is refused: a file address has a path and no query or fragment"
        )

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/a.png?X-Goog-Signature=SECRET123",
            "http://v3.fal.media/files/a.png?X-Goog-Signature=SECRET123",
            "https://user:SECRET123@v3.fal.media/files/a.png",
            "https://storage.googleapis.com/elsewhere/a.png?X-Goog-Signature=SECRET123",
        ],
    )
    def test_a_signed_address_is_never_shown_in_what_refuses_it(self, url: str) -> None:
        with pytest.raises(UrlRefusedError) as raised:
            require_file_url(url)

        assert "SECRET123" not in str(raised.value)


class TestARecordThatBreaksTheFormat:
    @pytest.mark.parametrize("digest", ["", "abc", "A" * 64, "g" * 64, "a" * 63, "a" * 65, None, 5])
    def test_a_hash_is_64_lowercase_hex_digits(self, digest: object) -> None:
        with pytest.raises(RecordError, match=r"^sha256 must be 64 lowercase hex digits"):
            unchecked_upload(sha256=digest)
        with pytest.raises(RecordError, match=r"^source_sha256 must be 64 lowercase hex digits"):
            FileOrigin("/work/a.png", digest)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^source_sha256 must be 64 lowercase hex digits"):
            TailOrigin("s02", 3.0, digest)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^source_sha256 must be 64 lowercase hex digits"):
            SliceOrigin("/work/song.wav", 1.0, 3.0, digest)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^source_sha256 must be 64 lowercase hex digits"):
            PartOrigin("voice", 1.0, 3.0, digest)  # type: ignore[arg-type]

    @pytest.mark.parametrize("size", [0, -1, 1.5, True, "12", None])
    def test_a_size_is_a_whole_number_of_bytes_and_not_zero(self, size: object) -> None:
        with pytest.raises(RecordError, match=r"^bytes must be a whole number of bytes, 1 or more"):
            unchecked_upload(size=size)
        with pytest.raises(RecordError, match=r"^bytes must be a whole number of bytes, 1 or more"):
            unchecked_prepared(size=size)

    @pytest.mark.parametrize("seconds", [0, -3, 0.0, float("nan"), float("inf"), True, "3", None])
    def test_the_seconds_of_a_tail_are_a_positive_number(self, seconds: object) -> None:
        with pytest.raises(RecordError, match=r"^seconds must be a positive number"):
            TailOrigin("s02", seconds, PLATE)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("start", "end", "message"),
        [
            (-0.5, 3.0, r"^start must be a number, 0 or more"),
            (float("nan"), 3.0, r"^start must be a number, 0 or more"),
            (True, 3.0, r"^start must be a number, 0 or more"),
            (1.0, 0, r"^end must be a positive number"),
            (1.0, "3", r"^end must be a positive number"),
            (3.0, 3.0, r"^end must be after start, got 3 to 3"),
            (4.0, 3.0, r"^end must be after start, got 4 to 3"),
        ],
    )
    def test_a_slice_starts_at_zero_or_later_and_ends_after_it_starts(
        self, start: object, end: object, message: str
    ) -> None:
        with pytest.raises(RecordError, match=message):
            SliceOrigin("/work/song.wav", start, end, PLATE)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("start", "end", "message"),
        [
            (-0.5, 3.0, r"^start must be a number, 0 or more"),
            (float("nan"), 3.0, r"^start must be a number, 0 or more"),
            (1.0, 0, r"^end must be a positive number"),
            (1.0, "3", r"^end must be a positive number"),
            (3.0, 3.0, r"^end must be after start, got 3 to 3"),
            (4.0, 3.0, r"^end must be after start, got 4 to 3"),
        ],
    )
    def test_a_part_starts_at_zero_or_later_and_ends_after_it_starts(
        self, start: object, end: object, message: str
    ) -> None:
        with pytest.raises(RecordError, match=message):
            PartOrigin("voice", start, end, PLATE)  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["", "  ", None, 5])
    def test_a_path_and_a_request_are_non_empty_texts(self, name: object) -> None:
        with pytest.raises(RecordError, match=r"^path must be a non-empty text"):
            FileOrigin(name, PLATE)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^path must be a non-empty text"):
            SliceOrigin(name, 1.0, 3.0, PLATE)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^request must be a non-empty text"):
            TailOrigin(name, 3.0, PLATE)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^request must be a non-empty text"):
            PartOrigin(name, 1.0, 3.0, PLATE)  # type: ignore[arg-type]
        with pytest.raises(RecordError, match=r"^path must be a non-empty text"):
            unchecked_prepared(path=name)

    @pytest.mark.parametrize("duration", [-0.1, float("nan"), float("inf"), True, "3"])
    def test_a_length_is_a_number_of_seconds_or_nothing(self, duration: object) -> None:
        with pytest.raises(RecordError, match="duration_s must be a number"):
            unchecked_upload(duration_s=duration)

    @pytest.mark.parametrize("duration", [None, 0.0, 3.2])
    def test_a_picture_has_no_length_and_a_video_has_one(self, duration: float | None) -> None:
        assert unchecked_upload(duration_s=duration).duration_s == duration

    @pytest.mark.parametrize(
        "url", ["http://v3.fal.media/a.png", "https://example.com/a.png", FILE_URL + "?sig=1"]
    )
    def test_an_upload_needs_a_public_address_of_fal(self, url: str) -> None:
        with pytest.raises(RecordError, match="is refused"):
            unchecked_upload(url=url)

    def test_the_error_is_a_value_error_so_a_command_ends_as_a_bad_call(self) -> None:
        assert issubclass(RecordError, ValueError)


class TestWritingAnUpload:
    def test_a_row_is_one_compact_ascii_line_whose_fields_come_in_a_fixed_order(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(duration_s=3.2))

        assert rows_in(upload_records) == [upload_row(duration_s=3.2).rstrip(b"\n")]

    def test_the_row_of_a_tail_says_the_request_and_the_seconds_and_the_source(
        self, upload_records: UploadRecords
    ) -> None:
        record = an_upload(a_tail(), VIDEO_URL, "tail", duration_s=3.0)

        upload_records.add_upload(record)

        assert rows_in(upload_records) == [
            upload_row(
                TAIL_ORIGIN, sha256=f'"{sha("tail")}"', url=f'"{VIDEO_URL}"', duration_s=3.0
            ).rstrip(b"\n")
        ]

    def test_the_row_of_a_slice_says_the_path_the_window_and_the_source(
        self, upload_records: UploadRecords
    ) -> None:
        record = an_upload(a_slice(), SOUND_URL, "slice", duration_s=8.0)

        upload_records.add_upload(record)

        assert rows_in(upload_records) == [
            upload_row(
                SLICE_ORIGIN, sha256=f'"{sha("slice")}"', url=f'"{SOUND_URL}"', duration_s=8.0
            ).rstrip(b"\n")
        ]

    def test_the_row_of_a_part_says_the_request_the_window_and_the_source(
        self, upload_records: UploadRecords
    ) -> None:
        record = an_upload(a_part(), PART_URL, "part", duration_s=3.5)

        upload_records.add_upload(record)

        assert rows_in(upload_records) == [
            upload_row(
                PART_ORIGIN, sha256=f'"{sha("part")}"', url=f'"{PART_URL}"', duration_s=3.5
            ).rstrip(b"\n")
        ]

    def test_the_time_is_that_of_the_clock_to_the_millisecond(
        self, upload_records: UploadRecords, clock: FakeClock
    ) -> None:
        clock.now = 5000.1239

        upload_records.add_upload(an_upload())

        assert b'"t":5000.124,' in rows_in(upload_records)[0]

    def test_a_path_outside_ascii_is_escaped_and_comes_back_whole(
        self, upload_records: UploadRecords
    ) -> None:
        origin = a_file("/work/plätes/é 日本.png")

        upload_records.add_upload(an_upload(origin))

        assert rows_in(upload_records)[0].isascii()
        assert upload_records.read().uploads[0].origin == origin

    def test_a_second_upload_is_added_after_the_first_and_leaves_it_as_it_was(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload())
        before = rows_in(upload_records)

        upload_records.add_upload(an_upload(url=OTHER_URL))

        assert rows_in(upload_records)[:1] == before
        assert len(rows_in(upload_records)) == 2

    def test_the_file_and_its_folder_are_private_to_the_user(
        self, upload_records: UploadRecords, fal_home: Path, open_umask: None
    ) -> None:
        upload_records.add_upload(an_upload())

        assert stat.S_IMODE(upload_records.path.stat().st_mode) == 0o600
        assert stat.S_IMODE(fal_home.stat().st_mode) == 0o700

    def test_the_file_and_the_lock_have_names_of_their_own_apart_from_the_ledger(
        self, upload_records: UploadRecords, fal_home: Path
    ) -> None:
        upload_records.add_upload(an_upload())

        assert sorted(path.name for path in fal_home.iterdir()) == ["uploads.jsonl", "uploads.lock"]

    def test_a_numpy_size_passes_the_check_but_is_refused_before_anything_is_written(
        self, upload_records: UploadRecords
    ) -> None:
        np = pytest.importorskip("numpy")

        with pytest.raises(RecordError, match="cannot be written as JSON"):
            upload_records.add_upload(an_upload(size=np.int64(1234)))
        assert rows_in(upload_records) == []

    def test_a_row_that_follows_a_cut_off_one_does_not_join_it(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload())
        with upload_records.path.open("ab") as handle:
            handle.write(b'{"v":1,"kind":"upl')

        upload_records.add_upload(an_upload(url=OTHER_URL))

        records = upload_records.read()
        assert [record.url for record in records.uploads] == [FILE_URL, OTHER_URL]
        assert len(records.damaged) == 1

    def test_the_writes_of_several_threads_are_all_kept_whole(
        self, upload_records: UploadRecords
    ) -> None:
        many = many_uploads(24)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(upload_records.add_upload, many))

        records = upload_records.read()
        assert records.intact
        assert sorted(record.sha256 for record in records.uploads) == sorted(
            record.sha256 for record in many
        )

    def test_the_lock_is_taken_for_a_write_and_nothing_is_written_when_it_is_not_given(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        locked = UploadRecords(fal_home, clock=clock, lock=BrokenLock())

        with pytest.raises(LockTimeoutError):
            locked.add_upload(an_upload())
        with pytest.raises(LockTimeoutError):
            locked.add_prepared(a_prepared())

        assert rows_in(locked) == []

    @pytest.mark.parametrize("record", [None, "row", {"sha256": PLATE}, a_prepared()])
    def test_what_is_no_upload_is_refused(
        self, upload_records: UploadRecords, record: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^record must be an UploadRecord"):
            upload_records.add_upload(record)  # type: ignore[arg-type]

    def test_the_log_names_the_bytes_and_the_public_address_and_no_more(
        self, upload_records: UploadRecords, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.upload_records")

        upload_records.add_upload(an_upload())

        assert [record.getMessage() for record in caplog.records] == [
            f"recorded the upload of {PLATE[:12]} (1234 bytes) as {FILE_URL}"
        ]


class TestWritingAPreparedFile:
    def test_a_row_says_where_the_file_lies_and_what_it_was_made_from(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_tail()))

        assert rows_in(upload_records) == [
            (
                f'{{"v":1,"kind":"prepared","t":{NOON},"bytes":1200,"origin":{TAIL_ORIGIN},'
                f'"path":"/home/media/file-1.png","sha256":"{sha("stripped plate")}"}}'
            ).encode()
        ]

    def test_it_is_written_once_however_often_the_same_preparation_is_recorded(
        self, upload_records: UploadRecords
    ) -> None:
        results = [upload_records.add_prepared(a_prepared()) for _ in range(3)]

        assert results == [True, False, False]
        assert len(rows_in(upload_records)) == 1

    @pytest.mark.parametrize(
        "other",
        [
            a_prepared(path="/home/media/file-2.png"),
            a_prepared(a_file("/work/elsewhere.png")),
            a_prepared(a_tail()),
            a_prepared(size=1201),
        ],
        ids=["another path", "another file", "another origin kind", "another size"],
    )
    def test_a_preparation_that_differs_in_anything_is_a_new_row(
        self, upload_records: UploadRecords, other: PreparedRecord
    ) -> None:
        upload_records.add_prepared(a_prepared())

        assert upload_records.add_prepared(other) is True
        assert len(rows_in(upload_records)) == 2

    def test_a_preparation_that_went_back_to_an_earlier_state_is_written_again(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared())
        upload_records.add_prepared(a_prepared(path="/home/media/file-2.png"))

        assert upload_records.add_prepared(a_prepared()) is True

    def test_another_file_is_another_row(self, upload_records: UploadRecords) -> None:
        upload_records.add_prepared(a_prepared())

        assert upload_records.add_prepared(a_prepared(label="another")) is True

    @pytest.mark.parametrize("record", [None, "row", an_upload()])
    def test_what_is_no_prepared_file_is_refused(
        self, upload_records: UploadRecords, record: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^record must be a PreparedRecord"):
            upload_records.add_prepared(record)  # type: ignore[arg-type]


class TestFindingWhatWasUploaded:
    def test_nothing_is_found_in_a_home_that_has_no_file(
        self, upload_records: UploadRecords
    ) -> None:
        records = upload_records.read()

        assert records == Records()
        assert records.for_file(PLATE) is None
        assert records.for_tail(PLATE, 3.0) is None
        assert records.for_slice(PLATE, 1.0, 3.0) is None
        assert records.for_url(FILE_URL) is None
        assert records.origins_of(PLATE) == ()
        assert not upload_records.path.exists()

    def test_what_was_written_is_read_back_whole(self, upload_records: UploadRecords) -> None:
        file_upload = an_upload(duration_s=None)
        tail_upload = an_upload(a_tail(seconds=2.5), VIDEO_URL, "tail", duration_s=2.5)
        prepared = a_prepared(a_tail())
        for record in (file_upload, tail_upload):
            upload_records.add_upload(record)
        upload_records.add_prepared(prepared)

        records = upload_records.read()

        assert records.uploads == (file_upload, tail_upload)
        assert records.prepared == (prepared,)
        assert records.intact

    def test_a_file_is_found_by_the_hash_of_the_file_named_in_the_plan(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload())

        found = upload_records.read().for_file(PLATE)

        assert found is not None
        assert found.url == FILE_URL

    def test_the_same_file_under_two_paths_is_one_record(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_file("/work/a/plate.png")))
        records = upload_records.read()

        assert records.for_file(PLATE) == records.uploads[0]
        assert len(records.uploads) == 1

    def test_the_hash_of_what_went_up_is_not_the_hash_of_the_file_that_is_looked_up(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(label="stripped bytes"))
        records = upload_records.read()

        assert records.for_file(sha("stripped bytes")) is None
        assert records.for_file(PLATE) is not None

    def test_a_file_that_changed_is_not_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload())

        assert upload_records.read().for_file(sha("plate, edited")) is None

    def test_two_uploads_of_one_file_give_the_newer_one(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(url=FILE_URL))
        upload_records.add_upload(an_upload(url=OTHER_URL))

        found = upload_records.read().for_file(PLATE)

        assert found is not None
        assert found.url == OTHER_URL

    def test_every_upload_of_one_file_is_listed_newest_first(
        self, upload_records: UploadRecords
    ) -> None:
        for url in (FILE_URL, OTHER_URL):
            upload_records.add_upload(an_upload(url=url))
        upload_records.add_upload(an_upload(a_file(source="another"), VIDEO_URL, "another"))

        found = upload_records.read().every_for_file(PLATE)

        assert [record.url for record in found] == [OTHER_URL, FILE_URL]

    def test_the_newer_row_wins_whatever_time_it_carries(
        self, upload_records: UploadRecords, clock: FakeClock
    ) -> None:
        upload_records.add_upload(an_upload(url=FILE_URL))
        clock.now -= 86_400

        upload_records.add_upload(an_upload(url=OTHER_URL))

        found = upload_records.read().for_file(PLATE)
        assert found is not None
        assert found.url == OTHER_URL

    def test_a_tail_is_not_found_as_a_file_and_a_file_not_as_a_tail(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(source="same"), VIDEO_URL, "tail"))
        upload_records.add_upload(an_upload(a_file(source="same"), FILE_URL, "file"))
        records = upload_records.read()

        assert records.for_file(sha("same")).url == FILE_URL  # type: ignore[union-attr]
        assert records.for_tail(sha("same"), 3.0).url == VIDEO_URL  # type: ignore[union-attr]

    @pytest.mark.parametrize("seconds", [3, 3.0, 3.0000001])
    def test_a_tail_is_found_by_its_source_and_its_seconds(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))

        found = upload_records.read().for_tail(sha("s02 output"), seconds)

        assert found is not None
        assert found.url == VIDEO_URL

    @pytest.mark.parametrize("seconds", [2.5, 3.001, 4, 30.2])
    def test_a_tail_of_other_seconds_is_not_found(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))

        assert upload_records.read().for_tail(sha("s02 output"), seconds) is None

    def test_a_tail_of_another_output_is_not_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "tail"))

        assert upload_records.read().for_tail(sha("a retake of s02"), 3.0) is None

    def test_the_same_tail_cut_twice_gives_the_newer_upload(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "first cut"))
        upload_records.add_upload(an_upload(a_tail(), OTHER_URL, "second cut"))

        found = upload_records.read().for_tail(sha("s02 output"), 3.0)

        assert found is not None
        assert found.url == OTHER_URL

    def test_a_slice_is_found_by_its_source_and_its_window(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_slice(), SOUND_URL, "slice", duration_s=8.0))
        records = upload_records.read()

        found = records.for_slice(sha("song"), 12.5, 20.5)

        assert found is not None
        assert (found.url, found.duration_s) == (SOUND_URL, 8.0)
        assert records.for_slice(sha("song"), 12.5000001, 20.4999999) == found

    @pytest.mark.parametrize(
        ("start", "end"), [(12.0, 20.5), (12.5, 20.0), (12.501, 20.5), (20.5, 12.5), (0.0, 8.0)]
    )
    def test_a_slice_of_another_window_is_not_found(
        self, upload_records: UploadRecords, start: float, end: float
    ) -> None:
        upload_records.add_upload(an_upload(a_slice(), SOUND_URL, "slice"))

        assert upload_records.read().for_slice(sha("song"), start, end) is None

    def test_a_slice_of_another_song_is_not_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_slice(), SOUND_URL, "slice"))

        assert upload_records.read().for_slice(sha("the song, remixed"), 12.5, 20.5) is None

    def test_a_slice_is_not_the_file_it_was_cut_from_and_not_a_tail_of_it(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_slice(source="same"), SOUND_URL, "slice"))
        upload_records.add_upload(an_upload(a_file(source="same"), FILE_URL, "file"))
        upload_records.add_upload(an_upload(a_tail(source="same", seconds=8.0), VIDEO_URL, "tail"))
        records = upload_records.read()

        assert records.for_slice(sha("same"), 12.5, 20.5).url == SOUND_URL  # type: ignore[union-attr]
        assert records.for_file(sha("same")).url == FILE_URL  # type: ignore[union-attr]
        assert records.for_tail(sha("same"), 8.0).url == VIDEO_URL  # type: ignore[union-attr]
        assert records.for_tail(sha("same"), 12.5) is None

    def test_the_same_slice_uploaded_twice_gives_the_newer_upload(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_slice(), SOUND_URL, "first cut"))
        upload_records.add_upload(an_upload(a_slice(), OTHER_URL, "second cut"))

        found = upload_records.read().for_slice(sha("song"), 12.5, 20.5)

        assert found is not None
        assert found.url == OTHER_URL

    def test_a_slice_survives_a_round_trip_through_the_file(
        self, upload_records: UploadRecords
    ) -> None:
        upload = an_upload(a_slice(), SOUND_URL, "slice", duration_s=8.0)
        prepared = a_prepared(a_slice(), path="/home/media/slice-1.wav")
        upload_records.add_upload(upload)
        upload_records.add_prepared(prepared)

        records = upload_records.read()

        assert (records.uploads, records.prepared) == ((upload,), (prepared,))
        assert records.intact

    def test_the_same_window_of_a_song_is_one_source_and_another_window_is_another(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_slice(start=1.0, end=3.0)))
        upload_records.add_prepared(a_prepared(a_slice(start=1.0000001, end=3.0)))
        upload_records.add_prepared(a_prepared(a_slice(start=2.0, end=4.0)))

        origins = upload_records.read().origins_of(sha("stripped plate"))

        assert origins == (a_slice(start=1.0, end=3.0), a_slice(start=2.0, end=4.0))

    def test_a_part_is_found_by_the_hash_of_the_fetched_file_and_its_window(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "part", duration_s=3.5))
        records = upload_records.read()

        found = records.for_part(sha("voice output"), 0.5, 4.0)

        assert found is not None
        assert (found.url, found.duration_s) == (PART_URL, 3.5)
        assert records.for_part(sha("voice output"), 0.5000001, 3.9999999) == found

    @pytest.mark.parametrize(
        ("start", "end"), [(0.0, 4.0), (0.5, 3.5), (0.501, 4.0), (4.0, 0.5), (1.0, 5.0)]
    )
    def test_a_part_of_another_window_is_not_found(
        self, upload_records: UploadRecords, start: float, end: float
    ) -> None:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "part"))

        assert upload_records.read().for_part(sha("voice output"), start, end) is None

    def test_a_retaken_output_has_no_part_uploaded_yet(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "part"))

        assert upload_records.read().for_part(sha("second take"), 0.5, 4.0) is None

    def test_a_part_is_not_the_file_it_was_cut_from_and_not_a_tail_of_it(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_part(source="same"), PART_URL, "part"))
        upload_records.add_upload(an_upload(a_file(source="same"), FILE_URL, "file"))
        upload_records.add_upload(an_upload(a_tail(source="same", seconds=4.0), VIDEO_URL, "tail"))
        records = upload_records.read()

        assert records.for_part(sha("same"), 0.5, 4.0).url == PART_URL  # type: ignore[union-attr]
        assert records.for_file(sha("same")).url == FILE_URL  # type: ignore[union-attr]
        assert records.for_tail(sha("same"), 4.0).url == VIDEO_URL  # type: ignore[union-attr]
        assert records.for_tail(sha("same"), 0.5) is None

    def test_a_slice_and_a_part_of_the_same_bytes_and_window_are_one_upload(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_part(source="same"), PART_URL, "cut"))
        records = upload_records.read()

        assert records.for_slice(sha("same"), 0.5, 4.0) == records.for_part(sha("same"), 0.5, 4.0)
        assert records.for_slice(sha("same"), 0.5, 4.0) is not None

    def test_the_same_part_uploaded_twice_gives_the_newer_upload(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "first cut"))
        upload_records.add_upload(an_upload(a_part(), OTHER_URL, "second cut"))

        found = upload_records.read().for_part(sha("voice output"), 0.5, 4.0)

        assert found is not None
        assert found.url == OTHER_URL

    def test_a_part_survives_a_round_trip_through_the_file(
        self, upload_records: UploadRecords
    ) -> None:
        upload = an_upload(a_part(), PART_URL, "part", duration_s=3.5)
        prepared = a_prepared(a_part(), path="/home/media/part-1.wav")
        upload_records.add_upload(upload)
        upload_records.add_prepared(prepared)

        records = upload_records.read()

        assert (records.uploads, records.prepared) == ((upload,), (prepared,))
        assert records.intact

    def test_the_parts_of_one_fetched_file_that_came_out_as_the_same_bytes_name_each_window(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_part(start=1.0, end=3.0)))
        upload_records.add_prepared(a_prepared(a_part(start=1.0000001, end=3.0)))
        upload_records.add_prepared(a_prepared(a_part(start=2.0, end=4.0)))

        origins = upload_records.read().origins_of(sha("stripped plate"))

        assert origins == (a_part(start=1.0, end=3.0), a_part(start=2.0, end=4.0))

    def test_an_address_is_found_with_its_newest_record(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(label="one", duration_s=1.0))
        upload_records.add_upload(an_upload(label="two", duration_s=2.0))

        found = upload_records.read().for_url(FILE_URL)

        assert found is not None
        assert found.duration_s == 2.0

    def test_an_address_nobody_uploaded_is_not_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload())

        assert upload_records.read().for_url(OTHER_URL) is None

    def test_a_prepared_file_made_from_two_sources_names_both_oldest_first(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_file("/work/old.png", "old")))
        upload_records.add_prepared(a_prepared(a_tail(), path="/home/media/file-2.png"))
        records = upload_records.read()

        assert records.origins_of(sha("stripped plate")) == (
            a_file("/work/old.png", "old"),
            a_tail(),
        )
        assert records.origins_of(sha("unknown")) == ()

    def test_a_source_noted_twice_is_named_once_by_its_newest_note_and_moves_to_the_end(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_file("/work/one.png")))
        upload_records.add_prepared(a_prepared(a_tail()))
        upload_records.add_prepared(a_prepared(a_file("/work/two.png"), path="/home/media/b.png"))

        origins = upload_records.read().origins_of(sha("stripped plate"))

        assert origins == (a_tail(), a_file("/work/two.png"))

    def test_the_same_seconds_of_one_output_are_one_source_and_other_seconds_are_another(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(a_prepared(a_tail("s02", 3.0)))
        upload_records.add_prepared(a_prepared(a_tail("s05", 3.0000001)))
        upload_records.add_prepared(a_prepared(a_tail("s02", 2.0)))

        origins = upload_records.read().origins_of(sha("stripped plate"))

        assert origins == (a_tail("s05", 3.0), a_tail("s02", 2.0))

    def test_reading_takes_no_lock(self, fal_home: Path, clock: FakeClock) -> None:
        UploadRecords(fal_home, clock=clock).add_upload(an_upload())
        locked = UploadRecords(fal_home, clock=clock, lock=BrokenLock())

        assert len(locked.read().uploads) == 1

    def test_a_file_that_cannot_be_read_is_a_storage_error_with_the_name_of_the_records(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.path.mkdir(parents=True)

        with pytest.raises(LedgerStorageError, match=r"^cannot read the upload records "):
            upload_records.read()


class TestWhenAnUploadWentUp:
    def test_a_row_read_back_carries_the_moment_it_was_written(
        self, upload_records: UploadRecords, clock: FakeClock
    ) -> None:
        clock.now = 5000.1239
        upload_records.add_upload(an_upload())

        assert upload_records.read().uploads[0].uploaded_at == 5000.124

    def test_a_row_of_a_file_written_before_the_moment_was_kept_reads_with_its_t(
        self, upload_records: UploadRecords
    ) -> None:
        put_raw(upload_records, upload_row())

        assert [record.uploaded_at for record in upload_records.read().uploads] == [NOON]

    def test_the_moment_is_not_part_of_what_went_up(self) -> None:
        assert replace(an_upload(), uploaded_at=NOON) == an_upload()

    def test_an_upload_not_yet_written_has_no_moment(self) -> None:
        assert an_upload().uploaded_at is None

    @pytest.mark.parametrize("moment", ["12", True, float("nan")])
    def test_a_moment_is_a_number(self, moment: object) -> None:
        with pytest.raises(RecordError, match=r"^uploaded_at must be a number, got "):
            unchecked_upload(uploaded_at=moment)


class TestTheStore:
    @pytest.mark.parametrize("home", [None, "/home/x", 5])
    def test_the_home_is_a_path(self, home: object) -> None:
        with pytest.raises(ValueError, match=r"^home must be a Path"):
            UploadRecords(home)  # type: ignore[arg-type]
