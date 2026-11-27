"""`falkit media prepare`: what a request's local forms need, and how the command says it."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE
from fal_media_check_docs import A_CLIP, A_SONG, ProbeByName, song_take
from fal_media_cli_docs import Makers, media_command, run_media
from fal_media_plan_docs import CLIP_FILE, PLATE_FORM, TAIL_FORM, clip_call, follow, shot
from fal_plan_cli_docs import Counting, PutRaw, PutRows, document_of
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    Call,
    MakeFile,
    plan,
    request,
    rows_of,
    shipped_models,
    write_plan,
)
from fal_prepare_docs import FakeMaker
from fal_upload_records_docs import FILE_URL, VIDEO_URL, an_upload, sha, upload_file
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.media_cli import MediaCommand
from falkit.media_files import sha256_of
from falkit.upload_records import FileOrigin, PartOrigin, SliceOrigin, TailOrigin, UploadRecords

FILM = "film/drama/export/r1"
IMAGE = "input/image_urls[0]"
SOUND = "input/target_audio_url"
SONG_SLICE = "@slice:song.wav:12.5:20.5"
CLIP_PART = "@part:clip:0.5:4"
NOT_FETCHED = (
    f'next: {"input/video_urls[0]"} holds "{TAIL_FORM}", '
    "but request clip has no fetched file yet: run falkit fetch for it\n"
)


@pytest.fixture
def ledgers(ledger: Ledger) -> Counting[Ledger]:
    return Counting(lambda: ledger)


@pytest.fixture
def records(upload_records: UploadRecords) -> Counting[UploadRecords]:
    return Counting(lambda: upload_records)


@pytest.fixture
def maker(fal_home: Path) -> FakeMaker:
    return FakeMaker(fal_home / "prepared")


@pytest.fixture
def makers(maker: FakeMaker) -> Makers:
    return Makers(maker)


@pytest.fixture
def command(
    ledgers: Counting[Ledger], records: Counting[UploadRecords], makers: Makers
) -> MediaCommand:
    return media_command(shipped_models, ledgers, records, makers)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """A plan of one clip that takes plate.png, with the picture lying next to the plan."""
    make_file("film/plate.png", b"the plate")
    return write_plan(make_file, plan(shot(PLATE_FORM)), "film/plan.json")


@pytest.fixture
def tails(make_file: MakeFile) -> Path:
    """A plan of a clip and a request that takes the last 3 s of it."""
    after = follow(TAIL_FORM, depends_on=["clip"])
    return write_plan(make_file, plan(request(), after), "tails/plan.json")


class TestPreparingAFile:
    def test_a_file_that_is_not_up_is_made_ready_and_the_exit_asks_to_come_back(
        self, command: MediaCommand, film: Path, maker: FakeMaker
    ) -> None:
        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_PENDING
        assert result.err == ""
        assert "request shot: 1 file(s) to upload\n" in result.out
        assert '\nstep 1    MCP upload_file: {"prepare_upload": true, ' in result.out
        assert "--url UPLOAD_URL --file-url FILE_URL\n" in result.out
        assert maker.files == [film.parent / "plate.png"]

    def test_the_files_of_a_plan_with_no_film_folder_are_made_in_prepared_beside_the_plan(
        self, command: MediaCommand, film: Path, makers: Makers
    ) -> None:
        run_media(command, "prepare", str(film), "--step", "shot")

        assert [folder for _, folder in makers.asked] == [film.parent / "prepared"]

    def test_the_document_says_the_same_in_data(self, command: MediaCommand, film: Path) -> None:
        result = run_media(command, "prepare", str(film), "--step", "shot", "--json")

        document = document_of(result)
        assert result.status == EXIT_PENDING
        assert (document["plan"], document["request"], document["ok"]) == (str(film), "shot", True)
        uploads = document["uploads"]
        assert isinstance(uploads, list)
        assert uploads[0]["upload_file"]["prepare_upload"] is True
        assert uploads[0]["uses"] == [{"request": "shot", "input": IMAGE, "form": PLATE_FORM}]

    def test_the_file_is_noted_in_the_records_with_the_file_it_was_made_from(
        self, command: MediaCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        run_media(command, "prepare", str(film), "--step", "shot")

        (noted,) = upload_records.read().prepared
        plate = film.parent / "plate.png"
        assert noted.origin == FileOrigin(str(plate), sha256_of(plate)[0])

    def test_a_run_again_notes_nothing_new(
        self, command: MediaCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        first = run_media(command, "prepare", str(film), "--step", "shot")
        again = run_media(command, "prepare", str(film), "--step", "shot")

        assert again == first
        assert len(upload_records.read().prepared) == 1

    def test_a_copy_of_an_uploaded_file_needs_nothing_either(
        self,
        command: MediaCommand,
        make_file: MakeFile,
        upload_records: UploadRecords,
        maker: FakeMaker,
    ) -> None:
        original = make_file("library/plate.png", b"the plate")
        upload_file(upload_records, original, FILE_URL)
        make_file("episode/plate.png", b"the plate")
        episode = write_plan(make_file, plan(shot(PLATE_FORM)), "episode/plan.json")

        result = run_media(command, "prepare", str(episode), "--step", "shot")

        assert result.status == EXIT_OK
        assert "every local file is already uploaded" in result.out
        assert maker.files == []

    def test_a_file_that_is_up_needs_nothing_and_the_command_is_done(
        self, command: MediaCommand, film: Path, upload_records: UploadRecords, maker: FakeMaker
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)

        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_OK
        assert result.out == (
            "request shot: every local file is already uploaded\n"
            "\n"
            f"recorded  @file:plate.png ({IMAGE}) is {FILE_URL}, "
            "uploaded 2026-10-24T12:00:00Z (under a minute ago)\n"
            f"then      falkit plan next {film}\n"
        )
        assert maker.files == []

    def test_a_file_changed_since_its_upload_is_made_ready_again(
        self, command: MediaCommand, film: Path, upload_records: UploadRecords, maker: FakeMaker
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        (film.parent / "plate.png").write_bytes(b"the plate, retouched")

        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_PENDING
        assert maker.files == [film.parent / "plate.png"]

    def test_a_plan_moved_with_its_files_finds_the_upload_and_prepares_nothing(
        self,
        command: MediaCommand,
        film: Path,
        make_file: MakeFile,
        upload_records: UploadRecords,
        maker: FakeMaker,
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        make_file("moved/plate.png", b"the plate")
        moved = write_plan(make_file, plan(shot(PLATE_FORM)), "moved/plan.json")

        result = run_media(command, "prepare", str(moved), "--step", "shot")

        assert (result.status, maker.files) == (EXIT_OK, [])

    def test_a_plan_moved_to_a_folder_with_other_files_prepares_the_files_beside_it(
        self, command: MediaCommand, make_file: MakeFile, maker: FakeMaker
    ) -> None:
        make_file("film/plate.png", b"the plate")
        make_file("moved/plate.png", b"another plate")
        moved = write_plan(make_file, plan(shot(PLATE_FORM)), "moved/plan.json")

        run_media(command, "prepare", str(moved), "--step", "shot")

        assert maker.files == [moved.parent / "plate.png"]

    def test_one_file_under_two_paths_is_one_upload_for_both_places(
        self, command: MediaCommand, make_file: MakeFile, maker: FakeMaker
    ) -> None:
        make_file("film/plate.png", b"the plate")
        make_file("film/copy/plate.png", b"the plate")
        both = write_plan(
            make_file, plan(shot(PLATE_FORM, "@file:copy/plate.png")), "film/plan.json"
        )

        result = run_media(command, "prepare", str(both), "--step", "shot", "--json")

        uploads = document_of(result)["uploads"]
        assert isinstance(uploads, list)
        assert len(uploads) == 1
        assert [use["input"] for use in uploads[0]["uses"]] == [IMAGE, "input/image_urls[1]"]
        assert len(maker.files) == 2


class TestPreparingATail:
    def test_the_tail_of_a_fetched_request_is_cut_for_its_seconds(
        self, command: MediaCommand, tails: Path, maker: FakeMaker, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(clip_call()))

        result = run_media(command, "prepare", str(tails), "--step", "next")

        assert result.status == EXIT_PENDING
        assert maker.tails == [(CLIP_FILE, "clip", 3.0)]
        assert "for @tail:clip:3 (input/video_urls[0])" in result.out

    def test_a_request_that_was_not_fetched_has_no_file_to_cut(
        self, command: MediaCommand, tails: Path, maker: FakeMaker
    ) -> None:
        result = run_media(command, "prepare", str(tails), "--step", "next")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err == f"{tails}: 1 problem(s) in the media of request next\n  {NOT_FETCHED}"
        assert maker.tails == []

    def test_a_request_whose_result_still_waits_for_a_fetch_has_no_file_either(
        self, command: MediaCommand, tails: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("t1", CLIP, CLIP_A1, state="completed")))

        result = run_media(command, "prepare", str(tails), "--step", "next")

        assert result.status == EXIT_FAILED
        assert NOT_FETCHED in result.err

    def test_a_tail_that_is_up_needs_nothing(
        self, command: MediaCommand, tails: Path, put_rows: PutRows, upload_records: UploadRecords
    ) -> None:
        put_rows(*rows_of(clip_call()))
        upload_records.add_upload(an_upload(TailOrigin("clip", 3.0, CLIP_FILE.sha256), VIDEO_URL))

        result = run_media(command, "prepare", str(tails), "--step", "next")

        assert (result.status, VIDEO_URL in result.out) == (EXIT_OK, True)

    def test_a_retake_of_the_request_needs_a_new_tail(
        self,
        command: MediaCommand,
        tails: Path,
        put_rows: PutRows,
        upload_records: UploadRecords,
        maker: FakeMaker,
    ) -> None:
        put_rows(*rows_of(clip_call()))
        upload_records.add_upload(
            an_upload(TailOrigin("clip", 3.0, sha("the first take")), VIDEO_URL)
        )

        result = run_media(command, "prepare", str(tails), "--step", "next")

        assert (result.status, len(maker.tails)) == (EXIT_PENDING, 1)


@pytest.fixture
def songs(
    ledgers: Counting[Ledger], records: Counting[UploadRecords], makers: Makers
) -> MediaCommand:
    """The command on a folder where song.wav lasts 200 s."""
    probes = ProbeByName({"song.wav": A_SONG})
    return media_command(shipped_models, ledgers, records, makers, runner=lambda: probes)


def take_plan(make_file: MakeFile, slice_text: str = SONG_SLICE) -> Path:
    """A plan of one H3 Max take that pins its soundtrack with a slice of song.wav."""
    make_file("film/song.wav", b"the bytes of a song")
    return write_plan(make_file, plan(song_take(slice_text)), "film/plan.json")


class TestPreparingASlice:
    def test_a_slice_is_cut_and_the_exit_asks_to_come_back(
        self, songs: MediaCommand, make_file: MakeFile, maker: FakeMaker
    ) -> None:
        film = take_plan(make_file)

        result = run_media(songs, "prepare", str(film), "--step", "take")

        assert result.status == EXIT_PENDING
        assert result.err == ""
        assert "request take: 1 file(s) to upload\n" in result.out
        assert maker.slices == [(film.parent / "song.wav", 12.5, 20.5)]
        assert maker.files == []

    def test_the_document_names_the_form_and_the_place_that_the_upload_serves(
        self, songs: MediaCommand, make_file: MakeFile
    ) -> None:
        film = take_plan(make_file)

        result = run_media(songs, "prepare", str(film), "--step", "take", "--json")

        document = document_of(result)
        uploads = document["uploads"]
        assert isinstance(uploads, list)
        assert uploads[0]["uses"] == [{"request": "take", "input": SOUND, "form": SONG_SLICE}]

    def test_the_slice_is_noted_in_the_records_with_the_song_and_the_window(
        self, songs: MediaCommand, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        film = take_plan(make_file)

        run_media(songs, "prepare", str(film), "--step", "take")

        (noted,) = upload_records.read().prepared
        song = film.parent / "song.wav"
        assert noted.origin == SliceOrigin(str(song), 12.5, 20.5, sha256_of(song)[0])

    def test_a_run_again_notes_nothing_new(
        self, songs: MediaCommand, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        film = take_plan(make_file)

        first = run_media(songs, "prepare", str(film), "--step", "take")
        again = run_media(songs, "prepare", str(film), "--step", "take")

        assert again == first
        assert len(upload_records.read().prepared) == 1

    def test_a_slice_that_ends_past_the_song_is_told_before_anything_is_made(
        self, songs: MediaCommand, make_file: MakeFile, makers: Makers
    ) -> None:
        film = take_plan(make_file, "@slice:song.wav:190:250")

        result = run_media(songs, "prepare", str(film), "--step", "take")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err == (
            f"{film}: 1 problem(s) in the media of request take\n"
            f'  take: {SOUND} holds "@slice:song.wav:190:250", but the slice ends at 250 s '
            f"and {film.parent / 'song.wav'} lasts only 200.00 s\n"
        )
        assert makers.asked == []

    def test_a_slice_under_two_seconds_for_the_soundtrack_of_h3_is_told_first(
        self, songs: MediaCommand, make_file: MakeFile, makers: Makers
    ) -> None:
        film = take_plan(make_file, "@slice:song.wav:12:13.5")

        result = run_media(songs, "prepare", str(film), "--step", "take")

        assert result.status == EXIT_FAILED
        assert "takes a target_audio_url of at least 2 s, and this slice lasts 1.5 s" in result.err
        assert makers.asked == []

    def test_a_slice_cut_before_is_up_when_its_upload_is_recorded(
        self, songs: MediaCommand, make_file: MakeFile, upload_records: UploadRecords
    ) -> None:
        film = take_plan(make_file)
        song = film.parent / "song.wav"
        origin = SliceOrigin(str(song), 12.5, 20.5, sha256_of(song)[0])
        upload_records.add_upload(an_upload(origin, FILE_URL, "a slice"))

        result = run_media(songs, "prepare", str(film), "--step", "take")

        assert result.status == EXIT_OK
        assert FILE_URL in result.out

    def test_the_same_window_of_an_edited_song_is_cut_again(
        self,
        songs: MediaCommand,
        make_file: MakeFile,
        maker: FakeMaker,
        upload_records: UploadRecords,
    ) -> None:
        film = take_plan(make_file)
        song = film.parent / "song.wav"
        upload_records.add_upload(
            an_upload(SliceOrigin(str(song), 12.5, 20.5, sha("an older cut")), FILE_URL, "old")
        )

        result = run_media(songs, "prepare", str(film), "--step", "take")

        assert result.status == EXIT_PENDING
        assert len(maker.slices) == 1


@pytest.fixture
def parts(make_file: MakeFile) -> Path:
    """A plan of a clip and an H3 Max take whose soundtrack is a part of the clip's sound."""
    step = {**song_take(CLIP_PART), "depends_on": ["clip"]}
    return write_plan(make_file, plan(request(), step), "parts/plan.json")


