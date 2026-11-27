"""What an upload checks inside a file before sending it: that it decodes and names no place."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_exif_docs import (
    LATITUDE,
    LONGITUDE,
    NO_PLACE,
    PNG_SIGNATURE,
    ExifSpec,
    chunk,
    exif_segment,
    jpeg,
    png,
)
from fal_fetch_docs import (
    FakeReply,
    audio_stream,
    media,
    probe_document,
    probed,
    requires_ffmpeg,
    video_stream,
)
from fal_upload_docs import CONTENT, FAL_URL, SECRET, a_file, a_job, putting, uploader_for
from falkit.fetch_process import ProcessResult, SubprocessRunner
from falkit.upload import Uploader, UploadJob, UploadRefusedError

PLACE = "+37.3349-122.0090/"
ONLY_MEDIA = "only a picture, a video or a sound is uploaded"
NO_SIZE = "its picture has no size, so nothing can be decoded from it"
NO_RATE = "its sound has no sample rate or no channels, so nothing can be decoded from it"
PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)


def still(**changes: object) -> ProcessResult:
    """What ffprobe prints for a picture: a size, a frame and no length."""
    fields = {"duration": "N/A", "nb_frames": "1", **changes}
    return probed(probe_document([video_stream(**fields)], duration="N/A"))


def with_audio(**changes: object) -> ProcessResult:
    return probed(probe_document([video_stream(), audio_stream(**changes)]))


def tagged(
    *, container: dict[str, str] | None = None, picture: dict[str, str] | None = None
) -> ProcessResult:
    """A clip whose container and picture stream carry the given tags."""
    extra = {} if container is None else {"tags": container}
    streams = [video_stream(tags=picture or {}), audio_stream()]
    return probed(probe_document(streams, **extra))


def refusal_text(
    raised: pytest.ExceptionInfo[UploadRefusedError], caplog: pytest.LogCaptureFixture
) -> str:
    return str(raised.value) + " ".join(record.getMessage() for record in caplog.records)


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    return a_file(tmp_path / "in")


def located_message(path: Path, places: str) -> str:
    return (
        f"{path} carries a location ({places}), and an upload is public: "
        "remove it first, or pass --keep-metadata to upload the file as it is"
    )


class TestAFileThatDoesNotDecode:
    @pytest.mark.parametrize(
        ("step", "why"),
        [
            (still(width=0, height=0), NO_SIZE),
            (still(width=None), NO_SIZE),
            (still(height=None), NO_SIZE),
            (still(width=0), NO_SIZE),
            (probed(probe_document([video_stream(width=0, height=0)])), NO_SIZE),
            (probed(probe_document([audio_stream(sample_rate="0")])), NO_RATE),
            (probed(probe_document([audio_stream(sample_rate=None)])), NO_RATE),
            (probed(probe_document([audio_stream(channels=0)])), NO_RATE),
            (probed(probe_document([audio_stream(channels=None)])), NO_RATE),
            (probed(probe_document([audio_stream(sample_rate="0", channels=0)])), NO_RATE),
        ],
        ids=[
            "picture of 0 by 0",
            "picture without a width",
            "picture without a height",
            "picture of 0 by 48",
            "video of 0 by 0",
            "sound at rate 0",
            "sound without a rate",
            "sound of 0 channels",
            "sound without channels",
            "sound of nothing",
        ],
    )
    def test_it_is_refused_with_the_reason_and_nothing_is_sent(
        self, tmp_path: Path, step: ProcessResult, why: str
    ) -> None:
        fake = a_file(tmp_path, b"private notes\n" * 20, "fake.png")
        transport = putting()
        uploader, _ = uploader_for(transport, step)

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(fake))

        assert str(raised.value) == f"{ONLY_MEDIA}, and 'fake.png' is not one: {why}"
        assert transport.puts == []

    def test_a_clip_whose_sound_cannot_be_decoded_is_still_a_video(self, clip: Path) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, with_audio(sample_rate=None, channels=None))

        uploader.upload(a_job(clip))

        assert len(transport.puts) == 1

    def test_the_refusal_is_one_warning_that_does_not_show_the_address(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(putting(), still(width=0, height=0))

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(clip))

        ours = [r for r in caplog.records if r.name == "falkit.upload"]
        assert [(r.levelno, r.getMessage()) for r in ours] == [
            (logging.WARNING, f"upload refused: {raised.value}")
        ]
        assert SECRET not in refusal_text(raised, caplog)

    def test_it_comes_before_the_look_for_a_place(self, clip: Path) -> None:
        both = probed(probe_document([video_stream(width=0, height=0, tags={"location": PLACE})]))
        uploader, _ = uploader_for(putting(), both)

        with pytest.raises(UploadRefusedError, match=f"is not one: {NO_SIZE}$"):
            uploader.upload(a_job(clip))


class TestAFileWithAPlaceInItsTags:
    def test_a_tag_of_the_container_refuses_the_upload_naming_the_tag_and_not_the_place(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        transport = putting()
        uploader, _ = uploader_for(transport, tagged(container={"location": PLACE}))

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(clip))

        assert str(raised.value) == located_message(clip, "the tag location")
        assert transport.puts == []
        assert PLACE not in refusal_text(raised, caplog)

    def test_a_tag_of_a_stream_counts_too(self, clip: Path) -> None:
        uploader, _ = uploader_for(putting(), tagged(picture={"location": PLACE}))

        with pytest.raises(UploadRefusedError, match=r"\(the tag location\)"):
            uploader.upload(a_job(clip))

    def test_every_tag_is_named_once_in_alphabetical_order(self, clip: Path) -> None:
        step = tagged(
            container={"location-eng": PLACE, "location": PLACE},
            picture={"location": PLACE, "GPSLatitude": PLACE},
        )
        uploader, _ = uploader_for(putting(), step)

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(clip))

        assert str(raised.value) == located_message(
            clip, "the tag gpslatitude, the tag location, the tag location-eng"
        )

    @pytest.mark.parametrize(
        "name", ["location", "location-eng", "com.apple.quicktime.location.ISO6709", "GPSPosition"]
    )
    def test_the_tags_that_say_where_a_file_was_made_are_all_places(
        self, clip: Path, name: str
    ) -> None:
        uploader, _ = uploader_for(putting(), tagged(container={name: PLACE}))

        with pytest.raises(UploadRefusedError, match="carries a location"):
            uploader.upload(a_job(clip))

    @pytest.mark.parametrize(
        "tags",
        [
            {"title": "My day"},
            {"comment": "taken in Paris"},
            {"creation_time": "2026-10-24T12:00:00Z"},
            {"encoder": "Lavf60.16.100"},
            {"relocation": "none"},
            {"location": ""},
            {"location": "   "},
            {},
        ],
        ids=["title", "comment", "date", "encoder", "relocation", "no value", "blank", "none"],
    )
    def test_tags_that_name_no_place_do_not_stop_the_upload(
        self, clip: Path, tags: dict[str, str]
    ) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, tagged(container=tags))

        uploader.upload(a_job(clip))

        assert len(transport.puts) == 1

    def test_keep_metadata_sends_the_file_and_says_so_once_without_the_place(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, tagged(container={"location": PLACE}))

        uploader.upload(a_job(clip, keep_metadata=True))

        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [r.getMessage() for r in warnings] == [
            "clip.mp4 goes up with its location (the tag location), as asked"
        ]
        assert transport.puts[0].body == CONTENT
        assert PLACE not in " ".join(r.getMessage() for r in caplog.records)

    def test_keep_metadata_says_nothing_about_a_file_that_has_no_place(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(putting(FakeReply(200)), tagged())

        uploader.upload(a_job(clip, keep_metadata=True))

        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    def test_ffprobe_is_asked_once_for_the_file_whatever_the_gates_find(self, clip: Path) -> None:
        uploader, runner = uploader_for(putting(), tagged(container={"location": PLACE}))

        with pytest.raises(UploadRefusedError):
            uploader.upload(a_job(clip))

        assert len(runner.calls) == 2


class TestAPictureWithAPlaceInItsBytes:
    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("photo.jpg", jpeg(exif_segment(PLACED.block()))),
            ("photo.png", png(chunk(b"eXIf", PLACED.block()))),
            ("photo.mp4", jpeg(exif_segment(PLACED.block()))),
            ("photo.jpg", jpeg(exif_segment(ExifSpec(order="II", gps=(LATITUDE,)).block()))),
        ],
        ids=["jpeg", "png", "jpeg under another name", "little-endian jpeg"],
    )
    def test_a_gps_position_refuses_the_upload_and_no_position_is_shown(
        self, tmp_path: Path, name: str, content: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        photo = a_file(tmp_path, content, name)
        transport = putting()
        uploader, _ = uploader_for(transport, still())

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(photo))

        assert str(raised.value) == located_message(photo, "a GPS position in its EXIF block")
        assert transport.puts == []

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("orientation.jpg", jpeg(exif_segment(ExifSpec(orientation=6).block()))),
            ("reference.jpg", jpeg(exif_segment(ExifSpec(gps=NO_PLACE).block()))),
            ("plain.jpg", jpeg()),
            ("plain.png", png()),
            ("orientation.png", png(chunk(b"eXIf", ExifSpec(orientation=3).block()))),
            ("broken.jpg", jpeg(exif_segment(PLACED.block()[:20]))),
            ("cut.jpg", jpeg(exif_segment(PLACED.block()))[:30]),
        ],
        ids=[
            "orientation only",
            "references without a position",
            "no exif",
            "plain png",
            "png orientation",
            "exif cut inside its block",
            "file cut inside its segment",
        ],
    )
    def test_a_picture_that_names_no_place_is_sent(
        self, tmp_path: Path, name: str, content: bytes
    ) -> None:
        photo = a_file(tmp_path, content, name)
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, still())

        uploader.upload(a_job(photo))

        assert transport.puts[0].body == content

    def test_keep_metadata_sends_a_picture_with_a_position_and_says_so(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        photo = a_file(tmp_path, jpeg(exif_segment(PLACED.block())), "photo.jpg")
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, still())

        uploader.upload(a_job(photo, keep_metadata=True))

        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [r.getMessage() for r in warnings] == [
            "photo.jpg goes up with its location (a GPS position in its EXIF block), as asked"
        ]
        assert len(transport.puts) == 1

    def test_the_tags_and_the_exif_block_are_named_together_tags_first(
        self, tmp_path: Path
    ) -> None:
        photo = a_file(tmp_path, jpeg(exif_segment(PLACED.block())), "photo.jpg")
        both = probed(
            probe_document([video_stream(duration="N/A", nb_frames="1", tags={"location": PLACE})])
        )
        uploader, _ = uploader_for(putting(), both)

        with pytest.raises(UploadRefusedError) as raised:
            uploader.upload(a_job(photo))

        assert str(raised.value) == located_message(
            photo, "the tag location, a GPS position in its EXIF block"
        )

    def test_a_video_is_not_read_as_a_picture(self, clip: Path) -> None:
        # CONTENT does not start like a JPEG or a PNG, so only its tags can name a place.
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, tagged())

        uploader.upload(a_job(clip))

        assert transport.puts[0].body == CONTENT

    def test_a_picture_larger_than_the_limit_is_refused_by_size_before_it_is_read(
        self, tmp_path: Path
    ) -> None:
        photo = a_file(tmp_path, jpeg(exif_segment(PLACED.block())), "photo.jpg")
        uploader, runner = uploader_for(putting(), max_bytes=20)

        with pytest.raises(UploadRefusedError, match="over the limit of 20 bytes"):
            uploader.upload(a_job(photo))

        assert runner.calls == []

    def test_a_limit_shorter_than_a_mark_does_not_trip_the_look_for_a_position(
        self, tmp_path: Path
    ) -> None:
        tiny = a_file(tmp_path, b"abc", "tiny.jpg")
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, still(), max_bytes=3)

        uploader.upload(a_job(tiny))

        assert transport.puts[0].body == b"abc"


class TestTheKeepMetadataSetting:
    def test_it_is_off_unless_it_is_asked_for(self, clip: Path) -> None:
        assert UploadJob(clip, FAL_URL).keep_metadata is False

    @pytest.mark.parametrize("value", [1, 0, "yes", "", None, [True]])
    def test_it_is_true_or_false_and_nothing_else(self, clip: Path, value: object) -> None:
        with pytest.raises(ValueError, match=r"^keep_metadata must be true or false, got "):
            UploadJob(clip, FAL_URL, keep_metadata=value)  # type: ignore[arg-type]


def with_exif_after_soi(data: bytes) -> bytes:
    return data[:2] + exif_segment(PLACED.block()) + data[2:]


def with_exif_after_header(data: bytes) -> bytes:
    header_end = len(PNG_SIGNATURE) + 25
    return data[:header_end] + chunk(b"eXIf", PLACED.block()) + data[header_end:]


@requires_ffmpeg
class TestWithTheRealFfprobe:
    @pytest.mark.parametrize("suffix", [".png", ".jpg", ".webp", ".bmp", ".tiff"])
    def test_text_under_the_name_of_a_picture_is_refused_and_nothing_is_sent(
        self, tmp_path: Path, suffix: str
    ) -> None:
        notes = a_file(tmp_path, b"private notes\n" * 50, f"photo{suffix}")
        transport = putting()

        with pytest.raises(UploadRefusedError) as raised:
            Uploader(transport, SubprocessRunner()).upload(UploadJob(notes, FAL_URL))

        assert str(raised.value) == f"{ONLY_MEDIA}, and 'photo{suffix}' is not one: {NO_SIZE}"
        assert transport.puts == []

    def test_text_under_the_name_of_a_sound_is_refused_and_nothing_is_sent(
        self, tmp_path: Path
    ) -> None:
        notes = a_file(tmp_path, b"private notes\n" * 50, "voice.flac")
        transport = putting()

        with pytest.raises(UploadRefusedError) as raised:
            Uploader(transport, SubprocessRunner()).upload(UploadJob(notes, FAL_URL))

        assert str(raised.value) == f"{ONLY_MEDIA}, and 'voice.flac' is not one: {NO_RATE}"
        assert transport.puts == []

    def test_a_clip_with_a_location_tag_is_refused_by_the_name_of_both_tags(self) -> None:
        located = media().located_clip
        transport = putting()

        with pytest.raises(UploadRefusedError) as raised:
            Uploader(transport, SubprocessRunner()).upload(UploadJob(located, FAL_URL))

        assert str(raised.value) == located_message(
            located, "the tag location, the tag location-eng"
        )
        assert PLACE not in str(raised.value)
        assert transport.puts == []

    def test_the_same_clip_goes_up_with_keep_metadata(self) -> None:
        located = media().located_clip
        transport = putting(FakeReply(200))

        Uploader(transport, SubprocessRunner()).upload(
            UploadJob(located, FAL_URL, keep_metadata=True)
        )

        assert transport.puts[0].body == located.read_bytes()

    def test_a_jpeg_with_a_gps_position_is_refused(self, tmp_path: Path) -> None:
        photo = a_file(tmp_path, with_exif_after_soi(media().jpeg.read_bytes()), "photo.jpg")
        transport = putting()

        with pytest.raises(UploadRefusedError) as raised:
            Uploader(transport, SubprocessRunner()).upload(UploadJob(photo, FAL_URL))

        assert str(raised.value) == located_message(photo, "a GPS position in its EXIF block")
        assert transport.puts == []

    def test_a_png_with_a_gps_position_is_refused(self, tmp_path: Path) -> None:
        photo = a_file(tmp_path, with_exif_after_header(media().picture.read_bytes()), "photo.png")
        transport = putting()

        with pytest.raises(UploadRefusedError) as raised:
            Uploader(transport, SubprocessRunner()).upload(UploadJob(photo, FAL_URL))

        assert str(raised.value) == located_message(photo, "a GPS position in its EXIF block")
        assert transport.puts == []

    @pytest.mark.parametrize("name", ["picture", "jpeg", "clip", "silent_clip", "tone", "song"])
    def test_the_shared_media_names_no_place(self, name: str) -> None:
        path: Path = getattr(media(), name)
        transport = putting(FakeReply(200))

        Uploader(transport, SubprocessRunner()).upload(UploadJob(path, FAL_URL))

        assert transport.puts[0].body == path.read_bytes()
