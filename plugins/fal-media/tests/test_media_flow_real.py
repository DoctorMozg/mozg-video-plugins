"""A plan's local forms from `media prepare` to `plan next`, on the real ffmpeg with a fake PUT."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import pytest
from fal_exif_docs import LATITUDE, LONGITUDE, ExifSpec, exif_segment
from fal_fetch_docs import FakeReply, media, requires_ffmpeg
from fal_media_check_docs import song_take
from fal_media_cli_docs import run_media
from fal_media_plan_docs import PLATE_FORM, clip_call, follow, sent_follow, sent_shot, shot
from fal_plan_cli_docs import TODAY, PutRows, Result, document_of
from fal_plan_cli_docs import run as run_plan
from fal_plan_docs import (
    MakeFile,
    loose_schemas,
    plan,
    request,
    rows_of,
    shipped_models,
    write_plan,
)
from fal_slice_docs import SECRET as SECRET_TITLE
from fal_slice_docs import TONE_FROM, listen, songs, tags_of
from fal_upload_cli_docs import run as run_upload
from fal_upload_docs import FAL_URL, SECRET, PuttingTransport, putting
from fal_upload_records_docs import FILE_URL
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.ledger import Ledger
from falkit.media_cli import MediaCommand
from falkit.media_exif import carries_position
from falkit.media_files import sha256_of
from falkit.media_links import FetchedSource
from falkit.plan_cli import PlanCommand
from falkit.plan_sources import PlanSources
from falkit.upload import Uploader
from falkit.upload_cli import UploadCommand
from falkit.upload_records import FileOrigin, PartOrigin, SliceOrigin, TailOrigin, UploadRecords

pytestmark = requires_ffmpeg

TAIL_FORM = "@tail:clip:2"
PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)


@dataclass(frozen=True)
class Flow:
    """The three commands a plan's local media goes through, on one home and one fake server."""

    media: MediaCommand
    plan: PlanCommand
    upload: UploadCommand
    transport: PuttingTransport


@pytest.fixture
def flow(ledger: Ledger, upload_records: UploadRecords) -> Flow:
    transport = putting(FakeReply(200), FakeReply(200))
    sources = PlanSources(
        models=shipped_models,
        ledger=lambda: ledger,
        schemas=loose_schemas,
        today=lambda: TODAY,
        uploads=lambda: upload_records,
        runner=SubprocessRunner,
    )
    uploader = Uploader(transport, SubprocessRunner())
    upload = UploadCommand(lambda: uploader, lambda: upload_records)
    return Flow(MediaCommand(sources), PlanCommand(sources), upload, transport)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """A plan whose clip takes plate.png, a real picture lying next to it."""
    make_file("film/plate.png", media().picture.read_bytes())
    return write_plan(make_file, plan(shot(PLATE_FORM)), "film/plan.json")


@pytest.fixture
def tails(make_file: MakeFile, put_rows: PutRows) -> Path:
    """A plan whose second clip takes the last 2 s of the first, which is fetched and real."""
    source = media().moving_clip
    put_rows(*rows_of(clip_call(file=FetchedSource(sha256_of(source)[0], str(source)))))
    after = follow(TAIL_FORM, depends_on=["clip"])
    return write_plan(make_file, plan(request(), after), "tails/plan.json")


def the_upload(result: Result) -> dict[str, object]:
    uploads = document_of(result)["uploads"]
    assert isinstance(uploads, list)
    (only,) = uploads
    assert isinstance(only, dict)
    return only


@dataclass(frozen=True)
class Went:
    """The file that went up, and everything the two commands printed on the way."""

    path: Path
    shown: str


def put_up(flow: Flow, plan_file: Path, step: str) -> Went:
    """Runs `media prepare`, then the printed upload command with the addresses a server gave."""
    prepared = run_media(flow.media, "prepare", str(plan_file), "--step", step, "--json")
    assert prepared.status == EXIT_PENDING
    path = Path(str(the_upload(prepared)["path"]))
    sent = run_upload(flow.upload, str(path), "--url", FAL_URL, "--file-url", FILE_URL)
    assert sent.status == EXIT_OK
    return Went(path, prepared.out + prepared.err + sent.out + sent.err)


def offered(flow: Flow, plan_file: Path) -> dict[str, object]:
    request_ = document_of(run_plan(flow.plan, "next", str(plan_file), "--json"))["request"]
    assert isinstance(request_, dict)
    return request_


