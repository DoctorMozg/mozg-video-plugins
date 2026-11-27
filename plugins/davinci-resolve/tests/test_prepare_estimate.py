"""The bytes a prepared file is expected to take."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from dvrkit.prepare_estimate import (
    PRORES_BITS_PER_PIXEL,
    SIZE_MARGIN,
    describe_size,
    estimate_bytes,
)
from dvrkit.prepare_model import Recipe
from dvrkit.probe import MediaFacts, Rate
from dvrkit.sizes import GIB, KIB, MIB
from prepare_docs import (
    SAMPLES,
    aac_stem,
    copy_recipe,
    drifted_clip,
    fine_clip,
    prores_recipe,
    provider_clip,
    silent_clip,
    wav_recipe,
)
from probe_docs import healthy_audio, healthy_video

# 24-bit stereo PCM, fitted to 121 frames at 24 fps and 48 kHz.
WRITTEN_SOUND = 3 * 2 * SAMPLES


def margin(raw: float) -> int:
    return math.ceil(raw * SIZE_MARGIN)


class TestMeasuredConstants:
    def test_they_are_what_the_measurement_of_2026_10_19_says(self) -> None:
        assert (PRORES_BITS_PER_PIXEL, SIZE_MARGIN) == (4.7, 1.1)


class TestDescribeSize:
    @pytest.mark.parametrize(
        ("count", "text"),
        [
            (0, "0 B"),
            (1023, "1023 B"),
            (KIB, "1.0 KiB"),
            (1536, "1.5 KiB"),
            (MIB - 1, "1024.0 KiB"),
            (MIB, "1.0 MiB"),
            (5 * MIB + MIB // 2, "5.5 MiB"),
            (GIB - 1, "1024.0 MiB"),
            (GIB, "1.00 GiB"),
            (3 * GIB + GIB // 4, "3.25 GiB"),
        ],
    )
    def test_bytes_are_written_in_the_largest_unit_that_keeps_them_above_one(
        self, count: int, text: str
    ) -> None:
        assert describe_size(count) == text


class TestSoundFile:
    def test_a_converted_sound_file_is_pcm_for_its_whole_length(self) -> None:
        facts = aac_stem()

        assert estimate_bytes(facts, wav_recipe()) == margin(3 * 48000 * 2 * 3.0)

    def test_it_scales_with_the_channels_and_the_rate(self) -> None:
        mono = wav_recipe(audio_channels=1, audio_rate=44100)

        assert estimate_bytes(aac_stem(), mono) == margin(3 * 44100 * 1 * 3.0)

    def test_a_sound_file_is_as_long_as_its_sound_not_its_container(self) -> None:
        facts = aac_stem(duration_s=9.0)

        assert estimate_bytes(facts, wav_recipe()) == margin(3 * 48000 * 2 * 3.0)

    def test_a_file_that_states_no_length_costs_nothing_to_estimate(self) -> None:
        facts = MediaFacts(path=aac_stem().path, kind="audio")

        assert estimate_bytes(facts, wav_recipe()) == 0


class TestCopiedPicture:
    def test_a_copy_costs_the_bit_rate_of_the_picture_for_its_length_plus_the_written_sound(
        self,
    ) -> None:
        video = healthy_video(bit_rate=4_000_000, duration_s=5.0)
        facts = provider_clip(video=video, duration_s=5.0)

        assert estimate_bytes(facts, copy_recipe()) == margin(4_000_000 * 5.0 / 8 + WRITTEN_SOUND)

    def test_a_picture_with_no_stated_bit_rate_is_taken_to_be_the_whole_source_file(self) -> None:
        facts = provider_clip(size_bytes=2_000_000)

        assert estimate_bytes(facts, copy_recipe()) == margin(2_000_000 + WRITTEN_SOUND)

    def test_a_picture_with_no_stated_length_is_taken_to_be_the_whole_source_file(self) -> None:
        video = healthy_video(bit_rate=4_000_000, duration_s=None)
        facts = provider_clip(video=video, duration_s=None, size_bytes=2_000_000)

        assert estimate_bytes(facts, copy_recipe()) == margin(2_000_000 + WRITTEN_SOUND)

    @pytest.mark.parametrize(
        "recipe",
        [
            copy_recipe(audio="none", audio_samples=None, audio_channels=0),
            prores_recipe(audio="none", audio_channels=0),
        ],
        ids=["copy", "transcode"],
    )
    def test_a_file_without_a_picture_is_taken_to_be_as_big_as_its_source(
        self, recipe: Recipe
    ) -> None:
        facts = replace(provider_clip(size_bytes=3000), video=None, video_streams=0)

        assert estimate_bytes(facts, recipe) == margin(3000)

    def test_mono_sound_takes_half_of_what_stereo_does(self) -> None:
        facts = provider_clip(size_bytes=0)
        recipe = copy_recipe(audio_channels=1)

        assert estimate_bytes(facts, recipe) == margin(3 * SAMPLES)

    def test_silence_is_written_as_stereo_pcm(self) -> None:
        recipe = copy_recipe(audio="silence")

        assert estimate_bytes(silent_clip(size_bytes=0), recipe) == margin(WRITTEN_SOUND)

    def test_sound_that_is_left_out_adds_nothing(self) -> None:
        recipe = copy_recipe(audio="none", audio_samples=None, audio_channels=0)

        assert estimate_bytes(silent_clip(size_bytes=5000), recipe) == margin(5000)


class TestKeptSound:
    def test_kept_sound_costs_its_stream_bit_rate_for_the_length_of_the_picture(self) -> None:
        sound = healthy_audio(bit_rate=1_536_000)
        facts = drifted_clip(audio=sound, size_bytes=0, video=healthy_video(duration_s=5.0))
        recipe = prores_recipe(fps=Rate(24, 1))

        found = estimate_bytes(facts, recipe)

        pixels = 1920 * 1080
        picture = max(PRORES_BITS_PER_PIXEL * pixels * round(5.0 * 24) / 8, 0.0)
        assert found == margin(picture + 1_536_000 * 5.0 / 8)

    def test_kept_sound_with_no_stated_bit_rate_is_taken_to_be_24_bit_pcm(self) -> None:
        facts = drifted_clip(
            size_bytes=0, video=healthy_video(duration_s=2.0, avg_frame_rate=Rate(239, 10))
        )

        found = estimate_bytes(facts, prores_recipe())

        frames = round(2.0 * 24)
        assert found == margin(
            PRORES_BITS_PER_PIXEL * 1920 * 1080 * frames / 8 + 3 * 48000 * 2 * 2.0
        )

    def test_a_kept_sound_of_a_clip_that_states_no_length_adds_nothing(self) -> None:
        video = healthy_video(duration_s=None)
        facts = drifted_clip(video=video, duration_s=None, size_bytes=700)

        assert estimate_bytes(facts, prores_recipe()) == margin(700)

    def test_a_kept_sound_that_the_file_does_not_have_adds_nothing(self) -> None:
        facts = replace(silent_clip(size_bytes=0), audio=None)
        recipe = prores_recipe()

        found = estimate_bytes(facts, recipe)

        assert found == margin(PRORES_BITS_PER_PIXEL * 1920 * 1080 * round(5.041667 * 24) / 8)


class TestTranscodedPicture:
    def test_a_transcode_costs_bits_per_pixel_for_every_frame_of_the_new_rate(self) -> None:
        facts = drifted_clip(size_bytes=1000, audio=None, audio_streams=0)
        recipe = prores_recipe(audio="none", audio_channels=0)

        found = estimate_bytes(facts, recipe)

        frames = round(5.041667 * 24)
        assert found == margin(PRORES_BITS_PER_PIXEL * 1920 * 1080 * frames / 8)

    def test_the_frames_follow_the_rate_of_the_recipe(self) -> None:
        facts = drifted_clip(size_bytes=1000, audio=None, audio_streams=0)
        recipe = prores_recipe(audio="none", audio_channels=0, fps=Rate(30000, 1001))

        found = estimate_bytes(facts, recipe)

        frames = round(5.041667 * 30000 / 1001)
        assert found == margin(PRORES_BITS_PER_PIXEL * 1920 * 1080 * frames / 8)

    def test_a_transcode_is_never_estimated_smaller_than_its_source(self) -> None:
        facts = drifted_clip(size_bytes=900_000_000, audio=None, audio_streams=0)
        recipe = prores_recipe(audio="none", audio_channels=0)

        assert estimate_bytes(facts, recipe) == margin(900_000_000)

    @pytest.mark.parametrize("field", ["width", "height"])
    def test_a_picture_with_no_stated_size_is_taken_to_be_as_big_as_its_source(
        self, field: str
    ) -> None:
        video = healthy_video(**{field: None})
        facts = fine_clip(video=video, size_bytes=4000, audio=None, audio_streams=0)
        recipe = prores_recipe(audio="none", audio_channels=0)

        assert estimate_bytes(facts, recipe) == margin(4000)

    def test_a_picture_with_no_stated_length_has_no_frames_to_count(self) -> None:
        video = healthy_video(duration_s=None)
        facts = fine_clip(video=video, duration_s=None, size_bytes=700, audio=None, audio_streams=0)
        recipe = prores_recipe(audio="none", audio_channels=0)

        assert estimate_bytes(facts, recipe) == margin(700)