class TestPreparingAPart:
    def test_the_part_of_a_fetched_request_is_cut_for_its_window(
        self, command: MediaCommand, parts: Path, maker: FakeMaker, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(clip_call()))

        result = run_media(command, "prepare", str(parts), "--step", "take")

        assert result.status == EXIT_PENDING
        assert result.err == ""
        assert maker.parts == [(CLIP_FILE, "clip", 0.5, 4.0)]
        assert f"for {CLIP_PART} ({SOUND})" in result.out

    def test_the_document_names_the_form_and_the_place_that_the_upload_serves(
        self, command: MediaCommand, parts: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(clip_call()))

        result = run_media(command, "prepare", str(parts), "--step", "take", "--json")

        uploads = document_of(result)["uploads"]
        assert isinstance(uploads, list)
        assert uploads[0]["uses"] == [{"request": "take", "input": SOUND, "form": CLIP_PART}]

    def test_the_part_is_noted_in_the_records_with_the_request_and_the_window(
        self, command: MediaCommand, parts: Path, put_rows: PutRows, upload_records: UploadRecords
    ) -> None:
        put_rows(*rows_of(clip_call()))

        run_media(command, "prepare", str(parts), "--step", "take")

        (noted,) = upload_records.read().prepared
        assert noted.origin == PartOrigin("clip", 0.5, 4.0, CLIP_FILE.sha256)

    def test_a_request_that_was_not_fetched_has_no_file_to_cut(
        self, command: MediaCommand, parts: Path, maker: FakeMaker
    ) -> None:
        result = run_media(command, "prepare", str(parts), "--step", "take")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err == (
            f"{parts}: 1 problem(s) in the media of request take\n"
            f'  take: {SOUND} holds "{CLIP_PART}", '
            "but request clip has no fetched file yet: run falkit fetch for it\n"
        )
        assert maker.parts == []

    def test_a_part_that_is_up_needs_nothing(
        self, command: MediaCommand, parts: Path, put_rows: PutRows, upload_records: UploadRecords
    ) -> None:
        put_rows(*rows_of(clip_call()))
        origin = PartOrigin("clip", 0.5, 4.0, CLIP_FILE.sha256)
        upload_records.add_upload(an_upload(origin, FILE_URL, "a part"))

        result = run_media(command, "prepare", str(parts), "--step", "take")

        assert (result.status, FILE_URL in result.out) == (EXIT_OK, True)

    def test_a_retake_of_the_request_needs_a_new_part(
        self,
        command: MediaCommand,
        parts: Path,
        put_rows: PutRows,
        upload_records: UploadRecords,
        maker: FakeMaker,
    ) -> None:
        put_rows(*rows_of(clip_call()))
        upload_records.add_upload(
            an_upload(PartOrigin("clip", 0.5, 4.0, sha("the first take")), FILE_URL, "old")
        )

        result = run_media(command, "prepare", str(parts), "--step", "take")

        assert (result.status, len(maker.parts)) == (EXIT_PENDING, 1)

    def test_a_part_under_two_seconds_for_the_soundtrack_of_h3_is_told_first(
        self, command: MediaCommand, make_file: MakeFile, put_rows: PutRows, makers: Makers
    ) -> None:
        short = {**song_take("@part:clip:1:2.5"), "depends_on": ["clip"]}
        plan_file = write_plan(make_file, plan(request(), short), "short/plan.json")
        put_rows(*rows_of(clip_call()))

        result = run_media(command, "prepare", str(plan_file), "--step", "take")

        assert result.status == EXIT_FAILED
        assert "takes a target_audio_url of at least 2 s, and this part lasts 1.5 s" in result.err
        assert makers.asked == []