class TestAPictureFromThePlanToTheRequest:
    def test_the_prepared_file_is_what_goes_up_and_the_request_then_carries_its_address(
        self, flow: Flow, film: Path, upload_records: UploadRecords
    ) -> None:
        went = put_up(flow, film, "shot")

        plate = film.parent / "plate.png"
        assert flow.transport.puts[0].body == went.path.read_bytes()
        found = upload_records.read().for_file(sha256_of(plate)[0])
        assert found is not None
        assert (found.url, found.sha256) == (FILE_URL, sha256_of(went.path)[0])
        assert found.origin == FileOrigin(str(plate), sha256_of(plate)[0])
        assert offered(flow, film)["input"] == sent_shot(FILE_URL)

    def test_a_second_prepare_has_nothing_left_to_upload(self, flow: Flow, film: Path) -> None:
        put_up(flow, film, "shot")

        again = run_media(flow.media, "prepare", str(film), "--step", "shot")

        assert again.status == EXIT_OK
        assert "every local file is already uploaded" in again.out

    def test_the_printed_command_is_the_one_that_was_run(self, flow: Flow, film: Path) -> None:
        prepared = run_media(flow.media, "prepare", str(film), "--step", "shot", "--json")

        upload = the_upload(prepared)

        assert upload["upload_command"] == (
            f"falkit upload {upload['path']} --url UPLOAD_URL --file-url FILE_URL"
        )

    def test_the_signed_address_is_in_no_output_and_no_log_of_the_chain(
        self, flow: Flow, film: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)

        went = put_up(flow, film, "shot")
        asked = run_plan(flow.plan, "next", str(film))

        assert SECRET not in went.shown + asked.out + asked.err + caplog.text


class TestAPictureThatCarriesAPosition:
    @pytest.fixture
    def located(self, make_file: MakeFile) -> Path:
        jpeg = media().jpeg.read_bytes()
        make_file("film/plate.jpg", jpeg[:2] + exif_segment(PLACED.block()) + jpeg[2:])
        return write_plan(make_file, plan(shot("@file:plate.jpg")), "film/plan.json")

    def test_the_copy_that_goes_up_has_no_position_and_the_record_is_of_the_copy(
        self, flow: Flow, located: Path, upload_records: UploadRecords
    ) -> None:
        original = located.parent / "plate.jpg"
        assert carries_position(original.read_bytes())

        went = put_up(flow, located, "shot")

        assert not carries_position(went.path.read_bytes())
        found = upload_records.read().for_file(sha256_of(original)[0])
        assert found is not None
        assert found.sha256 == sha256_of(went.path)[0] != sha256_of(original)[0]
        assert found.origin == FileOrigin(str(original), sha256_of(original)[0])

    def test_the_original_is_left_as_it_was(self, flow: Flow, located: Path) -> None:
        original = located.parent / "plate.jpg"
        before = original.read_bytes()

        put_up(flow, located, "shot")

        assert original.read_bytes() == before


class TestATailFromThePlanToTheRequest:
    def test_the_cut_goes_up_and_the_record_keeps_its_measured_length(
        self, flow: Flow, tails: Path, upload_records: UploadRecords
    ) -> None:
        went = put_up(flow, tails, "next")

        source = sha256_of(media().moving_clip)[0]
        found = upload_records.read().for_tail(source, 2.0)
        assert found is not None
        assert (found.url, found.sha256) == (FILE_URL, sha256_of(went.path)[0])
        assert found.origin == TailOrigin("clip", 2.0, source)
        assert found.duration_s == pytest.approx(2.0, abs=0.1)

    def test_the_request_then_carries_the_address_of_the_tail(
        self, flow: Flow, tails: Path
    ) -> None:
        put_up(flow, tails, "next")

        assert offered(flow, tails)["input"] == sent_follow(FILE_URL)

    def test_the_offered_request_is_priced_by_the_measured_length_of_the_tail(
        self, flow: Flow, tails: Path, upload_records: UploadRecords
    ) -> None:
        put_up(flow, tails, "next")
        found = upload_records.read().for_url(FILE_URL)
        assert found is not None
        assert found.duration_s is not None

        estimate = offered(flow, tails)["estimate"]

        assert isinstance(estimate, dict)
        assert estimate["expected_usd"] == pytest.approx((4 + found.duration_s) * 0.473 * 0.6)
        assert "measured when they were uploaded" in " ".join(estimate["lines"])

    def test_a_second_prepare_cuts_nothing_more(self, flow: Flow, tails: Path) -> None:
        put_up(flow, tails, "next")
        made = sorted((tails.parent / "prepared").iterdir())

        again = run_media(flow.media, "prepare", str(tails), "--step", "next")

        assert again.status == EXIT_OK
        assert sorted((tails.parent / "prepared").iterdir()) == made


class TestAPictureOfAFilm:
    def test_the_prepared_file_lies_in_media_prepared_of_the_film_and_nothing_in_the_home(
        self, flow: Flow, make_file: MakeFile, fal_home: Path
    ) -> None:
        folder = "show/drama/export/r1"
        make_file(f"{folder}/plate.png", media().picture.read_bytes())
        document = plan(shot(PLATE_FORM), contract_version="0.2.0", film_folder="../../..")
        kept = write_plan(make_file, document, f"{folder}/plan.json")

        went = put_up(flow, kept, "shot")

        assert went.path.parent == kept.parents[3] / "media" / "prepared"
        assert went.path.is_file()
        assert not (fal_home / "media").exists()


