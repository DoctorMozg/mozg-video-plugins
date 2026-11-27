"""`falkit upload --file-url`: what is recorded for a plan, and what keeps a record from it."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest
from fal_fetch_docs import TOOL_VERSION, FakeReply, probe_document, probed, video_stream
from fal_ledger_docs import BrokenLock, FakeClock
from fal_upload_cli_docs import Result, Rig, run
from fal_upload_docs import (
    CLIP_AND_SOUND,
    CONTENT,
    FAL_URL,
    SECRET,
    a_file,
    putting,
    uploader_for,
)
from falkit.fetch_process import ProcessResult
from falkit.upload_cli import UploadCommand
from falkit.upload_records import (
    FileOrigin,
    PartOrigin,
    PreparedRecord,
    SliceOrigin,
    TailOrigin,
    UploadRecords,
)

FILE_URL = "https://v3.fal.media/files/zebra/clip.mp4"
OTHER_FILE_URL = "https://v3.fal.media/files/lion/clip.mp4"
DIGEST = hashlib.sha256(CONTENT).hexdigest()
PLACE = "+37.3349-122.0090/"
NOTICE = (
    "falkit: notice: the file is public: anyone who has its address can download it, "
    "and fal documents no expiry for a prepared upload\n"
)
LOCATED = probed(probe_document(tags={"location": PLACE}))
STILL = probed(probe_document([video_stream(duration="N/A", nb_frames="1")], duration="N/A"))
LONG_CLIP = probed(probe_document([video_stream(duration="3.2")], duration="3.2"))


def rig_for(
    folder: Path,
    records: UploadRecords,
    *replies: FakeReply | Exception,
    step: ProcessResult = CLIP_AND_SOUND,
    name: str = "clip.mp4",
) -> Rig:
    """The command with the given records, a fake PUT and a fake ffprobe, and a file to upload."""
    transport = putting(*replies)
    # Each upload asks ffprobe for its version first, then for the file.
    again = (TOOL_VERSION, step) * (max(len(replies), 1) - 1)
    uploader, runner = uploader_for(transport, step, *again)
    command = UploadCommand(lambda: uploader, lambda: records)
    return Rig(command, transport, runner, a_file(folder, name=name))


@pytest.fixture
def rig(tmp_path: Path, upload_records: UploadRecords) -> Rig:
    return rig_for(tmp_path / "in", upload_records, FakeReply(200))


def prepared(origin: FileOrigin | TailOrigin | PartOrigin | SliceOrigin) -> PreparedRecord:
    return PreparedRecord(DIGEST, len(CONTENT), "/home/media/file-1.mp4", origin)


class TestRecordingAnUpload:
    def test_the_address_is_recorded_for_the_bytes_that_went_up(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        result = rig.upload("--file-url", FILE_URL)

        assert result.status == 0
        found = upload_records.read().for_file(DIGEST)
        assert found is not None
        assert (found.url, found.size, found.sha256) == (FILE_URL, len(CONTENT), DIGEST)
        assert found.origin == FileOrigin(str(rig.file), DIGEST)

    def test_the_text_says_so_and_stderr_still_holds_only_the_notice(self, rig: Rig) -> None:
        result = rig.upload("--file-url", FILE_URL)

        assert result.out.splitlines()[-1] == f"recorded  {FILE_URL}"
        assert result.err == NOTICE

    def test_the_document_gives_the_address_and_says_it_was_recorded(self, rig: Rig) -> None:
        document = json.loads(rig.upload("--file-url", FILE_URL, "--json").out)

        assert (document["file_url"], document["recorded"]) == (FILE_URL, True)

    def test_the_measured_length_of_a_video_goes_with_the_record(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), step=LONG_CLIP)

        rig.upload("--file-url", FILE_URL)

        assert upload_records.read().uploads[0].duration_s == 3.2

    def test_a_picture_has_no_length(self, tmp_path: Path, upload_records: UploadRecords) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), step=STILL, name="a.png")

        rig.upload("--file-url", FILE_URL)

        assert upload_records.read().uploads[0].duration_s is None

    def test_without_an_address_nothing_is_recorded_and_no_file_is_made(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        result = rig.upload()

        assert result.status == 0
        assert not upload_records.path.exists()
        assert "recorded" not in result.out

    def test_the_document_without_an_address_says_none_was_given(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200))

        document = json.loads(rig.upload("--json").out)

        assert (document["file_url"], document["recorded"]) == (None, False)

    def test_a_second_upload_of_the_same_file_is_the_one_a_plan_finds(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), FakeReply(200))

        rig.upload("--file-url", FILE_URL)
        rig.upload("--file-url", OTHER_FILE_URL)

        found = upload_records.read().for_file(DIGEST)
        assert found is not None
        assert found.url == OTHER_FILE_URL

    def test_the_same_bytes_in_two_places_are_found_by_their_hash(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        elsewhere = a_file(tmp_path / "other", name="same.mp4")
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), FakeReply(200))
        rig.upload("--file-url", FILE_URL)

        run(rig.command, str(elsewhere), "--url", FAL_URL, "--file-url", OTHER_FILE_URL)

        records = upload_records.read()
        assert len(records.uploads) == 2
        found = records.for_file(DIGEST)
        assert found is not None
        assert found.url == OTHER_FILE_URL

    def test_a_record_is_found_after_the_file_moves_because_its_bytes_are_the_key(
        self, rig: Rig, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        rig.upload("--file-url", FILE_URL)
        moved = tmp_path / "moved.mp4"
        rig.file.rename(moved)

        found = upload_records.read().for_file(hashlib.sha256(moved.read_bytes()).hexdigest())

        assert found is not None
        assert found.url == FILE_URL


class TestWhatThePreparationSaid:
    def test_a_tail_cut_by_prepare_is_recorded_as_that_tail(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        origin = TailOrigin("s02", 3.0, "a" * 64)
        upload_records.add_prepared(prepared(origin))

        rig.upload("--file-url", FILE_URL)

        records = upload_records.read()
        assert records.uploads[0].origin == origin
        found = records.for_tail("a" * 64, 3.0)
        assert found is not None
        assert found.url == FILE_URL
        assert records.for_file(DIGEST) is None

    def test_a_part_cut_by_prepare_is_recorded_as_that_part(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        origin = PartOrigin("voice", 0.5, 4.0, "a" * 64)
        upload_records.add_prepared(prepared(origin))

        rig.upload("--file-url", FILE_URL)

        records = upload_records.read()
        assert records.uploads[0].origin == origin
        found = records.for_part("a" * 64, 0.5, 4.0)
        assert found is not None
        assert found.url == FILE_URL
        assert records.for_file(DIGEST) is None
        assert records.for_tail("a" * 64, 4.0) is None

    def test_a_copy_made_without_metadata_is_recorded_for_the_file_it_was_made_from(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        origin = FileOrigin("/work/plates/photo.png", "b" * 64)
        upload_records.add_prepared(prepared(origin))

        rig.upload("--file-url", FILE_URL)

        found = upload_records.read().for_file("b" * 64)
        assert found is not None
        assert found.sha256 == DIGEST

    def test_a_preparation_of_other_bytes_is_not_mistaken_for_this_file(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        other = PreparedRecord(
            "c" * 64, 5, "/home/media/other.mp4", TailOrigin("s02", 3.0, "d" * 64)
        )
        upload_records.add_prepared(other)

        rig.upload("--file-url", FILE_URL)

        assert upload_records.read().uploads[0].origin == FileOrigin(str(rig.file), DIGEST)

    def test_every_source_the_bytes_were_made_from_gets_the_upload(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        first, second = TailOrigin("s02", 3.0, "a" * 64), FileOrigin("/work/photo.mp4", "e" * 64)
        upload_records.add_prepared(prepared(first))
        upload_records.add_prepared(prepared(second))

        rig.upload("--file-url", FILE_URL)

        rows = upload_records.read().uploads
        assert [(row.origin, row.url) for row in rows] == [(first, FILE_URL), (second, FILE_URL)]

    def test_a_part_and_a_slice_of_the_same_bytes_and_window_get_one_row(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(prepared(SliceOrigin("/work/voice.wav", 0.5, 4.0, "a" * 64)))
        newer = PartOrigin("voice", 0.5, 4.0, "a" * 64)
        upload_records.add_prepared(prepared(newer))

        rig.upload("--file-url", FILE_URL)

        assert [row.origin for row in upload_records.read().uploads] == [newer]

    def test_a_source_noted_twice_gets_one_row_with_the_newest_note(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        upload_records.add_prepared(prepared(FileOrigin("/work/one.mp4", "b" * 64)))
        newer = FileOrigin("/work/two.mp4", "b" * 64)
        upload_records.add_prepared(prepared(newer))

        rig.upload("--file-url", FILE_URL)

        assert [row.origin for row in upload_records.read().uploads] == [newer]


class TestAnAddressThatIsRefusedBeforeAnythingIsSent:
    @pytest.mark.parametrize(
        ("file_url", "reason"),
        [
            (f"{FILE_URL}?X-Goog-Signature={SECRET}", "no query or fragment"),
            (f"{FILE_URL}#{SECRET}", "no query or fragment"),
            (FAL_URL, "no query or fragment"),
            (FILE_URL.replace("https", "http"), "only https is allowed"),
            (f"https://evil.example/files/clip.mp4?sig={SECRET}", "is not one of fal's"),
            (f"https://user:{SECRET}@v3.fal.media/files/clip.mp4", "carries credentials"),
            ("https://v3.fal.media", "no query or fragment"),
        ],
        ids=[
            "query",
            "fragment",
            "the signed address",
            "http",
            "other host",
            "credentials",
            "no path",
        ],
    )
    def test_it_ends_with_status_3_and_the_signature_is_not_shown(
        self,
        rig: Rig,
        upload_records: UploadRecords,
        caplog: pytest.LogCaptureFixture,
        file_url: str,
        reason: str,
    ) -> None:
        caplog.set_level(logging.DEBUG)

        result = rig.upload("--file-url", file_url)

        assert result.status == 3
        assert reason in result.err
        assert (rig.transport.puts, rig.runner.calls) == ([], [])
        assert not upload_records.path.exists()
        shown = result.out + result.err + " ".join(r.getMessage() for r in caplog.records)
        assert SECRET not in shown

    def test_it_comes_before_the_file_is_looked_at(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200))
        rig.file.unlink()

        result = rig.upload("--file-url", "http://v3.fal.media/files/clip.mp4")

        assert result.status == 3


class TestRecordsThatCannotBeUsed:
    def test_records_that_cannot_be_read_stop_the_run_before_a_byte_is_sent(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        upload_records.path.mkdir(parents=True)

        result = rig.upload("--file-url", FILE_URL)

        assert result.status == 1
        assert result.err.startswith("falkit: cannot read the upload records ")
        assert (rig.transport.puts, rig.runner.calls) == ([], [])

    def test_a_damaged_line_does_not_stop_the_upload_and_is_kept_apart_from_the_new_row(
        self, rig: Rig, upload_records: UploadRecords
    ) -> None:
        upload_records.path.parent.mkdir(parents=True)
        upload_records.path.write_bytes(b"not json at all\n")

        result = rig.upload("--file-url", FILE_URL)

        assert result.status == 0
        records = upload_records.read()
        assert len(records.damaged) == 1
        assert [record.url for record in records.uploads] == [FILE_URL]

    def test_a_record_that_cannot_be_written_after_the_upload_is_status_1_with_the_public_address(
        self, tmp_path: Path, fal_home: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
    ) -> None:
        locked = UploadRecords(fal_home, clock=clock, lock=BrokenLock())
        rig = rig_for(tmp_path / "in", locked, FakeReply(200))
        caplog.set_level(logging.INFO)

        result = rig.upload("--file-url", FILE_URL)

        assert result.status == 1
        assert len(rig.transport.puts) == 1
        assert result.err.splitlines()[0] == NOTICE.rstrip("\n")
        assert result.err.splitlines()[1].startswith(
            "falkit: the file went up, but recording it failed: "
        )
        assert result.err.splitlines()[2] == f"falkit: its public address is {FILE_URL}"
        assert result.out.startswith(f"uploaded  {rig.file}\n")
        assert "recorded" not in result.out
        errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert [r.getMessage() for r in errors] == [
            "clip.mp4 went up but could not be recorded: "
            "the ledger lock x was held by another process for 5 s"
        ]

    def test_the_document_of_a_failed_record_says_so(
        self, tmp_path: Path, fal_home: Path, clock: FakeClock
    ) -> None:
        locked = UploadRecords(fal_home, clock=clock, lock=BrokenLock())
        rig = rig_for(tmp_path / "in", locked, FakeReply(200))

        result = rig.upload("--file-url", FILE_URL, "--json")

        document = json.loads(result.out)
        assert (result.status, document["file_url"], document["recorded"]) == (1, FILE_URL, False)


class TestAFileThatNamesAPlace:
    def test_it_is_refused_with_status_3_and_nothing_is_recorded(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), step=LOCATED)

        result = rig.upload("--file-url", FILE_URL)

        assert result.status == 3
        assert "carries a location (the tag location)" in result.err
        assert "--keep-metadata" in result.err
        assert PLACE not in result.err
        assert rig.transport.puts == []
        assert not upload_records.path.exists()

    def test_keep_metadata_sends_it_and_records_it(
        self, tmp_path: Path, upload_records: UploadRecords
    ) -> None:
        rig = rig_for(tmp_path / "in", upload_records, FakeReply(200), step=LOCATED)

        result = rig.upload("--file-url", FILE_URL, "--keep-metadata")

        assert result.status == 0
        assert len(rig.transport.puts) == 1
        assert upload_records.read().for_file(DIGEST) is not None

    def test_keep_metadata_changes_nothing_for_a_file_without_a_place(self, rig: Rig) -> None:
        assert rig.upload("--keep-metadata").status == 0


class TestWhatTheRecordsAreMadeOf:
    @pytest.mark.parametrize("scenario", ["success", "failed record", "refused address"])
    def test_the_signed_address_is_in_no_output_log_or_record(
        self,
        tmp_path: Path,
        upload_records: UploadRecords,
        fal_home: Path,
        clock: FakeClock,
        caplog: pytest.LogCaptureFixture,
        scenario: str,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        locked = UploadRecords(fal_home, clock=clock, lock=BrokenLock())
        rigs = {
            "success": lambda: rig_for(tmp_path / "in", upload_records, FakeReply(200)),
            "failed record": lambda: rig_for(tmp_path / "in", locked, FakeReply(200)),
            "refused address": lambda: rig_for(tmp_path / "in", upload_records),
        }
        file_urls = {"success": FILE_URL, "failed record": FILE_URL, "refused address": FAL_URL}

        result: Result = rigs[scenario]().upload("--file-url", file_urls[scenario])

        stored = upload_records.path.read_text() if upload_records.path.exists() else ""
        shown = result.out + result.err + " ".join(r.getMessage() for r in caplog.records)
        assert [s for s in (SECRET, "X-Signature") if s in shown + stored] == []


class TestTheRecordsAreMadeOnlyWhenNeeded:
    def test_a_run_without_an_address_never_asks_for_the_records(self, tmp_path: Path) -> None:
        asked: list[str] = []
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        def records() -> UploadRecords:
            asked.append("asked")
            raise AssertionError("the records were asked for")

        command = UploadCommand(lambda: uploader, records)
        path = a_file(tmp_path / "in")

        run(command, str(path), "--url", FAL_URL)

        assert asked == []

    def test_the_default_records_are_those_of_the_fal_media_home(self, fal_home: Path) -> None:
        assert UploadRecords.at_default_home().path == fal_home / "uploads.jsonl"

    def test_the_command_is_given_the_default_records_unless_it_is_told_otherwise(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)
        command = UploadCommand(lambda: uploader)
        path = a_file(tmp_path / "in")

        result = run(command, str(path), "--url", FAL_URL, "--file-url", FILE_URL)

        assert result.status == 0
        assert (fal_home / "uploads.jsonl").exists()

    def test_the_flag_needs_a_value(self, tmp_path: Path) -> None:
        path = a_file(tmp_path / "in")

        with pytest.raises(SystemExit) as caught:
            run(UploadCommand(), str(path), "--url", FAL_URL, "--file-url")

        assert caught.value.code == 2

    def test_an_empty_address_is_refused_like_any_other_that_is_not_one(self, rig: Rig) -> None:
        result = rig.upload("--file-url", "")

        assert result.status == 3
        assert (rig.transport.puts, rig.runner.calls) == ([], [])