class TestWhatStopsTheCommand:
    def test_a_request_the_plan_does_not_have_is_a_usage_error_that_lists_the_requests(
        self, command: MediaCommand, tails: Path
    ) -> None:
        result = run_media(command, "prepare", str(tails), "--step", "nothing")

        assert result.status == EXIT_USAGE
        assert (
            result.err == "falkit: the plan has no request 'nothing'; its requests are clip, next\n"
        )

    def test_a_request_without_local_media_has_nothing_to_prepare_and_opens_nothing(
        self,
        command: MediaCommand,
        tails: Path,
        ledgers: Counting[Ledger],
        records: Counting[UploadRecords],
        makers: Makers,
    ) -> None:
        result = run_media(command, "prepare", str(tails), "--step", "clip")

        assert result.status == EXIT_OK
        assert result.out == "request clip names no local media, so there is nothing to prepare\n"
        assert (ledgers.calls, records.calls, makers.asked) == (0, 0, [])

    def test_a_missing_plan_is_a_usage_error_and_opens_nothing(
        self, command: MediaCommand, tmp_path: Path, ledgers: Counting[Ledger]
    ) -> None:
        result = run_media(command, "prepare", str(tmp_path / "gone.json"), "--step", "shot")

        assert result.status == EXIT_USAGE
        assert ledgers.calls == 0

    def test_a_plan_with_a_problem_of_its_own_stops_every_request(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers
    ) -> None:
        make_file("film/plate.png", b"the plate")
        broken = write_plan(
            make_file,
            plan(shot(PLATE_FORM), request(id="odd", endpoint="fal-ai/unknown")),
            "film/plan.json",
        )

        result = run_media(command, "prepare", str(broken), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err.startswith(f"{broken}: 1 problem(s), 1 note(s)\n  odd: ")
        assert makers.asked == []

    def test_the_document_of_a_plan_with_a_problem_has_the_same_shape(
        self, command: MediaCommand, make_file: MakeFile
    ) -> None:
        broken = write_plan(make_file, plan(request(endpoint="fal-ai/unknown")), "film/plan.json")

        result = run_media(command, "prepare", str(broken), "--step", "clip", "--json")

        document = document_of(result)
        assert result.status == EXIT_FAILED
        assert (document["ok"], document["uploads"], document["recorded"]) == (False, [], [])
        assert len(document["problems"]) == 1  # type: ignore[arg-type]

    def test_a_missing_file_is_told_with_its_place_and_nothing_is_made(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers, ledgers: Counting[Ledger]
    ) -> None:
        gone = write_plan(make_file, plan(shot("@file:gone.png")), "film/plan.json")
        absent = gone.parent / "gone.png"

        result = run_media(command, "prepare", str(gone), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err == (
            f"{gone}: 1 problem(s) in the media of request shot\n"
            f'  shot: {IMAGE} holds "@file:gone.png", but {absent} does not exist\n'
        )
        assert (makers.asked, ledgers.calls) == ([], 0)

    def test_a_file_of_the_wrong_kind_is_told_before_anything_is_made(
        self,
        film: Path,
        ledgers: Counting[Ledger],
        records: Counting[UploadRecords],
        makers: Makers,
    ) -> None:
        clips = media_command(
            shipped_models,
            ledgers,
            records,
            makers,
            runner=lambda: ProbeByName({"plate.png": A_CLIP}),
        )

        result = run_media(clips, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert "is a video, and image_urls takes a picture" in result.err
        assert makers.asked == []

    def test_a_tail_in_a_field_that_takes_pictures_is_told_before_anything_is_made(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers
    ) -> None:
        wrong = write_plan(make_file, plan(request(), shot(TAIL_FORM)), "film/plan.json")

        result = run_media(command, "prepare", str(wrong), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert "a tail is a video, and image_urls takes a picture" in result.err
        assert makers.asked == []

    def test_a_file_that_cannot_be_made_is_a_problem_and_the_others_still_are(
        self, ledgers: Counting[Ledger], records: Counting[UploadRecords], make_file: MakeFile
    ) -> None:
        make_file("film/plate.png", b"the plate")
        make_file("film/bad.png", b"a plate that fails")
        both = write_plan(make_file, plan(shot("@file:bad.png", PLATE_FORM)), "film/plan.json")
        failing = FakeMaker(both.parent / "prepared", {"bad.png": "ffmpeg failed: boom"})
        command = media_command(shipped_models, ledgers, records, Makers(failing))

        result = run_media(command, "prepare", str(both), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert "request shot: 1 file(s) to upload\n" in result.out
        assert result.err == (
            f"{both}: 1 problem(s) in the media of request shot\n"
            f'  shot: {IMAGE} holds "@file:bad.png", but ffmpeg failed: boom\n'
        )

    def test_the_step_is_required(self, command: MediaCommand, film: Path) -> None:
        with pytest.raises(SystemExit) as stop:
            run_media(command, "prepare", str(film))

        assert stop.value.code == EXIT_USAGE


def in_a_film(make_file: MakeFile, plate: bytes = b"the plate", **changes: object) -> Path:
    """A 0.2 plan kept in drama/export/r1 of a film, with a picture next to it."""
    make_file(f"{FILM}/plate.png", plate)
    document = plan(shot(PLATE_FORM), contract_version="0.2.0", **changes)
    return write_plan(make_file, document, f"{FILM}/plan.json")


class TestWhereThePreparedFilesGo:
    def test_a_plan_with_a_film_folder_gets_its_files_in_media_prepared_of_the_film(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers, tmp_path: Path
    ) -> None:
        kept = in_a_film(make_file, film_folder="../../..")

        run_media(command, "prepare", str(kept), "--step", "shot")

        assert [folder for _, folder in makers.asked] == [tmp_path / "film" / "media" / "prepared"]

    def test_a_film_folder_beside_the_plan_is_read_from_the_folder_of_the_plan(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers, tmp_path: Path
    ) -> None:
        kept = in_a_film(make_file, film_folder=".")

        run_media(command, "prepare", str(kept), "--step", "shot")

        expected = tmp_path / FILM / "media" / "prepared"
        assert [folder for _, folder in makers.asked] == [expected]

    def test_an_absolute_film_folder_is_taken_as_it_stands(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere" / "MyFilm"
        kept = in_a_film(make_file, film_folder=str(elsewhere))

        run_media(command, "prepare", str(kept), "--step", "shot")

        assert [folder for _, folder in makers.asked] == [elsewhere / "media" / "prepared"]

    def test_the_folder_does_not_depend_on_where_the_command_runs(
        self,
        command: MediaCommand,
        make_file: MakeFile,
        makers: Makers,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        kept = in_a_film(make_file, film_folder="../../..")
        monkeypatch.chdir(tmp_path)

        run_media(command, "prepare", str(kept), "--step", "shot")

        assert [folder for _, folder in makers.asked] == [tmp_path / "film" / "media" / "prepared"]

    def test_a_file_that_went_up_for_one_film_is_not_made_again_for_another(
        self,
        command: MediaCommand,
        make_file: MakeFile,
        upload_records: UploadRecords,
        maker: FakeMaker,
        tmp_path: Path,
    ) -> None:
        first = in_a_film(make_file, film_folder="../../..")
        upload_file(upload_records, first.parent / "plate.png", FILE_URL)
        make_file("other/drama/plate.png", b"the plate")
        second = write_plan(
            make_file,
            plan(shot(PLATE_FORM), contract_version="0.2.0", film_folder=".."),
            "other/drama/plan.json",
        )

        result = run_media(command, "prepare", str(second), "--step", "shot")

        assert (result.status, maker.files) == (EXIT_OK, [])

    def test_a_plan_that_leaves_the_film_with_an_out_is_stopped_before_anything_is_made(
        self, command: MediaCommand, make_file: MakeFile, makers: Makers
    ) -> None:
        make_file(f"{FILM}/plate.png", b"the plate")
        leaving = write_plan(
            make_file,
            plan(
                {**shot(PLATE_FORM), "out": "../escape"},
                contract_version="0.2.0",
                film_folder="../../..",
            ),
            f"{FILM}/plan.json",
        )

        result = run_media(command, "prepare", str(leaving), "--step", "shot")

        assert result.status == EXIT_FAILED
        assert makers.asked == []


class TestDamagedRecords:
    def test_a_line_that_cannot_be_read_is_warned_about_and_the_exit_is_kept(
        self, command: MediaCommand, film: Path, upload_records: UploadRecords
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        with upload_records.path.open("ab") as handle:
            handle.write(b"this is not a row\n")

        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_OK
        assert result.err == (
            "falkit: warning: the upload records have a line that could not be read; "
            "a file on it looks not uploaded, and uploading it again "
            "gives its request a new input\n"
        )


class TestDamagedLedger:
    @pytest.mark.parametrize(
        ("damage", "told"),
        [
            (GARBAGE, "1 damaged line(s)"),
            (CUT_OFF, "a cut-off last row"),
        ],
    )
    def test_a_ledger_that_cannot_be_read_whole_is_warned_about_and_the_exit_is_kept(
        self,
        command: MediaCommand,
        film: Path,
        upload_records: UploadRecords,
        put_raw: PutRaw,
        damage: bytes,
        told: str,
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png", FILE_URL)
        put_raw(damage)

        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert result.status == EXIT_OK
        assert result.err == (
            f"falkit: warning: the ledger has {told}; falkit may not know every call\n"
        )


class TestNothingSecretIsShown:
    def test_a_key_in_the_environment_reaches_neither_the_output_nor_the_logs(
        self,
        command: MediaCommand,
        film: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "sk-secret-0123456789")
        caplog.set_level(logging.DEBUG)

        result = run_media(command, "prepare", str(film), "--step", "shot")

        assert "sk-secret" not in result.out + result.err + caplog.text
        assert "https://" not in result.out
