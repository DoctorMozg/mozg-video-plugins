"""What dvr-prepare reads out of probed facts."""

from __future__ import annotations

import math

import pytest
from dvrkit.prepare_facts import (
    picture_seconds,
    retimed_frames,
    retimed_samples,
    samples_for,
    sound_seconds,
)
from dvrkit.probe import AudioFacts, MediaFacts, Rate
from prepare_docs import fine_clip, silent_clip, sound_file
from probe_docs import healthy_audio, healthy_video


class TestPictureSeconds:
    def test_the_length_of_the_picture_stream_comes_first(self) -> None:
        clip = fine_clip(video=healthy_video(duration_s=5.04), duration_s=9.0)

        assert picture_seconds(clip) == 5.04

    def test_the_container_length_stands_in_when_the_stream_states_none(self) -> None:
        clip = fine_clip(video=healthy_video(duration_s=None), duration_s=9.0)

        assert picture_seconds(clip) == 9.0

    def test_a_file_without_a_picture_has_the_container_length(self) -> None:
        assert picture_seconds(sound_file()) == 3.0

    def test_a_file_that_states_no_length_has_none(self) -> None:
        clip = fine_clip(video=healthy_video(duration_s=None), duration_s=None)

        assert picture_seconds(clip) is None


class TestSoundSeconds:
    def test_the_length_of_the_sound_stream_comes_first(self) -> None:
        clip = fine_clip(audio=healthy_audio(duration_s=4.0), duration_s=9.0)

        assert sound_seconds(clip) == 4.0

    def test_the_container_length_stands_in_when_the_stream_states_none(self) -> None:
        clip = fine_clip(audio=AudioFacts(codec="aac", duration_s=None), duration_s=9.0)

        assert sound_seconds(clip) == 9.0

    def test_a_file_without_sound_has_the_container_length(self) -> None:
        assert sound_seconds(silent_clip(duration_s=7.0)) == 7.0

    def test_a_file_that_states_no_length_has_none(self) -> None:
        bare = MediaFacts(path=sound_file().path, kind="none")

        assert sound_seconds(bare) is None


class TestSamplesFor:
    @pytest.mark.parametrize(
        ("seconds", "rate", "expected"),
        [
            (1.0, 48000, 48000),
            (5.041667, 48000, 242000),
            (1 / 3, 48000, 16000),
            (0.954, 48000, 45792),
            (1.16, 48000, 55680),
            (2.0, 44100, 88200),
            (1e-9, 48000, 0),
        ],
    )
    def test_the_whole_number_of_samples_that_fill_the_time(
        self, seconds: float, rate: int, expected: int
    ) -> None:
        assert samples_for(seconds, rate) == expected

    @pytest.mark.parametrize("seconds", [0, -1.0, math.nan, math.inf, "3"], ids=repr)
    def test_a_length_that_is_not_a_positive_number_is_refused(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a positive number"):
            samples_for(seconds, 48000)  # type: ignore[arg-type]

    @pytest.mark.parametrize("rate", [0, -48000, math.nan, None], ids=repr)
    def test_a_rate_that_is_not_a_positive_number_is_refused(self, rate: object) -> None:
        with pytest.raises(ValueError, match="rate must be a positive number"):
            samples_for(1.0, rate)  # type: ignore[arg-type]


FPS_24 = Rate(24, 1)
FPS_NTSC = Rate(30000, 1001)
NOT_RATES = [24, 24.0, "24/1", None, (24, 1)]


class TestRetimedFrames:
    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            (4.051758, FPS_24, 97),
            (4.041667, FPS_24, 97),
            (4.0624, FPS_24, 97),
            (4.0625, FPS_24, 98),
            (4.0626, FPS_24, 98),
            (2.933334, Rate(30, 1), 88),
            (3.2, FPS_NTSC, 96),
            (3600.0, Rate(60, 1), 216000),
        ],
    )
    def test_the_length_times_the_rate_to_the_nearest_frame_and_a_half_goes_up(
        self, seconds: float, fps: Rate, frames: int
    ) -> None:
        assert retimed_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"), [(0.06, Rate(25, 1), 2), (0.98, Rate(25, 1), 25)]
    )
    def test_a_half_that_a_binary_float_misses_still_goes_up(
        self, seconds: float, fps: Rate, frames: int
    ) -> None:
        assert retimed_frames(seconds, fps) == frames

    @pytest.mark.parametrize("seconds", [0.01, 1 / 48, 1e-9])
    def test_a_picture_shorter_than_half_a_frame_still_has_one(self, seconds: float) -> None:
        assert retimed_frames(seconds, FPS_24) == 1

    @pytest.mark.parametrize("frames", [1, 24, 97, 121, 1441])
    @pytest.mark.parametrize("fps", [FPS_24, Rate(25, 1), FPS_NTSC, Rate(24000, 1001), Rate(60, 1)])
    def test_a_picture_of_whole_frames_keeps_them(self, frames: int, fps: Rate) -> None:
        seconds = round(frames * fps.den / fps.num, 6)

        assert retimed_frames(seconds, fps) == frames

    @pytest.mark.parametrize("seconds", [0, -1.0, math.nan, math.inf, True, "3", None], ids=repr)
    def test_a_length_that_is_not_a_positive_number_is_refused(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a positive number"):
            retimed_frames(seconds, FPS_24)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", NOT_RATES, ids=repr)
    def test_a_rate_that_is_not_a_rate_is_refused(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a Rate"):
            retimed_frames(4.0, fps)  # type: ignore[arg-type]


class TestRetimedSamples:
    @pytest.mark.parametrize(
        ("frames", "fps", "rate", "samples"),
        [
            (97, FPS_24, 48000, 194000),
            (1, FPS_24, 48000, 2000),
            (90, FPS_NTSC, 48000, 144144),
            (97, FPS_NTSC, 48000, 155355),
            (1, Rate(24000, 1001), 48000, 2002),
            (3, Rate(25, 1), 44100, 5292),
        ],
    )
    def test_the_samples_that_last_as_long_as_the_frames(
        self, frames: int, fps: Rate, rate: int, samples: int
    ) -> None:
        assert retimed_samples(frames, fps, rate) == samples

    def test_half_a_sample_goes_up_where_round_would_go_to_the_even_one(self) -> None:
        # 99 frames at 24 fps and 44.1 kHz is 181912.5 samples, and round() of that is 181912.
        assert retimed_samples(99, FPS_24, 44100) == 181913

    @pytest.mark.parametrize("frames", [0, -1, 1.5, True, "3", None], ids=repr)
    def test_a_count_that_is_not_a_whole_number_of_frames_is_refused(self, frames: object) -> None:
        with pytest.raises(ValueError, match="frames must be a whole number, 1 or more"):
            retimed_samples(frames, FPS_24, 48000)  # type: ignore[arg-type]

    @pytest.mark.parametrize("rate", [0, -48000, 48000.0, None], ids=repr)
    def test_a_sound_rate_that_is_not_a_whole_number_is_refused(self, rate: object) -> None:
        with pytest.raises(ValueError, match="rate must be a whole number, 1 or more"):
            retimed_samples(97, FPS_24, rate)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", NOT_RATES, ids=repr)
    def test_a_rate_that_is_not_a_rate_is_refused(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a Rate"):
            retimed_samples(97, fps, 48000)  # type: ignore[arg-type]
