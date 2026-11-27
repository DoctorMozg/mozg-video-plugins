"""The preparer: the files a request's local forms need, made once and noted in the records."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, BrokenLock, FakeClock
from fal_media_check_docs import H3_TEXT, song_take
from fal_media_plan_docs import CLIP_FILE, PLATE_FORM, TAIL_FORM, Uploads, clip_call, follow, shot
from fal_plan_docs import Call, MakeFile, plan_of, request, status_for
from fal_prepare_docs import FakeMaker
from fal_upload_records_docs import FILE_URL, an_upload, sha
from falkit.media_files import sha256_of
from falkit.media_links import NO_FOLDER
from falkit.media_prepare import FormUse, MediaPreparer, Preparation, RecordedUse
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus
from falkit.upload_records import (
    FileOrigin,
    FrameOrigin,
    PartOrigin,
    SliceOrigin,
    TailOrigin,
    UploadRecords,
)

IMAGE = "input/image_urls[0]"
SECOND_IMAGE = "input/image_urls[1]"
VIDEO = "input/video_urls[0]"
PLATE_USE = FormUse("shot", IMAGE, PLATE_FORM)
TAIL_USE = FormUse("next", VIDEO, TAIL_FORM)
GONE = "@file:gone.png"
SONG_SLICE = "@slice:song.wav:12.5:20.5"
CLIP_PART = "@part:clip:0.5:4"
SOUND = "input/target_audio_url"
CLIP_FRAME = "@frame:clip:2.5"
FRAME_USE = FormUse("shot", IMAGE, CLIP_FRAME)
NO_CLIP_FILE_FOR_PART = (
    f'take: {SOUND} holds "{CLIP_PART}", but request clip has no fetched file yet: '
    "run falkit fetch for it"
)
NO_CLIP_FILE = (
    f'next: {VIDEO} holds "{TAIL_FORM}", but request clip has no fetched file yet: '
    "run falkit fetch for it"
)


def status_with(
    document: Plan,
    folder: Path | None,
    *calls: Call,
    known: Mapping[str, str] | None = None,
) -> PlanStatus:
    """The plan, as if it was read from a file in `folder`, against these calls and uploads."""
    return status_for(replace(document, folder=folder), *calls, media=Uploads(known or {}))


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """The folder of a plan, with the picture it names lying in it."""
    return make_file("film/plate.png", b"the plate").parent


@pytest.fixture
def maker(fal_home: Path) -> FakeMaker:
    gone = {"gone.png": "gone.png does not exist", "gone.wav": "gone.wav does not exist"}
    return FakeMaker(fal_home / "prepared", gone)


@pytest.fixture
def song(make_file: MakeFile) -> Path:
    """The folder of a plan, with the song it slices lying in it."""
    return make_file("film/song.wav", b"the bytes of a song").parent


@pytest.fixture
def preparer(maker: FakeMaker, upload_records: UploadRecords) -> MediaPreparer:
    return MediaPreparer(maker, upload_records)


class TestARequestThatNeedsNothing:
    def test_a_request_without_local_forms_has_nothing_to_do(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request()), None)

        assert preparer.prepare(status, "clip") == Preparation("clip")
        assert (maker.tails, maker.files) == ([], [])

    def test_a_form_with_a_recorded_upload_is_noted_with_its_address_and_nothing_is_made(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path
    ) -> None:
        status = status_with(plan_of(shot(PLATE_FORM)), film, known={PLATE_FORM: FILE_URL})

        result = preparer.prepare(status, "shot")

        assert result == Preparation("shot", recorded=(RecordedUse(PLATE_USE, FILE_URL),))
        assert maker.files == []

    def test_a_recorded_upload_carries_when_it_went_up_and_its_age_on_the_records_clock(
        self,
        preparer: MediaPreparer,
        film: Path,
        upload_records: UploadRecords,
        clock: FakeClock,
    ) -> None:
        upload_records.add_upload(an_upload(url=FILE_URL))
        clock.now = NOON + 3 * 3600
        status = status_with(plan_of(shot(PLATE_FORM)), film, known={PLATE_FORM: FILE_URL})

        result = preparer.prepare(status, "shot")

        assert result.recorded == (RecordedUse(PLATE_USE, FILE_URL, NOON, 3 * 3600.0),)


class TestMakingTheFilesOfForms:
    def test_a_file_is_cleaned_from_the_folder_of_the_plan(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path
    ) -> None:
        result = preparer.prepare(status_with(plan_of(shot(PLATE_FORM)), film), "shot")

        assert maker.files == [film / "plate.png"]
        assert result.problems == ()
        assert [upload.uses for upload in result.pending] == [(PLATE_USE,)]

    def test_a_path_that_is_absolute_is_cleaned_where_it_lies(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path, tmp_path: Path
    ) -> None:
        other = tmp_path / "elsewhere"
        other.mkdir()
        (other / "plate.png").write_bytes(b"another plate")
        status = status_with(plan_of(shot(f"@file:{other}/plate.png")), film)

        preparer.prepare(status, "shot")

        assert maker.files == [other / "plate.png"]

    def test_the_same_plan_moved_to_another_folder_cleans_the_files_beside_it(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path, make_file: MakeFile
    ) -> None:
        moved = make_file("moved/plate.png", b"the plate").parent
        document = plan_of(shot(PLATE_FORM))

        preparer.prepare(status_with(document, film), "shot")
        preparer.prepare(status_with(document, moved), "shot")

        assert maker.files == [film / "plate.png", moved / "plate.png"]

    def test_a_tail_is_cut_from_the_fetched_file_of_the_request_it_names(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), follow(TAIL_FORM)), None, clip_call())

        result = preparer.prepare(status, "next")

        assert maker.tails == [(CLIP_FILE, "clip", 3.0)]
        assert [upload.uses for upload in result.pending] == [(TAIL_USE,)]

    def test_every_file_made_is_noted_in_the_records_with_what_it_was_made_from(
        self, preparer: MediaPreparer, film: Path, upload_records: UploadRecords
    ) -> None:
        document = plan_of(request(), shot(PLATE_FORM), follow(TAIL_FORM))
        status = status_with(document, film, clip_call())

        plate = preparer.prepare(status, "shot").pending[0].media.record
        tail = preparer.prepare(status, "next").pending[0].media.record

        records = upload_records.read()
        digest = sha256_of(film / "plate.png")[0]
        assert records.origins_of(plate.sha256) == (FileOrigin(str(film / "plate.png"), digest),)
        assert records.origins_of(tail.sha256) == (TailOrigin("clip", 3.0, CLIP_FILE.sha256),)

    def test_a_run_again_notes_nothing_new(
        self, preparer: MediaPreparer, film: Path, upload_records: UploadRecords
    ) -> None:
        status = status_with(plan_of(shot(PLATE_FORM)), film)

        preparer.prepare(status, "shot")
        preparer.prepare(status, "shot")

        assert len(upload_records.read().prepared) == 1


class TestSeveralFormsOfOneRequest:
    def test_a_form_written_twice_is_made_once_and_stands_for_both_places(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path
    ) -> None:
        status = status_with(plan_of(shot(PLATE_FORM, PLATE_FORM)), film)

        result = preparer.prepare(status, "shot")

        assert len(maker.files) == 1
        assert [upload.uses for upload in result.pending] == [
            (PLATE_USE, FormUse("shot", SECOND_IMAGE, PLATE_FORM))
        ]

    def test_one_file_under_two_paths_is_two_forms_and_one_upload(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path, make_file: MakeFile
    ) -> None:
        make_file("film/copy/plate.png", b"the plate")
        copy = "@file:copy/plate.png"
        status = status_with(plan_of(shot(PLATE_FORM, copy)), film)

        result = preparer.prepare(status, "shot")

        assert len(maker.files) == 2
        assert [upload.uses for upload in result.pending] == [
            (PLATE_USE, FormUse("shot", SECOND_IMAGE, copy))
        ]

    def test_two_files_with_other_bytes_are_two_uploads_in_the_order_of_the_input(
        self, preparer: MediaPreparer, film: Path, make_file: MakeFile
    ) -> None:
        make_file("film/other.png", b"another plate")
        status = status_with(plan_of(shot("@file:other.png", PLATE_FORM)), film)

        result = preparer.prepare(status, "shot")

        assert [upload.media.path.name[:5] for upload in result.pending] == ["file-", "file-"]
        assert [upload.uses[0].text for upload in result.pending] == ["@file:other.png", PLATE_FORM]

    def test_what_is_up_and_what_is_not_are_told_apart(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path, make_file: MakeFile
    ) -> None:
        make_file("film/other.png", b"another plate")
        status = status_with(
            plan_of(shot(PLATE_FORM, "@file:other.png")), film, known={PLATE_FORM: FILE_URL}
        )

        result = preparer.prepare(status, "shot")

        assert [use.use.text for use in result.recorded] == [PLATE_FORM]
        assert [upload.uses[0].text for upload in result.pending] == ["@file:other.png"]
        assert maker.files == [film / "other.png"]


class TestMakingSlices:
    def test_a_slice_is_cut_from_the_song_in_the_folder_of_the_plan(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        result = preparer.prepare(status_with(plan_of(song_take(SONG_SLICE)), song), "take")

        assert maker.slices == [(song / "song.wav", 12.5, 20.5)]
        assert maker.files == []
        assert result.problems == ()
        assert [upload.uses for upload in result.pending] == [(FormUse("take", SOUND, SONG_SLICE),)]

    def test_a_song_with_an_absolute_path_is_cut_where_it_lies(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path, tmp_path: Path
    ) -> None:
        status = status_with(plan_of(song_take(f"@slice:{song}/song.wav:1:3")), None)

        preparer.prepare(status, "take")

        assert maker.slices == [(song / "song.wav", 1.0, 3.0)]

    def test_the_slice_is_noted_in_the_records_with_the_song_and_the_window(
        self, preparer: MediaPreparer, song: Path, upload_records: UploadRecords
    ) -> None:
        status = status_with(plan_of(song_take(SONG_SLICE)), song)

        made = preparer.prepare(status, "take").pending[0].media.record

        digest = sha256_of(song / "song.wav")[0]
        assert upload_records.read().origins_of(made.sha256) == (
            SliceOrigin(str(song / "song.wav"), 12.5, 20.5, digest),
        )

    def test_a_slice_that_went_up_is_not_cut_again(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        status = status_with(plan_of(song_take(SONG_SLICE)), song, known={SONG_SLICE: FILE_URL})

        result = preparer.prepare(status, "take")

        assert result.recorded == (RecordedUse(FormUse("take", SOUND, SONG_SLICE), FILE_URL),)
        assert maker.slices == []

    def test_a_slice_written_twice_is_cut_once_and_stands_for_both_places(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        status = status_with(plan_of(song_take([SONG_SLICE, SONG_SLICE])), song)

        result = preparer.prepare(status, "take")

        assert len(maker.slices) == 1
        assert [upload.uses for upload in result.pending] == [
            (FormUse("take", f"{SOUND}[0]", SONG_SLICE), FormUse("take", f"{SOUND}[1]", SONG_SLICE))
        ]

    def test_two_windows_of_one_song_are_two_uploads(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        status = status_with(plan_of(song_take([SONG_SLICE, "@slice:song.wav:30:40"])), song)

        result = preparer.prepare(status, "take")

        assert [(window[1], window[2]) for window in maker.slices] == [(12.5, 20.5), (30.0, 40.0)]
        assert len(result.pending) == 2

    def test_one_window_of_a_copy_of_the_song_is_two_forms_and_one_upload(
        self, preparer: MediaPreparer, song: Path, make_file: MakeFile
    ) -> None:
        make_file("film/copy/song.wav", b"the bytes of a song")
        status = status_with(
            plan_of(song_take([SONG_SLICE, "@slice:copy/song.wav:12.5:20.5"])), song
        )

        result = preparer.prepare(status, "take")

        assert len(result.pending) == 1
        assert len(result.pending[0].uses) == 2

    def test_the_whole_song_and_a_slice_of_it_are_two_uploads(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        step = request(
            id="take",
            endpoint=H3_TEXT,
            input={"duration": 5, "target_audio_url": SONG_SLICE, "file_url": "@file:song.wav"},
        )

        result = preparer.prepare(status_with(plan_of(step), song), "take")

        assert (maker.files, len(maker.slices)) == ([song / "song.wav"], 1)
        assert len(result.pending) == 2

    def test_a_song_that_cannot_be_sliced_is_a_problem_with_its_place(
        self, preparer: MediaPreparer, song: Path
    ) -> None:
        status = status_with(plan_of(song_take("@slice:gone.wav:1:3")), song)

        result = preparer.prepare(status, "take")

        assert result.problems == (
            f'take: {SOUND} holds "@slice:gone.wav:1:3", but gone.wav does not exist',
        )
        assert result.pending == ()

    def test_a_relative_path_of_a_plan_that_has_no_folder_is_a_problem(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        result = preparer.prepare(status_with(plan_of(song_take(SONG_SLICE)), None), "take")

        assert result.problems == (f'take: {SOUND} holds "{SONG_SLICE}", but {NO_FOLDER}',)
        assert maker.slices == []

    def test_a_slice_that_breaks_the_grammar_is_a_problem_in_its_own_words(
        self, preparer: MediaPreparer, maker: FakeMaker, song: Path
    ) -> None:
        result = preparer.prepare(
            status_with(plan_of(song_take("@slice:song.wav:9:3")), song), "take"
        )

        assert result.problems == (
            f'take: {SOUND} holds "@slice:song.wav:9:3", which ends at or before its start: '
            "<to> must be after <from>",
        )
        assert maker.slices == []


class TestMakingParts:
    def test_a_part_is_cut_from_the_fetched_file_of_the_request_it_names(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), song_take(CLIP_PART)), None, clip_call())

        result = preparer.prepare(status, "take")

        assert maker.parts == [(CLIP_FILE, "clip", 0.5, 4.0)]
        assert (maker.tails, maker.slices, maker.files) == ([], [], [])
        assert result.problems == ()
        assert [upload.uses for upload in result.pending] == [(FormUse("take", SOUND, CLIP_PART),)]

    def test_a_part_of_a_retaken_request_is_cut_from_the_newest_fetched_file(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        retake = replace(CLIP_FILE, sha256=sha("second take"), path="/work/out/second.mp4")
        calls = (clip_call("t1"), clip_call("t2", retake, started=200.0))
        status = status_with(plan_of(request(), song_take(CLIP_PART)), None, *calls)

        preparer.prepare(status, "take")

        assert [made[0] for made in maker.parts] == [retake]

    def test_the_part_is_noted_in_the_records_with_the_request_the_window_and_the_hash(
        self, preparer: MediaPreparer, upload_records: UploadRecords
    ) -> None:
        status = status_with(plan_of(request(), song_take(CLIP_PART)), None, clip_call())

        made = preparer.prepare(status, "take").pending[0].media.record

        assert upload_records.read().origins_of(made.sha256) == (
            PartOrigin("clip", 0.5, 4.0, CLIP_FILE.sha256),
        )

    def test_a_part_that_went_up_is_not_cut_again(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(
            plan_of(request(), song_take(CLIP_PART)),
            None,
            clip_call(),
            known={CLIP_PART: FILE_URL},
        )

        result = preparer.prepare(status, "take")

        assert result.recorded == (RecordedUse(FormUse("take", SOUND, CLIP_PART), FILE_URL),)
        assert maker.parts == []

    def test_a_part_written_twice_is_cut_once_and_stands_for_both_places(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        step = song_take([CLIP_PART, CLIP_PART])
        status = status_with(plan_of(request(), step), None, clip_call())

        result = preparer.prepare(status, "take")

        assert len(maker.parts) == 1
        assert [upload.uses for upload in result.pending] == [
            (FormUse("take", f"{SOUND}[0]", CLIP_PART), FormUse("take", f"{SOUND}[1]", CLIP_PART))
        ]

    def test_two_windows_of_one_output_are_two_uploads(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        step = song_take([CLIP_PART, "@part:clip:5:9"])
        status = status_with(plan_of(request(), step), None, clip_call())

        result = preparer.prepare(status, "take")

        assert [(made[2], made[3]) for made in maker.parts] == [(0.5, 4.0), (5.0, 9.0)]
        assert len(result.pending) == 2

    def test_a_part_and_a_tail_of_one_output_are_two_uploads(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        step = request(
            id="take",
            endpoint=H3_TEXT,
            input={"duration": 5, "target_audio_url": CLIP_PART, "file_url": TAIL_FORM},
        )
        status = status_with(plan_of(request(), step), None, clip_call())

        result = preparer.prepare(status, "take")

        assert (len(maker.parts), len(maker.tails)) == (1, 1)
        assert len(result.pending) == 2

    def test_a_part_of_a_request_with_no_fetched_file_is_a_problem_and_nothing_is_cut(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), song_take(CLIP_PART)), None)

        result = preparer.prepare(status, "take")

        assert result.problems == (NO_CLIP_FILE_FOR_PART,)
        assert (result.pending, maker.parts) == ((), [])

    def test_an_output_that_cannot_be_cut_is_a_problem_with_its_place(
        self, fal_home: Path, upload_records: UploadRecords
    ) -> None:
        silent = "the output of request clip holds no sound, so no part can be cut from it"
        preparer = MediaPreparer(FakeMaker(fal_home / "prepared", {"clip": silent}), upload_records)
        status = status_with(plan_of(request(), song_take(CLIP_PART)), None, clip_call())

        result = preparer.prepare(status, "take")

        assert result.problems == (f'take: {SOUND} holds "{CLIP_PART}", but {silent}',)
        assert result.pending == ()

    def test_a_part_that_breaks_the_grammar_is_a_problem_in_its_own_words(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), song_take("@part:clip:9:3")), None, clip_call())

        result = preparer.prepare(status, "take")

        assert result.problems == (
            f'take: {SOUND} holds "@part:clip:9:3", which ends at or before its start: '
            "<to> must be after <from>",
        )
        assert maker.parts == []


class TestMakingFrames:
    def test_a_frame_is_cut_from_the_fetched_file_of_the_request_it_names(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), shot(CLIP_FRAME)), None, clip_call())

        result = preparer.prepare(status, "shot")

        assert maker.frames == [(CLIP_FILE, "clip", 2.5)]
        assert (maker.tails, maker.parts, maker.slices, maker.files) == ([], [], [], [])
        assert result.problems == ()
        assert [upload.uses for upload in result.pending] == [(FRAME_USE,)]

    def test_the_frame_is_noted_in_the_records_with_the_request_the_second_and_the_hash(
        self, preparer: MediaPreparer, upload_records: UploadRecords
    ) -> None:
        status = status_with(plan_of(request(), shot(CLIP_FRAME)), None, clip_call())

        made = preparer.prepare(status, "shot").pending[0].media.record

        assert upload_records.read().origins_of(made.sha256) == (
            FrameOrigin("clip", 2.5, CLIP_FILE.sha256),
        )

    def test_a_frame_that_went_up_is_not_cut_again(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(
            plan_of(request(), shot(CLIP_FRAME)), None, clip_call(), known={CLIP_FRAME: FILE_URL}
        )

        result = preparer.prepare(status, "shot")

        assert result.recorded == (RecordedUse(FRAME_USE, FILE_URL),)
        assert maker.frames == []

    def test_a_frame_and_a_tail_at_the_same_second_are_two_uploads(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        both = {"duration": "4", "image_urls": ["@frame:clip:3"], "video_urls": [TAIL_FORM]}
        step = shot(input=both)
        status = status_with(plan_of(request(), step), None, clip_call())

        result = preparer.prepare(status, "shot")

        assert (len(maker.frames), len(maker.tails)) == (1, 1)
        assert len(result.pending) == 2

    def test_a_frame_of_a_request_with_no_fetched_file_is_a_problem_and_nothing_is_cut(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), shot(CLIP_FRAME)), None)

        result = preparer.prepare(status, "shot")

        assert result.problems == (
            f'shot: {IMAGE} holds "{CLIP_FRAME}", but request clip has no fetched file yet: '
            "run falkit fetch for it",
        )
        assert (result.pending, maker.frames) == ((), [])

    def test_a_frame_that_is_refused_is_a_problem_with_its_place_and_the_offer(
        self, fal_home: Path, upload_records: UploadRecords
    ) -> None:
        dark = "the frame is near black: write @frame:clip:2.2"
        preparer = MediaPreparer(FakeMaker(fal_home / "prepared", {"clip": dark}), upload_records)
        status = status_with(plan_of(request(), shot(CLIP_FRAME)), None, clip_call())

        result = preparer.prepare(status, "shot")

        assert result.problems == (f'shot: {IMAGE} holds "{CLIP_FRAME}", but {dark}',)
        assert result.pending == ()

    def test_a_frame_that_breaks_the_grammar_is_a_problem_in_its_own_words(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), shot("@frame:clip")), None, clip_call())

        result = preparer.prepare(status, "shot")

        assert result.problems == (
            f'shot: {IMAGE} holds "@frame:clip", which has no seconds: '
            "write @frame:<request id>:<seconds>",
        )
        assert maker.frames == []


class TestWhatStopsAForm:
    def test_a_tail_of_a_request_with_no_fetched_file_is_a_problem_and_nothing_is_cut(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        status = status_with(plan_of(request(), follow(TAIL_FORM)), None)

        result = preparer.prepare(status, "next")

        assert result.problems == (NO_CLIP_FILE,)
        assert (result.pending, maker.tails) == ((), [])

    def test_a_request_whose_call_was_fetched_without_a_file_has_no_fetched_file_either(
        self, preparer: MediaPreparer
    ) -> None:
        status = status_with(plan_of(request(), follow(TAIL_FORM)), None, clip_call(file=None))

        assert preparer.prepare(status, "next").problems == (NO_CLIP_FILE,)

    def test_a_file_that_cannot_be_made_is_a_problem_with_its_place_and_the_others_go_on(
        self, preparer: MediaPreparer, film: Path, upload_records: UploadRecords
    ) -> None:
        status = status_with(plan_of(shot(GONE, PLATE_FORM)), film)

        result = preparer.prepare(status, "shot")

        assert result.problems == (f'shot: {IMAGE} holds "{GONE}", but gone.png does not exist',)
        assert [upload.uses for upload in result.pending] == [
            (FormUse("shot", SECOND_IMAGE, PLATE_FORM),)
        ]
        assert len(upload_records.read().prepared) == 1

    def test_a_form_that_fails_in_two_places_is_tried_once_and_told_twice(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path
    ) -> None:
        status = status_with(plan_of(shot(GONE, GONE)), film)

        result = preparer.prepare(status, "shot")

        assert len(maker.files) == 1
        assert [problem.split(" holds ")[0] for problem in result.problems] == [
            f"shot: {IMAGE}",
            f"shot: {SECOND_IMAGE}",
        ]

    def test_a_relative_path_of_a_plan_that_has_no_folder_is_a_problem(
        self, preparer: MediaPreparer, maker: FakeMaker
    ) -> None:
        result = preparer.prepare(status_with(plan_of(shot(PLATE_FORM)), None), "shot")

        assert result.problems == (f'shot: {IMAGE} holds "{PLATE_FORM}", but {NO_FOLDER}',)
        assert maker.files == []

    def test_a_form_that_is_malformed_is_a_problem_in_its_own_words(
        self, preparer: MediaPreparer, maker: FakeMaker, film: Path
    ) -> None:
        result = preparer.prepare(status_with(plan_of(shot("@file:")), film), "shot")

        assert result.problems == (
            f'shot: {IMAGE} holds "@file:", which names no file: write @file:<path>',
        )
        assert maker.files == []

    def test_records_that_cannot_be_written_stop_the_form_and_the_file_is_not_offered(
        self, maker: FakeMaker, film: Path, fal_home: Path, clock: FakeClock
    ) -> None:
        records = UploadRecords(fal_home, clock=clock, lock=BrokenLock())
        status = status_with(plan_of(shot(PLATE_FORM)), film)

        result = MediaPreparer(maker, records).prepare(status, "shot")

        assert result.pending == ()
        assert len(result.problems) == 1
        assert result.problems[0].startswith(f'shot: {IMAGE} holds "{PLATE_FORM}", but ')
        assert "lock" in result.problems[0]


class TestWhatThePreparerIsGiven:
    def test_a_request_the_plan_does_not_have_is_refused(
        self, preparer: MediaPreparer, film: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"^the plan has no request 'nothing'$"):
            preparer.prepare(status_with(plan_of(shot(PLATE_FORM)), film), "nothing")

    def test_what_is_no_status_is_refused(self, preparer: MediaPreparer) -> None:
        with pytest.raises(ValueError, match=r"^status must be a PlanStatus"):
            preparer.prepare("status", "shot")  # type: ignore[arg-type]

    def test_what_are_no_records_are_refused(self, maker: FakeMaker) -> None:
        with pytest.raises(ValueError, match=r"^records must be UploadRecords"):
            MediaPreparer(maker, "records")  # type: ignore[arg-type]