class TestASliceFromThePlanToTheRequest:
    FROM, TO = 1.5, 5.5
    FORM = f"@slice:song.wav:{FROM}:{TO}"

    @pytest.fixture
    def song_plan(self, make_file: MakeFile) -> Path:
        """A plan whose H3 Max take pins its soundtrack with a slice of a song lying beside it."""
        make_file("film/song.wav", songs().tagged_wav.read_bytes())
        return write_plan(make_file, plan(song_take(self.FORM)), "film/plan.json")

    def test_the_cut_goes_up_and_is_the_part_of_the_song_that_was_named(
        self, flow: Flow, song_plan: Path
    ) -> None:
        went = put_up(flow, song_plan, "take")

        heard = listen(went.path)
        assert flow.transport.puts[0].body == went.path.read_bytes()
        assert heard.seconds == pytest.approx(self.TO - self.FROM, abs=0.001)
        assert heard.first_loud == pytest.approx(TONE_FROM - self.FROM, abs=0.005)

    def test_nothing_of_the_tags_of_the_song_goes_up(self, flow: Flow, song_plan: Path) -> None:
        went = put_up(flow, song_plan, "take")

        assert tags_of(went.path) == {}
        assert SECRET_TITLE.encode() not in went.path.read_bytes()
        assert SECRET_TITLE not in went.shown

    def test_the_record_names_the_song_the_window_and_the_measured_length(
        self, flow: Flow, song_plan: Path, upload_records: UploadRecords
    ) -> None:
        went = put_up(flow, song_plan, "take")

        song = song_plan.parent / "song.wav"
        digest = sha256_of(song)[0]
        found = upload_records.read().for_slice(digest, self.FROM, self.TO)
        assert found is not None
        assert (found.url, found.sha256) == (FILE_URL, sha256_of(went.path)[0])
        assert found.origin == SliceOrigin(str(song), self.FROM, self.TO, digest)
        assert found.duration_s == pytest.approx(self.TO - self.FROM, abs=0.05)

    def test_the_request_then_carries_the_address_of_the_slice(
        self, flow: Flow, song_plan: Path
    ) -> None:
        put_up(flow, song_plan, "take")

        assert offered(flow, song_plan)["input"]["target_audio_url"] == FILE_URL  # type: ignore[index]

    def test_a_second_prepare_cuts_and_uploads_nothing_more(
        self, flow: Flow, song_plan: Path
    ) -> None:
        put_up(flow, song_plan, "take")
        made = sorted((song_plan.parent / "prepared").iterdir())

        again = run_media(flow.media, "prepare", str(song_plan), "--step", "take")

        assert again.status == EXIT_OK
        assert "every local file is already uploaded" in again.out
        assert sorted((song_plan.parent / "prepared").iterdir()) == made

    def test_the_file_is_named_by_the_song_and_the_window_so_it_is_made_once(
        self, flow: Flow, song_plan: Path
    ) -> None:
        went = put_up(flow, song_plan, "take")

        digest = sha256_of(song_plan.parent / "song.wav")[0]
        assert went.path == song_plan.parent / "prepared" / f"slice-{digest[:12]}-1.5-5.5.wav"

    def test_the_song_is_left_as_it_was(self, flow: Flow, song_plan: Path) -> None:
        song = song_plan.parent / "song.wav"
        before = song.read_bytes()

        put_up(flow, song_plan, "take")

        assert song.read_bytes() == before

    def test_the_plan_check_carries_the_notice_that_a_slice_is_public(
        self, flow: Flow, song_plan: Path
    ) -> None:
        checked = run_plan(flow.plan, "check", str(song_plan))

        assert "a slice of a local sound (@slice:)" in checked.out + checked.err
        assert "consent to upload is given by default" in checked.out + checked.err


