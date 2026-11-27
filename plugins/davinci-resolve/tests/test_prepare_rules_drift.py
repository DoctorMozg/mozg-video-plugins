"""How long the sound that dvr-prepare writes is, by whether the picture is re-timed or copied."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from dvrkit.prepare_model import Recipe
from dvrkit.prepare_rules import Job, Judgement, PrepareRules
from dvrkit.probe import MediaFacts, Rate
from prepare_docs import FPS, RATE, drifted_clip, provider_clip, stamped_clip
from probe_docs import healthy_audio, healthy_video

NTSC = Rate(30000, 1001)
RETIMED = "the {frames} frames of the re-timed picture"


def judge(facts: MediaFacts, **changes: Any) -> Judgement:  # noqa: ANN401
    return PrepareRules().judge(facts, replace(Job("shot", RATE), **changes))


def recipe_of(judgement: Judgement) -> Recipe:
    assert judgement.recipe is not None
    return judgement.recipe


def detail(judgement: Judgement, code: str) -> str:
    return next(action.detail for action in judgement.actions if action.code == code)


def without_sound(facts: MediaFacts) -> MediaFacts:
    return replace(facts, audio=None, audio_streams=0)


class TestSoundOfARetimedPicture:
    def test_s03_of_the_ai_batch_gets_the_sound_of_97_frames_not_of_its_stamps(self) -> None:
        judgement = judge(stamped_clip(4.051758))

        assert recipe_of(judgement) == Recipe(
            "mov", "prores", "pcm", RATE, 2, audio_samples=194000, fps=FPS
        )

    def test_the_plan_says_the_new_length_and_where_it_comes_from(self) -> None:
        judgement = judge(stamped_clip(4.051758))

        assert detail(judgement, "audio_rewrite") == (
            "aac 48000 Hz 2 ch -> pcm_s24le 48000 Hz 2 ch, "
            "194000 samples (4.042 s, the 97 frames of the re-timed picture)"
        )

    def test_the_picture_action_still_counts_the_frames_the_source_had(self) -> None:
        judgement = judge(stamped_clip(4.051758))

        assert detail(judgement, "video_transcode") == (
            "constant 24 fps in ProRes 422; the average was 23.940 fps and the file had 97 frames"
        )

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames", "samples"),
        [
            (4.0624, FPS, 97, 194000),
            (4.0625, FPS, 98, 196000),
            (4.083333, FPS, 98, 196000),
            (0.98, Rate(25, 1), 25, 48000),
            (3.2, NTSC, 96, 153754),
            (2.933334, Rate(30, 1), 88, 140800),
            (0.01, FPS, 1, 2000),
        ],
    )
    def test_the_sound_has_the_length_of_the_frames_that_the_rate_writes(
        self, seconds: float, fps: Rate, frames: int, samples: int
    ) -> None:
        judgement = judge(stamped_clip(seconds, fps))

        assert recipe_of(judgement).audio_samples == samples
        assert f"{samples} samples (" in detail(judgement, "audio_rewrite")
        assert RETIMED.format(frames=frames) in detail(judgement, "audio_rewrite")

    def test_the_picture_gets_the_rate_the_stamps_name_and_not_the_average(self) -> None:
        assert recipe_of(judge(stamped_clip(3.2, NTSC))).fps == NTSC

    def test_a_project_rate_other_than_48_khz_sets_the_samples_per_frame(self) -> None:
        judgement = judge(stamped_clip(4.125), rate=44100)

        assert recipe_of(judgement).audio_samples == 181913

    def test_silence_added_to_a_retimed_clip_is_as_long_as_the_new_picture(self) -> None:
        judgement = judge(without_sound(stamped_clip(4.051758)))

        assert recipe_of(judgement) == Recipe(
            "mov", "prores", "silence", RATE, 2, audio_samples=194000, fps=FPS
        )
        assert detail(judgement, "silence_add") == (
            "stereo silence at 48000 Hz, "
            "194000 samples (4.042 s, the 97 frames of the re-timed picture)"
        )

    def test_a_sound_that_is_left_alone_is_not_fitted(self) -> None:
        recipe = recipe_of(judge(drifted_clip()))

        assert (recipe.audio, recipe.audio_samples) == ("keep", None)


class TestSoundOfACopiedPicture:
    COPIED = replace(
        provider_clip(),
        video=healthy_video(duration_s=4.051758, frames=97, frames_claimed=97),
        audio=healthy_audio(codec="aac", sample_rate=44100, duration_s=4.05),
    )

    def test_it_takes_the_length_of_the_stamps_since_nothing_re_times_the_picture(self) -> None:
        judgement = judge(self.COPIED)

        assert recipe_of(judgement).audio_samples == 194484
        assert detail(judgement, "audio_rewrite").endswith(", 194484 samples (4.052 s)")

    def test_the_picture_is_copied_at_the_rate_it_has(self) -> None:
        recipe = recipe_of(judge(self.COPIED))

        assert (recipe.video, recipe.fps) == ("copy", None)
