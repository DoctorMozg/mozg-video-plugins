"""What kind of media a field takes, and what kind a probed file is."""

from __future__ import annotations

import pytest
from fal_fetch_docs import CLIP_PROBE, SOUND_PROBE, STILL_PROBE, a_probe, media, requires_ffmpeg
from falkit.fetch_probe import Inspection, Probe, inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.media_kinds import PICTURE, SOUND, VIDEO, decoding_problem, kind_of, kind_of_field


def inspection(
    probe: Probe, sample_rate: int | None = 44100, channels: int | None = 1
) -> Inspection:
    return Inspection(probe, sample_rate, channels)


class TestTheKindAFieldTakes:
    @pytest.mark.parametrize(
        ("field", "kind"),
        [
            ("image_url", PICTURE),
            ("image_urls", PICTURE),
            ("start_image_url", PICTURE),
            ("reference_image_urls", PICTURE),
            ("video_url", VIDEO),
            ("video_urls", VIDEO),
            ("audio_url", SOUND),
            ("audio_urls", SOUND),
            ("input_audio_url", SOUND),
        ],
    )
    def test_the_word_before_url_says_what_the_field_takes(self, field: str, kind: str) -> None:
        assert kind_of_field(field) == kind

    @pytest.mark.parametrize(
        "field",
        ["url", "urls", "file_url", "first_frame_url", "mask_urls", "image", "video", "images_url"],
    )
    def test_a_field_that_names_no_kind_takes_any(self, field: str) -> None:
        assert kind_of_field(field) is None

    @pytest.mark.parametrize("field", [None, "", "_url", "IMAGE_URL", "Image_Urls"])
    def test_nothing_and_odd_names_take_no_kind(self, field: str | None) -> None:
        assert kind_of_field(field) is None


class TestTheKindOfAFile:
    @pytest.mark.parametrize(
        ("probe", "kind"),
        [
            (STILL_PROBE, PICTURE),
            (CLIP_PROBE, VIDEO),
            (a_probe(has_audio=False, audio_codec=None), VIDEO),
            (SOUND_PROBE, SOUND),
        ],
        ids=["still", "clip with sound", "silent clip", "sound"],
    )
    def test_streams_make_a_picture_a_video_or_a_sound(self, probe: Probe, kind: str) -> None:
        assert kind_of(inspection(probe)) == kind

    def test_a_picture_with_a_length_of_zero_is_still_a_picture(self) -> None:
        assert kind_of(inspection(a_probe(STILL_PROBE, duration_s=0.0))) == PICTURE

    def test_a_one_frame_file_is_a_picture_whatever_length_its_reader_gives_it(self) -> None:
        gif = a_probe(CLIP_PROBE, has_audio=False, duration_s=0.04, frames=1)

        assert kind_of(inspection(gif)) == PICTURE

    @pytest.mark.parametrize("form", ["image2", "jpeg_pipe", "png_pipe", "webp_pipe"])
    def test_a_file_read_by_an_image_demuxer_is_a_picture(self, form: str) -> None:
        # ffprobe gives a large JPEG read by image2 the length of one frame and no frame count.
        photo = a_probe(STILL_PROBE, format_name=form, duration_s=0.04, fps=25.0, frames=None)

        assert kind_of(inspection(photo)) == PICTURE

    def test_a_recorded_probe_one_frame_long_is_a_picture(self) -> None:
        recorded = a_probe(STILL_PROBE, format_name="", duration_s=0.04, fps=25.0, frames=None)

        assert kind_of(inspection(recorded)) == PICTURE

    def test_a_recorded_probe_two_frames_long_is_a_video(self) -> None:
        recorded = a_probe(CLIP_PROBE, format_name="", duration_s=0.08, fps=25.0, frames=None)

        assert kind_of(inspection(recorded)) == VIDEO

    def test_two_frames_make_a_video(self) -> None:
        short = a_probe(CLIP_PROBE, has_audio=False, duration_s=0.08, frames=2)

        assert kind_of(inspection(short)) == VIDEO

    @pytest.mark.parametrize(
        "changes", [{"width": None}, {"height": None}, {"width": None, "height": None}]
    )
    def test_a_picture_without_a_size_is_nothing_that_decodes(
        self, changes: dict[str, None]
    ) -> None:
        junk = a_probe(STILL_PROBE, duration_s=0.04, **changes)

        assert kind_of(inspection(junk)) is None
        assert decoding_problem(inspection(junk)) == (
            "its picture has no size, so nothing can be decoded from it"
        )

    @pytest.mark.parametrize(
        ("sample_rate", "channels"), [(None, 1), (44100, None), (None, None), (0, 1), (44100, 0)]
    )
    def test_a_sound_without_a_rate_or_channels_is_nothing_that_decodes(
        self, sample_rate: int | None, channels: int | None
    ) -> None:
        junk = inspection(SOUND_PROBE, sample_rate, channels)

        assert kind_of(junk) is None
        assert decoding_problem(junk) == (
            "its sound has no sample rate or no channels, so nothing can be decoded from it"
        )

    def test_a_clip_whose_sound_is_broken_is_still_a_video(self) -> None:
        assert kind_of(inspection(CLIP_PROBE, None, None)) == VIDEO

    @pytest.mark.parametrize("probe", [STILL_PROBE, CLIP_PROBE, SOUND_PROBE], ids=str)
    def test_files_that_decode_have_no_problem(self, probe: Probe) -> None:
        assert decoding_problem(inspection(probe)) is None


@requires_ffmpeg
class TestRealFiles:
    @pytest.mark.parametrize("name", ["picture", "jpeg", "photo"])
    def test_a_real_still_is_a_picture(self, name: str) -> None:
        found = inspect_file(getattr(media(), name), SubprocessRunner())

        assert kind_of(found) == PICTURE

    def test_a_real_photo_is_read_by_image2_with_the_length_of_one_frame(self) -> None:
        probe = inspect_file(media().photo, SubprocessRunner()).probe

        assert (probe.format_name, probe.duration_s, probe.frames) == ("image2", 0.04, None)

    def test_a_real_clip_is_a_video(self) -> None:
        assert kind_of(inspect_file(media().silent_clip, SubprocessRunner())) == VIDEO
