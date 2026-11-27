"""What dvr-prepare checks of a written sound against the picture that ffmpeg made."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from dvrkit.prepare_model import Recipe
from dvrkit.probe import MediaFacts, Rate
from prepare_docs import (
    FPS,
    RATE,
    SAMPLES,
    copy_recipe,
    made_copy,
    made_prores,
    prores_recipe,
    provider_clip,
    stamped_clip,
)
from prepare_verify_docs import coded, in_picture, in_sound, verdict
from probe_docs import healthy_audio, healthy_video

# s03 of the ai-batch: 97 frames at 24 fps, whose stamps end at 4.051758 s.
S03 = stamped_clip(4.051758)
# The 3 s drift clip of dvr-testmedia: 73 frames whose stamps end at 3.049316 s.
THREE_S = stamped_clip(3.049316)
FITTED = 194000
HOLDS_LONGER = "; the source may hold its last frame longer"


def retimed(frames: int, samples: int, fps: Rate = FPS, rate: int = RATE) -> MediaFacts:
    """What dvr-prepare leaves of a drifting clip: ProRes of `frames` frames, PCM of `samples`."""
    picture = healthy_video(
        codec="prores",
        pix_fmt="yuv422p10le",
        bit_depth=10,
        colour_range=None,
        r_frame_rate=fps,
        avg_frame_rate=fps,
        frames=frames,
        duration_s=round(frames * fps.den / fps.num, 6),
    )
    sound = healthy_audio(sample_rate=rate, duration_s=round(samples / rate, 6))
    return made_prores(video=picture, audio=sound)


def retime_recipe(samples: int, fps: Rate = FPS, **changes: Any) -> Recipe:  # noqa: ANN401
    return prores_recipe(audio="pcm", audio_samples=samples, fps=fps, **changes)


class TestASoundThatEndsWithThePicture:
    def test_the_sound_fitted_to_the_97_frames_of_s03_passes(self) -> None:
        assert verdict(S03, retime_recipe(FITTED), retimed(97, FITTED)) == []

    @pytest.mark.parametrize("samples", [FITTED - 1, FITTED + 1])
    def test_one_sample_either_way_is_within_the_tolerance(self, samples: int) -> None:
        assert verdict(S03, retime_recipe(samples), retimed(97, samples)) == []

    def test_silence_is_held_to_the_picture_as_well(self) -> None:
        recipe = prores_recipe(audio="silence", audio_samples=194484)

        assert verdict(S03, recipe, retimed(97, 194484)) == [("fail", "prepared_sound_fit")]

    def test_a_copied_picture_is_held_to_it_too(self) -> None:
        longer = SAMPLES + 480
        after = in_sound(made_copy(), duration_s=longer / RATE)

        assert verdict(provider_clip(), copy_recipe(audio_samples=longer), after) == [
            ("fail", "prepared_sound_fit")
        ]


class TestTheGapIsCountedInSamplesOfTheProjectRate:
    # 97 frames last 32333.3 samples at 8 kHz: one sample is 6 at 48 kHz, which would fail it.
    @pytest.mark.parametrize(
        ("samples", "expected"),
        [
            (32331, [("warn", "prepared_sound_fit")]),
            (32332, []),
            (32333, []),
            (32334, []),
            (32335, [("fail", "prepared_sound_fit")]),
        ],
    )
    def test_one_sample_of_a_slow_rate_is_still_one_sample(
        self, samples: int, expected: list[tuple[str, str]]
    ) -> None:
        recipe = retime_recipe(samples, audio_rate=8000)

        assert verdict(S03, recipe, retimed(97, samples, rate=8000)) == expected


class TestASoundThatOutlastsThePicture:
    def test_s03_as_it_was_made_before_the_fit_fails_naming_both_lengths(self) -> None:
        recipe = retime_recipe(194484)

        assert coded(S03, recipe, retimed(97, 194484)) == [
            ("prepared_sound_fit", "the sound is 4.052 s long, the made picture 4.042 s")
        ]

    @pytest.mark.parametrize("samples", [FITTED + 2, 194484, 196000])
    def test_it_fails_from_two_samples_on(self, samples: int) -> None:
        assert verdict(S03, retime_recipe(samples), retimed(97, samples)) == [
            ("fail", "prepared_sound_fit")
        ]

    def test_a_broken_promise_is_named_once_and_the_fit_is_not_added_to_it(self) -> None:
        assert coded(S03, retime_recipe(FITTED), retimed(97, 194484)) == [
            ("prepared_sound_length", "the sound has 194484 samples, 194000 were promised")
        ]


class TestASoundThatFallsShortOfThePicture:
    @pytest.mark.parametrize("samples", [FITTED - 2, 192000, 100000])
    def test_it_only_warns_since_more_frames_than_the_stamps_say_are_no_failure(
        self, samples: int
    ) -> None:
        assert verdict(S03, retime_recipe(samples), retimed(97, samples)) == [
            ("warn", "prepared_sound_fit")
        ]

    def test_the_warning_names_both_lengths_and_the_likely_cause(self) -> None:
        found = coded(S03, retime_recipe(100000), retimed(97, 100000))

        assert found == [
            (
                "prepared_sound_fit",
                f"the sound is 2.083 s long, the made picture 4.042 s{HOLDS_LONGER}",
            )
        ]

    def test_a_held_last_frame_leaves_the_item_prepared_with_both_warnings(self) -> None:
        thirty = Rate(30, 1)
        before = stamped_clip(2.933334, thirty)
        # The stamps promise 88 frames and 140800 samples; ffmpeg keeps the held frame: 90.
        found = coded(before, retime_recipe(140800, thirty), retimed(90, 140800, thirty))

        assert found == [
            (
                "prepared_frames",
                f"the made file has 90 frames, 88 follow from 2.933 s at 30/1 fps{HOLDS_LONGER}",
            ),
            (
                "prepared_sound_fit",
                f"the sound is 2.933 s long, the made picture 3.000 s{HOLDS_LONGER}",
            ),
        ]


class TestWhenThereIsNothingToFitTo:
    def test_a_picture_that_states_no_length_leaves_the_sound_unchecked(self) -> None:
        after = in_picture(retimed(97, FITTED), duration_s=None)

        assert verdict(S03, retime_recipe(FITTED), after) == []

    def test_a_made_file_without_a_picture_is_named_once(self) -> None:
        after = replace(retimed(97, FITTED), video=None, video_streams=0)

        assert verdict(S03, retime_recipe(FITTED), after) == [("fail", "prepared_picture")]


class TestTheFramesOfARetimedPicture:
    def test_the_expected_count_rounds_a_half_frame_up(self) -> None:
        twenty_five = Rate(25, 1)
        before = stamped_clip(0.98, twenty_five)
        # 0.98 s at 25 fps is 24.5 frames; round() would expect 24 and the message would say so.
        found = coded(before, retime_recipe(51840, twenty_five), retimed(27, 51840, twenty_five))

        assert found == [
            (
                "prepared_frames",
                f"the made file has 27 frames, 25 follow from 0.980 s at 25/1 fps{HOLDS_LONGER}",
            )
        ]

    def test_a_source_that_states_a_length_of_nothing_has_no_count_to_expect(self) -> None:
        before = in_picture(S03, duration_s=0.0)

        assert verdict(before, retime_recipe(FITTED), retimed(97, FITTED)) == []


class TestTheSampleTableIsTheCount:
    """The 3 s drift clip of dvr-testmedia: its PCM track states 145998 samples and holds 146000."""

    @pytest.mark.parametrize("stated", [145998, 145997, 146000])
    def test_a_stated_length_short_of_the_table_is_no_failure(self, stated: int) -> None:
        after = in_sound(retimed(73, stated), samples=146000)

        assert verdict(THREE_S, retime_recipe(146000), after) == []

    def test_a_table_that_is_really_short_breaks_the_promise(self) -> None:
        after = in_sound(retimed(73, 146000), samples=145998)

        assert coded(THREE_S, retime_recipe(146000), after) == [
            ("prepared_sound_length", "the sound has 145998 samples, 146000 were promised")
        ]

    def test_the_fit_to_the_picture_counts_by_the_table_too(self) -> None:
        after = in_sound(retimed(73, 146000), samples=146480)

        assert coded(THREE_S, retime_recipe(146480), after) == [
            ("prepared_sound_fit", "the sound is 3.052 s long, the made picture 3.042 s")
        ]

    def test_the_fit_is_measured_on_what_was_written_not_on_the_promise(self) -> None:
        # One sample over the promise is kept; two over the 146000 of the picture are not.
        after = in_sound(retimed(73, 146000), samples=146002)

        assert verdict(THREE_S, retime_recipe(146001), after) == [("fail", "prepared_sound_fit")]

    def test_a_table_at_another_rate_is_no_count_at_the_project_rate(self) -> None:
        after = in_sound(retimed(73, 146000), sample_rate=44100, samples=134138)

        assert verdict(THREE_S, retime_recipe(146000), after) == [("fail", "prepared_sound")]
