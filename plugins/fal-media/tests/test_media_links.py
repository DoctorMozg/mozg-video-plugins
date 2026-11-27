"""Finding the upload that stands for a local form of a plan: by the bytes, never by the name."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, make_entry
from fal_plan_docs import plan_of, plate, request
from fal_upload_records_docs import (
    FILE_URL,
    OTHER_URL,
    PART_URL,
    SOUND_URL,
    VIDEO_URL,
    a_file,
    a_part,
    a_tail,
    an_upload,
    sha,
    upload_file,
)
from falkit.config import MAX_DOWNLOAD_BYTES, UPLOAD_MAX_BYTES
from falkit.ledger_file import LedgerStorageError
from falkit.media_files import sha256_of
from falkit.media_forms import FileForm, PartForm, SliceForm, TailForm
from falkit.media_links import (
    FetchedSource,
    MediaLinks,
    fetched_source,
    links_for,
    local_path,
    reuse_notice,
    upload_age,
    uploaded_text,
)
from falkit.plan_model import Plan
from falkit.upload_records import Records, SliceOrigin, UploadRecords

MakeFile = Callable[[str, bytes | str], Path]
FETCHED = FetchedSource(sha("s02 output"), "/work/out/s02.mp4")
SOURCES = {"s02": FETCHED}
VOICE = FetchedSource(sha("voice output"), "/work/out/voice.mp3")


def file_form(path: str) -> FileForm:
    return FileForm(path, f"@file:{path}")


def tail_form(source: str = "s02", seconds: float = 3.0) -> TailForm:
    return TailForm(source, seconds, f"@tail:{source}:{seconds:g}")


def slice_form(path: str = "song.wav", start: float = 12.5, end: float = 20.5) -> SliceForm:
    return SliceForm(path, start, end, f"@slice:{path}:{start:g}:{end:g}")


def part_form(source: str = "voice", start: float = 0.5, end: float = 4.0) -> PartForm:
    return PartForm(source, start, end, f"@part:{source}:{start:g}:{end:g}")


def upload_slice(
    upload_records: UploadRecords, song: Path, start: float, end: float, url: str = SOUND_URL
) -> None:
    """Records that the cut of the song between two seconds went up and was given `url`."""
    digest = sha256_of(song)[0]
    origin = SliceOrigin(str(song), start, end, digest)
    upload_records.add_upload(an_upload(origin, url, label=f"slice {start} {end}"))


def uploaded_file(upload_records: UploadRecords, path: Path, url: str = FILE_URL) -> Records:
    upload_file(upload_records, path, url)
    return upload_records.read()


class TestTheFetchedFileOfACall:
    def test_the_first_file_that_names_a_path_and_a_hash_is_the_source(self) -> None:
        entry = make_entry(
            files=(
                {"path": "/work/out/a.mp4", "sha256": sha("a"), "url": "https://v3.fal.media/a"},
                {"path": "/work/out/b.mp4", "sha256": sha("b")},
            )
        )

        assert fetched_source(entry) == FetchedSource(sha("a"), "/work/out/a.mp4")

    @pytest.mark.parametrize(
        "broken",
        [
            {"path": "/work/a.mp4"},
            {"sha256": sha("a")},
            {"path": "/work/a.mp4", "sha256": "abc"},
            {"path": "/work/a.mp4", "sha256": sha("a").upper()},
            {"path": "  ", "sha256": sha("a")},
            {"path": 5, "sha256": sha("a")},
            {"path": "/work/a.mp4", "sha256": None},
            {},
        ],
        ids=[
            "no hash",
            "no path",
            "short hash",
            "upper case hash",
            "blank path",
            "number",
            "null",
            "empty",
        ],
    )
    def test_a_file_that_lacks_either_is_passed_over_for_the_next(
        self, broken: dict[str, object]
    ) -> None:
        good = {"path": "/work/b.mp4", "sha256": sha("b")}

        assert fetched_source(make_entry(files=(broken, good))) == FetchedSource(
            sha("b"), "/work/b.mp4"
        )
        assert fetched_source(make_entry(files=(broken,))) is None

    def test_a_call_without_files_has_no_source(self) -> None:
        assert fetched_source(make_entry()) is None


class TestWhereAFileFormPoints:
    def test_an_absolute_path_is_the_path(self) -> None:
        assert local_path(file_form("/work/a/plate.png"), None) == Path("/work/a/plate.png")

    def test_a_relative_path_counts_from_the_folder_of_the_plan(self) -> None:
        assert local_path(file_form("plates/plate.png"), Path("/work/film")) == Path(
            "/work/film/plates/plate.png"
        )

    @pytest.mark.parametrize(
        ("written", "meant"),
        [
            ("./plate.png", "/work/film/plate.png"),
            ("plates/../plate.png", "/work/film/plate.png"),
            ("../shared/plate.png", "/work/shared/plate.png"),
            ("plates//plate.png", "/work/film/plates/plate.png"),
        ],
    )
    def test_dots_and_doubled_slashes_are_cleaned_without_asking_the_disk(
        self, written: str, meant: str
    ) -> None:
        assert local_path(file_form(written), Path("/work/film")) == Path(meant)

    def test_a_relative_path_of_a_plan_that_was_not_read_from_a_file_points_nowhere(self) -> None:
        assert local_path(file_form("plate.png"), None) is None

    def test_the_same_form_follows_the_plan_to_another_folder(self) -> None:
        form = file_form("plate.png")

        assert local_path(form, Path("/work/film")) != local_path(form, Path("/work/moved"))
        assert local_path(form, Path("/work/moved")) == Path("/work/moved/plate.png")

    def test_a_link_in_the_folder_is_not_followed(self, tmp_path: Path) -> None:
        real = tmp_path / "real"
        real.mkdir()
        os.symlink(real, tmp_path / "link")

        assert local_path(file_form("plate.png"), tmp_path / "link") == tmp_path / "link/plate.png"

    @pytest.mark.parametrize("form", [None, "@file:a.png", tail_form()])
    def test_only_a_file_or_a_slice_form_has_a_path(self, form: object) -> None:
        with pytest.raises(ValueError, match=r"^form must be a FileForm or a SliceForm, got "):
            local_path(form, None)  # type: ignore[arg-type]

    def test_a_slice_points_where_its_path_points(self) -> None:
        assert local_path(slice_form("/work/songs/song.wav"), None) == Path("/work/songs/song.wav")
        assert local_path(slice_form("songs/song.wav"), Path("/work/film")) == Path(
            "/work/film/songs/song.wav"
        )
        assert local_path(slice_form("../song.wav"), Path("/work/film")) == Path("/work/song.wav")
        assert local_path(slice_form("song.wav"), None) is None


class TestTheUploadOfAFile:
    def test_a_file_that_went_up_is_found_by_its_bytes(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate = make_file("film/plate.png", b"the plate")
        records = uploaded_file(upload_records, plate)

        links = MediaLinks(records, tmp_path / "film")

        assert links.url_of(file_form("plate.png"), {}) == FILE_URL

    def test_the_same_file_under_another_name_is_the_same_upload(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("film/copy/renamed.png", b"the plate")

        links = MediaLinks(records, tmp_path / "film")

        assert links.url_of(file_form("copy/renamed.png"), {}) == FILE_URL

    def test_a_file_that_was_edited_since_is_not_found(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("film/plate.png", b"the plate, retouched")

        assert MediaLinks(records, tmp_path / "film").url_of(file_form("plate.png"), {}) is None

    def test_a_file_that_was_never_uploaded_is_not_found(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        make_file("film/plate.png", b"the plate")

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(file_form("plate.png"), {}) is None

    def test_a_plan_moved_with_its_files_keeps_its_uploads(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("moved/plate.png", b"the plate")

        links = MediaLinks(records, tmp_path / "moved")

        assert links.url_of(file_form("plate.png"), {}) == FILE_URL

    def test_a_plan_moved_without_its_files_finds_nothing(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        (tmp_path / "moved").mkdir()

        links = MediaLinks(records, tmp_path / "moved")

        assert links.url_of(file_form("plate.png"), {}) is None

    def test_a_plan_moved_over_another_file_of_the_same_name_finds_the_other_file(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("moved/plate.png", b"another picture under the same name")

        assert MediaLinks(records, tmp_path / "moved").url_of(file_form("plate.png"), {}) is None

    def test_two_uploads_of_one_file_give_the_newer(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate = make_file("film/plate.png", b"the plate")
        uploaded_file(upload_records, plate, FILE_URL)
        records = uploaded_file(upload_records, plate, OTHER_URL)

        links = MediaLinks(records, tmp_path / "film")
        assert links.url_of(file_form("plate.png"), {}) == OTHER_URL
        assert links.urls_of(file_form("plate.png"), {}) == (OTHER_URL, FILE_URL)

    def test_an_address_recorded_twice_is_listed_once(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate = make_file("film/plate.png", b"the plate")
        uploaded_file(upload_records, plate, FILE_URL)
        records = uploaded_file(upload_records, plate, FILE_URL)

        links = MediaLinks(records, tmp_path / "film")

        assert links.urls_of(file_form("plate.png"), {}) == (FILE_URL,)

    def test_the_absolute_path_works_without_a_folder(
        self, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        plate = make_file("film/plate.png", b"the plate")
        records = uploaded_file(upload_records, plate)

        assert MediaLinks(records, None).url_of(file_form(str(plate)), {}) == FILE_URL

    def test_a_relative_path_without_a_folder_finds_nothing(
        self, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))

        assert MediaLinks(records, None).url_of(file_form("plate.png"), {}) is None

    def test_the_bytes_are_hashed_once_however_many_forms_name_the_file(
        self,
        make_file: MakeFile,
        upload_records: UploadRecords,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        records = uploaded_file(upload_records, make_file("film/plate.png", b"the plate"))
        links = MediaLinks(records, tmp_path / "film")
        calls: list[Path] = []

        def counting(path: Path) -> tuple[str, int]:
            calls.append(path)
            return sha256_of(path)

        monkeypatch.setattr("falkit.media_links.sha256_of", counting)

        urls = [
            links.url_of(file_form(name), {}) for name in ("plate.png", "./plate.png", "plate.png")
        ]

        assert urls == [FILE_URL] * 3
        assert len(calls) == 1

    def test_the_tail_of_a_request_is_no_upload_of_a_file(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate = make_file("film/plate.png", b"the plate")
        upload_records.add_upload(an_upload(a_tail(source="plate"), VIDEO_URL, "tail"))
        digest = sha256_of(plate)[0]
        assert digest != sha("plate")

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(file_form("plate.png"), {}) is None


class TestAFileThatCannotHaveBeenUploaded:
    @pytest.fixture
    def links(self, upload_records: UploadRecords, tmp_path: Path) -> MediaLinks:
        return MediaLinks(upload_records.read(), tmp_path)

    def test_a_missing_file_has_no_upload(self, links: MediaLinks) -> None:
        assert links.url_of(file_form("gone.png"), {}) is None

    def test_a_folder_has_no_upload(self, links: MediaLinks, tmp_path: Path) -> None:
        (tmp_path / "plates").mkdir()

        assert links.url_of(file_form("plates"), {}) is None

    def test_a_pipe_is_not_read_and_the_run_does_not_hang(
        self, links: MediaLinks, tmp_path: Path
    ) -> None:
        os.mkfifo(tmp_path / "pipe.png")

        assert links.url_of(file_form("pipe.png"), {}) is None

    def test_an_empty_file_has_no_upload(self, links: MediaLinks, make_file: MakeFile) -> None:
        make_file("empty.png", b"")

        assert links.url_of(file_form("empty.png"), {}) is None

    def test_a_file_over_the_limit_is_not_hashed(
        self, links: MediaLinks, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        big = tmp_path / "big.mp4"
        big.touch()
        os.truncate(big, 90_000_001)
        monkeypatch.setattr("falkit.media_links.sha256_of", lambda path: pytest.fail("hashed"))

        assert links.url_of(file_form("big.mp4"), {}) is None

    def test_a_file_that_cannot_be_read_has_no_upload_and_is_warned_of_once(
        self,
        links: MediaLinks,
        make_file: MakeFile,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        make_file("locked.png", b"the plate")

        def refuse(path: Path) -> tuple[str, int]:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr("falkit.media_links.sha256_of", refuse)
        caplog.set_level(logging.DEBUG, logger="falkit")

        first = links.url_of(file_form("locked.png"), {})
        second = links.url_of(file_form("locked.png"), {})

        assert (first, second) == (None, None)
        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert warnings[0].endswith(
            "so an upload of it cannot be found: [Errno 13] Permission denied"
        )


class TestTheUploadOfATail:
    def test_a_tail_is_found_by_the_fetched_file_it_was_cut_from_and_its_seconds(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "tail"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(), SOURCES) == VIDEO_URL

    @pytest.mark.parametrize("seconds", [3, 3.0, 3.0004])
    def test_three_and_three_point_zero_are_the_same_tail(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(seconds=seconds), SOURCES) == VIDEO_URL

    @pytest.mark.parametrize("seconds", [2.0, 3.01, 30.2])
    def test_other_seconds_are_another_tail(
        self, upload_records: UploadRecords, seconds: float
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(seconds=seconds), SOURCES) is None

    def test_a_retake_of_the_request_is_another_source_and_so_another_tail(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "tail"))
        retaken = {"s02": FetchedSource(sha("a retake of s02"), "/work/out/s02-a2.mp4")}

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(), retaken) is None

    def test_a_request_without_a_fetched_file_has_no_tail(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "tail"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(), {}) is None
        assert links.url_of(tail_form("s03"), SOURCES) is None

    def test_the_same_tail_uploaded_twice_gives_the_newer(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, "first cut"))
        upload_records.add_upload(an_upload(a_tail(), OTHER_URL, "second cut"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(), SOURCES) == OTHER_URL
        assert links.urls_of(tail_form(), SOURCES) == (OTHER_URL, VIDEO_URL)

    def test_a_file_that_happens_to_have_the_hash_of_the_source_is_no_tail(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_file(source="s02 output"), FILE_URL, "file"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(tail_form(), SOURCES) is None


class TestTheUploadOfAPart:
    @pytest.fixture
    def links(self, upload_records: UploadRecords) -> MediaLinks:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "part"))
        return MediaLinks(upload_records.read(), None)

    def test_a_part_is_found_by_the_fetched_file_it_was_cut_from_and_its_window(
        self, links: MediaLinks
    ) -> None:
        assert links.url_of(part_form(), {"voice": VOICE}) == PART_URL

    @pytest.mark.parametrize("end", [4, 4.0, 4.0004])
    def test_the_same_window_written_another_way_is_the_same_part(
        self, links: MediaLinks, end: float
    ) -> None:
        assert links.url_of(part_form(end=end), {"voice": VOICE}) == PART_URL

    @pytest.mark.parametrize(("start", "end"), [(0.0, 4.0), (0.5, 3.5), (0.51, 4.0), (1.0, 5.0)])
    def test_another_window_is_another_part(
        self, links: MediaLinks, start: float, end: float
    ) -> None:
        assert links.url_of(part_form(start=start, end=end), {"voice": VOICE}) is None

    def test_a_retake_of_the_request_is_another_source_and_so_another_part(
        self, links: MediaLinks
    ) -> None:
        retaken = {"voice": FetchedSource(sha("a retake of voice"), "/work/out/voice-a2.mp3")}

        assert links.url_of(part_form(), retaken) is None

    def test_a_request_without_a_fetched_file_has_no_part(self, links: MediaLinks) -> None:
        assert links.url_of(part_form(), {}) is None
        assert links.url_of(part_form("other"), {"voice": VOICE}) is None

    def test_the_same_part_uploaded_twice_gives_the_newer(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_part(), PART_URL, "first cut"))
        upload_records.add_upload(an_upload(a_part(), OTHER_URL, "second cut"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(part_form(), {"voice": VOICE}) == OTHER_URL
        assert links.urls_of(part_form(), {"voice": VOICE}) == (OTHER_URL, PART_URL)

    def test_a_tail_of_the_same_file_is_no_part_of_it(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_tail("voice", 4.0, "voice output"), VIDEO_URL, "t"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(part_form(), {"voice": VOICE}) is None

    def test_no_file_is_hashed_for_a_part_for_the_ledger_has_the_hash_already(
        self, links: MediaLinks, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(path: Path) -> tuple[str, int]:
            raise AssertionError(f"{path} was hashed")

        monkeypatch.setattr("falkit.media_links.sha256_of", refuse)

        assert links.url_of(part_form(), {"voice": VOICE}) == PART_URL


class TestTheUploadOfASlice:
    @pytest.fixture
    def song(self, make_file: MakeFile) -> Path:
        return make_file("film/song.wav", b"the bytes of a song")

    @pytest.fixture
    def links(self, upload_records: UploadRecords, tmp_path: Path) -> MediaLinks:
        return MediaLinks(upload_records.read(), tmp_path / "film")

    def test_a_slice_is_found_by_the_bytes_of_the_song_and_its_window(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("song.wav", 12.5, 20.5), {}) == SOUND_URL

    @pytest.mark.parametrize(
        ("start", "end"), [(12.0, 20.5), (12.5, 21.0), (0.0, 8.0), (13.5, 21.5), (12.5, 20.49)]
    )
    def test_another_window_of_the_song_is_another_slice(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path, start: float, end: float
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("song.wav", start, end), {}) is None

    def test_the_same_window_written_with_more_zeros_is_the_same_slice(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("song.wav", 12.5004, 20.5), {}) == SOUND_URL

    def test_the_same_song_under_another_name_gives_the_same_slice(
        self, song: Path, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)
        make_file("film/copy/the same song.wav", b"the bytes of a song")

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("copy/the same song.wav", 12.5, 20.5), {}) == SOUND_URL

    def test_a_song_that_was_edited_since_has_no_upload_to_find(
        self, song: Path, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)
        make_file("film/song.wav", b"the bytes of a remix")

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("song.wav", 12.5, 20.5), {}) is None

    def test_two_uploads_of_one_slice_give_the_newer(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5, SOUND_URL)
        upload_slice(upload_records, song, 12.5, 20.5, OTHER_URL)

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(slice_form("song.wav", 12.5, 20.5), {}) == OTHER_URL
        assert links.urls_of(slice_form("song.wav", 12.5, 20.5), {}) == (OTHER_URL, SOUND_URL)

    def test_a_slice_is_no_upload_of_the_whole_song_and_the_whole_song_is_no_slice(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)
        upload_file(upload_records, song, FILE_URL)

        links = MediaLinks(upload_records.read(), tmp_path / "film")

        assert links.url_of(file_form("song.wav"), {}) == FILE_URL
        assert links.url_of(slice_form("song.wav", 0.0, 100.0), {}) is None

    def test_a_song_gone_or_never_placed_has_no_slice(
        self, song: Path, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)

        links = MediaLinks(upload_records.read(), tmp_path / "film")
        without_folder = MediaLinks(upload_records.read(), None)

        assert links.url_of(slice_form("gone.wav", 12.5, 20.5), {}) is None
        assert without_folder.url_of(slice_form("song.wav", 12.5, 20.5), {}) is None

    def test_a_song_over_the_size_of_an_upload_is_still_looked_up_for_only_the_cut_goes_up(
        self, links: MediaLinks, make_file: MakeFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        long_song = make_file("film/long.wav", b"")
        os.truncate(long_song, UPLOAD_MAX_BYTES + 1)
        hashed: list[Path] = []

        def counting(path: Path) -> tuple[str, int]:
            hashed.append(path)
            return sha("a long song"), UPLOAD_MAX_BYTES + 1

        monkeypatch.setattr("falkit.media_links.sha256_of", counting)

        assert links.url_of(slice_form("long.wav", 1.0, 5.0), {}) is None
        assert links.url_of(file_form("long.wav"), {}) is None
        assert hashed == [long_song]

    def test_a_song_over_the_limit_of_a_download_is_not_hashed(
        self, links: MediaLinks, make_file: MakeFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        huge = make_file("film/huge.wav", b"")
        os.truncate(huge, MAX_DOWNLOAD_BYTES + 1)
        monkeypatch.setattr("falkit.media_links.sha256_of", lambda path: pytest.fail("hashed"))

        assert links.url_of(slice_form("huge.wav", 1.0, 5.0), {}) is None

    def test_the_bytes_are_hashed_once_however_many_slices_name_the_song(
        self,
        song: Path,
        upload_records: UploadRecords,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        upload_slice(upload_records, song, 12.5, 20.5)
        links = MediaLinks(upload_records.read(), tmp_path / "film")
        calls: list[Path] = []

        def counting(path: Path) -> tuple[str, int]:
            calls.append(path)
            return sha256_of(path)

        monkeypatch.setattr("falkit.media_links.sha256_of", counting)

        urls = [
            links.url_of(slice_form("song.wav", 12.5, 20.5), {}),
            links.url_of(slice_form("./song.wav", 12.5, 20.5), {}),
            links.url_of(slice_form("song.wav", 1.0, 3.0), {}),
        ]

        assert urls == [SOUND_URL, SOUND_URL, None]
        assert len(calls) == 1


class TestWhetherTheRecordsAreWhole:
    @pytest.mark.parametrize(
        ("records", "whole"),
        [
            (Records(), True),
            (Records(damaged=("line 2: the line is not valid JSON",)), False),
            (Records(torn_tail="line 3: the line is not valid JSON"), False),
        ],
        ids=["whole", "a damaged line", "a cut-off row"],
    )
    def test_the_links_say_what_the_records_say(self, records: Records, whole: bool) -> None:
        assert MediaLinks(records, None).intact is whole


class TestTheInputs:
    @pytest.mark.parametrize("records", [None, "records", ()])
    def test_the_records_are_records(self, records: object) -> None:
        with pytest.raises(ValueError, match=r"^records must be Records, got "):
            MediaLinks(records, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("folder", ["/work", 5, b"/work"])
    def test_the_folder_is_a_path_or_nothing(self, folder: object) -> None:
        with pytest.raises(ValueError, match=r"^folder must be a Path or None, got "):
            MediaLinks(Records(), folder)  # type: ignore[arg-type]


def unread_records() -> UploadRecords:
    raise AssertionError("the upload records were read")


def with_image(link: str) -> Plan:
    return plan_of(request(input={"duration": "4", "image_urls": [link]}))


class TestTheLinksOfAPlan:
    @pytest.mark.parametrize(
        "document",
        [
            plan_of(request()),
            plan_of(plate(), request(input={"duration": "4", "image_urls": ["@ref:plate"]})),
            with_image("see @file:plate.png in the text"),
        ],
        ids=["no links", "a reference", "a mark inside a text"],
    )
    def test_a_plan_without_local_media_leaves_the_records_unread(self, document: Plan) -> None:
        assert links_for(document, unread_records) is None

    @pytest.mark.parametrize(
        "form", ["@file:plate.png", "@tail:clip:3", "@file:", "@tail:clip", "@part:clip:0:3"]
    )
    def test_a_plan_with_a_form_gets_links(self, form: str, upload_records: UploadRecords) -> None:
        assert isinstance(links_for(with_image(form), lambda: upload_records), MediaLinks)

    def test_the_links_look_in_the_folder_of_the_plan(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        document = replace(with_image("@file:plate.png"), folder=tmp_path / "film")

        links = links_for(document, lambda: upload_records)

        assert links is not None
        assert links.url_of(file_form("plate.png"), {}) == FILE_URL

    def test_the_records_are_read_once(self, upload_records: UploadRecords) -> None:
        opened: list[UploadRecords] = []

        def factory() -> UploadRecords:
            opened.append(upload_records)
            return upload_records

        links_for(with_image("@file:plate.png"), factory)

        assert len(opened) == 1

    def test_records_that_cannot_be_read_stop_the_plan_that_needs_them(self) -> None:
        def broken() -> UploadRecords:
            raise LedgerStorageError("cannot read the upload records")

        with pytest.raises(LedgerStorageError, match=r"^cannot read the upload records$"):
            links_for(with_image("@tail:clip:3"), broken)

    @pytest.mark.parametrize("document", [None, "plan", {"requests": []}])
    def test_the_plan_is_a_plan(self, document: object) -> None:
        with pytest.raises(ValueError, match=r"^plan must be a Plan, got "):
            links_for(document, unread_records)  # type: ignore[arg-type]


class TestTheAgeOfAnUpload:
    @pytest.mark.parametrize(
        ("seconds", "shown"),
        [
            (0, "under a minute"),
            (59.9, "under a minute"),
            (-30, "under a minute"),
            (60, "1 min"),
            (3599, "59 min"),
            (3600, "1 h 0 min"),
            (2 * 3600 + 5 * 60, "2 h 5 min"),
            (86400, "1 d 0 h"),
            (4.5 * 86400, "4 d 12 h"),
        ],
    )
    def test_the_age_is_told_in_its_two_largest_units(self, seconds: float, shown: str) -> None:
        assert upload_age(seconds) == shown

    @pytest.mark.parametrize("seconds", ["60", None, True, float("inf")])
    def test_the_age_is_a_number(self, seconds: object) -> None:
        with pytest.raises(ValueError, match=r"^seconds must be a number, got "):
            upload_age(seconds)  # type: ignore[arg-type]

    def test_the_moment_is_told_with_the_age(self) -> None:
        assert uploaded_text(NOON, 90000) == "uploaded 2026-10-24T12:00:00Z (1 d 1 h ago)"


class TestTheNoteOnAReusedUpload:
    def test_each_form_sent_as_a_recorded_upload_gets_a_line(self) -> None:
        plate_up = replace(an_upload(), uploaded_at=NOON)
        tail_up = replace(an_upload(a_tail(), VIDEO_URL, "tail"), uploaded_at=NOON + 60)
        records = Records((plate_up, tail_up))
        media = {"@file:plate.png": FILE_URL, "@tail:s02:3": VIDEO_URL}

        shown = reuse_notice("shot", media, records, NOON + 2 * 86400)

        assert shown == (
            "falkit: note: shot sends @file:plate.png as its earlier upload, "
            "uploaded 2026-10-24T12:00:00Z (2 d 0 h ago)\n"
            "falkit: note: shot sends @tail:s02:3 as its earlier upload, "
            "uploaded 2026-10-24T12:01:00Z (1 d 23 h ago)\n"
        )

    def test_an_address_no_row_gave_or_a_row_without_its_moment_says_nothing(self) -> None:
        records = Records((an_upload(),))

        assert reuse_notice("shot", {"@file:plate.png": FILE_URL}, records, NOON) == ""
        assert reuse_notice("shot", {"@file:other.png": OTHER_URL}, records, NOON) == ""