class TestAPartFromThePlanToTheRequest:
    FROM, TO = 1.5, 5.5
    FORM = f"@part:clip:{FROM}:{TO}"

    @staticmethod
    def fetched_as(path: Path) -> FetchedSource:
        return FetchedSource(sha256_of(path)[0], str(path))

    @pytest.fixture
    def voice_plan(self, make_file: MakeFile, put_rows: PutRows) -> Path:
        """A plan whose H3 Max take pins its soundtrack with a part of a fetched clip's sound."""
        put_rows(*rows_of(clip_call(file=self.fetched_as(songs().tagged_wav))))
        take = {**song_take(self.FORM), "depends_on": ["clip"]}
        return write_plan(make_file, plan(request(), take), "voice/plan.json")

    def test_the_cut_goes_up_and_is_the_part_of_the_sound_that_was_named(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        went = put_up(flow, voice_plan, "take")

        heard = listen(went.path)
        assert flow.transport.puts[0].body == went.path.read_bytes()
        assert heard.seconds == pytest.approx(self.TO - self.FROM, abs=0.001)
        assert heard.first_loud == pytest.approx(TONE_FROM - self.FROM, abs=0.005)

    def test_nothing_of_the_tags_of_the_fetched_file_goes_up(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        went = put_up(flow, voice_plan, "take")

        assert tags_of(went.path) == {}
        assert SECRET_TITLE.encode() not in went.path.read_bytes()
        assert SECRET_TITLE not in went.shown

    def test_the_sound_of_a_fetched_video_is_what_goes_up(
        self, flow: Flow, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(clip_call(file=self.fetched_as(songs().video))))
        take = {**song_take(self.FORM), "depends_on": ["clip"]}
        plan_file = write_plan(make_file, plan(request(), take), "video/plan.json")

        went = put_up(flow, plan_file, "take")

        found = inspect_file(went.path, SubprocessRunner())
        assert (found.probe.has_video, found.probe.has_audio) == (False, True)

    def test_the_record_names_the_request_the_window_and_the_measured_length(
        self, flow: Flow, voice_plan: Path, upload_records: UploadRecords
    ) -> None:
        went = put_up(flow, voice_plan, "take")

        digest = sha256_of(songs().tagged_wav)[0]
        found = upload_records.read().for_part(digest, self.FROM, self.TO)
        assert found is not None
        assert (found.url, found.sha256) == (FILE_URL, sha256_of(went.path)[0])
        assert found.origin == PartOrigin("clip", self.FROM, self.TO, digest)
        assert found.duration_s == pytest.approx(self.TO - self.FROM, abs=0.05)

    def test_the_request_then_carries_the_address_of_the_part(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        put_up(flow, voice_plan, "take")

        assert offered(flow, voice_plan)["input"]["target_audio_url"] == FILE_URL  # type: ignore[index]

    def test_a_second_prepare_cuts_and_uploads_nothing_more(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        put_up(flow, voice_plan, "take")
        made = sorted((voice_plan.parent / "prepared").iterdir())

        again = run_media(flow.media, "prepare", str(voice_plan), "--step", "take")

        assert again.status == EXIT_OK
        assert "every local file is already uploaded" in again.out
        assert sorted((voice_plan.parent / "prepared").iterdir()) == made

    def test_the_file_is_named_by_the_fetched_file_and_the_window_so_it_is_made_once(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        went = put_up(flow, voice_plan, "take")

        digest = sha256_of(songs().tagged_wav)[0]
        assert went.path == voice_plan.parent / "prepared" / f"part-{digest[:12]}-1.5-5.5.wav"

    def test_the_fetched_file_is_left_as_it_was(self, flow: Flow, voice_plan: Path) -> None:
        before = songs().tagged_wav.read_bytes()

        put_up(flow, voice_plan, "take")

        assert songs().tagged_wav.read_bytes() == before

    def test_a_part_beyond_the_end_of_the_fetched_file_is_told_with_both_lengths(
        self, flow: Flow, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(clip_call(file=self.fetched_as(songs().wav))))
        take = {**song_take("@part:clip:6:12"), "depends_on": ["clip"]}
        plan_file = write_plan(make_file, plan(request(), take), "long/plan.json")

        result = run_media(flow.media, "prepare", str(plan_file), "--step", "take")

        assert result.status == EXIT_FAILED
        assert "the part ends at 12 s and the output of request clip lasts only 8.00 s" in (
            result.err
        )

    def test_the_plan_check_carries_the_notice_that_a_part_is_public(
        self, flow: Flow, voice_plan: Path
    ) -> None:
        checked = run_plan(flow.plan, "check", str(voice_plan))

        assert "a part of a sound that fal made (@part:)" in checked.out + checked.err
        assert "consent to upload is given by default" in checked.out + checked.err

    def test_a_retake_of_the_request_waits_for_a_new_part_cut_from_the_new_output(
        self, flow: Flow, voice_plan: Path, put_rows: PutRows
    ) -> None:
        put_up(flow, voice_plan, "take")
        put_rows(*rows_of(clip_call("t2", file=self.fetched_as(songs().mp3), started=500.0)))

        waiting = run_plan(flow.plan, "next", str(voice_plan))
        again = run_media(flow.media, "prepare", str(voice_plan), "--step", "take", "--json")

        assert f"take: waits for an upload of {self.FORM}" in waiting.out
        assert again.status == EXIT_PENDING
        digest = sha256_of(songs().mp3)[0]
        assert the_upload(again)["path"] == str(
            voice_plan.parent / "prepared" / f"part-{digest[:12]}-1.5-5.5.wav"
        )
