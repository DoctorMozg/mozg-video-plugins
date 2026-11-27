"""What dvr-prepare decides for each probed file: leave it, refuse it, or write a copy."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

import pytest
from dvrkit.prepare_model import Action, Recipe
from dvrkit.prepare_rules import Job, Judgement, PrepareRules
from dvrkit.probe import AudioFacts, MediaFacts, Rate
from dvrkit.probe_rules import Expectation, QcFinding
from prepare_docs import (
    RATE,
    SAMPLES,
    aac_stem,
    drifted_clip,
    fine_clip,
    provider_clip,
    silent_clip,
    sound_file,
)
from probe_docs import healthy_audio, healthy_media, healthy_video


def job(**changes: Any) -> Job:  # noqa: ANN401
    """A shot at the project's 48 kHz that expects no sound; silence is added where missing."""
    return replace(Job("shot", RATE), **changes)


def judge(facts: MediaFacts, **changes: Any) -> Judgement:  # noqa: ANN401
    return PrepareRules().judge(facts, job(**changes))


def audio_clip(**sound: Any) -> MediaFacts:  # noqa: ANN401
    return fine_clip(audio=healthy_audio(**sound))


def codes(judgement: Judgement) -> list[str]:
    return [action.code for action in judgement.actions]


def reasons(judgement: Judgement, code: str) -> tuple[str, ...]:
    return next(action.reasons for action in judgement.actions if action.code == code)


class _FixedFindings:
    """Stands in for the probe's gate and answers the same findings whatever it is asked."""

    def __init__(self, *found: QcFinding) -> None:
        self._found = found

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        return self._found


class TestNothingToFix:
    def test_a_clip_with_pcm_at_the_project_rate_is_left_as_it_is(self) -> None:
        found = judge(fine_clip())

        assert found.outcome == "unchanged"
        assert (found.actions, found.recipe, found.reason_code) == ((), None, None)

    def test_the_findings_of_the_probe_still_travel_with_an_unchanged_clip(self) -> None:
        clip = fine_clip(video=healthy_video(colour_primaries=None))

        found = judge(clip)

        assert [finding.code for finding in found.findings] == ["colour_untagged"]

    def test_a_silent_clip_is_left_alone_when_silence_is_not_asked_for(self) -> None:
        assert judge(silent_clip(), silence="leave").outcome == "unchanged"

    @pytest.mark.parametrize("gap", [0.0, 0.1, -0.087, 0.199, 0.25, -0.25])
    def test_a_sound_length_within_the_probe_limit_is_not_a_problem(self, gap: float) -> None:
        clip = audio_clip(duration_s=5.041667 + gap)

        assert judge(clip).outcome == "unchanged"

    def test_a_sound_with_more_than_two_channels_is_fine_when_nothing_is_rewritten(self) -> None:
        assert judge(audio_clip(channels=6)).outcome == "unchanged"

    def test_a_picture_codec_a_mov_does_not_hold_is_fine_when_the_file_needs_nothing(self) -> None:
        clip = fine_clip(video=healthy_video(codec="vp9"))

        assert judge(clip).outcome == "unchanged"


class TestSoundRewrite:
    def test_provider_aac_becomes_pcm_at_the_project_rate_for_the_length_of_the_picture(
        self,
    ) -> None:
        found = judge(provider_clip())

        assert found.outcome == "prepare"
        assert found.recipe == Recipe("mov", "copy", "pcm", RATE, 2, audio_samples=SAMPLES)
        assert codes(found) == ["audio_rewrite", "video_copy"]

    def test_the_rewrite_names_what_it_found_and_what_it_will_make(self) -> None:
        found = judge(provider_clip())

        assert reasons(found, "audio_rewrite") == ("aac_audio", "audio_rate")
        assert found.actions[0].detail == (
            "aac 44100 Hz 2 ch -> pcm_s24le 48000 Hz 2 ch, 242000 samples (5.042 s)"
        )

    def test_aac_at_the_project_rate_is_still_aac(self) -> None:
        found = judge(audio_clip(codec="aac"))

        assert reasons(found, "audio_rewrite") == ("aac_audio",)

    @pytest.mark.parametrize("codec", ["mp3", "flac", "opus", "vorbis", "ac3", None])
    def test_any_other_compressed_sound_is_rewritten_for_being_no_pcm(
        self, codec: str | None
    ) -> None:
        found = judge(audio_clip(codec=codec))

        assert reasons(found, "audio_rewrite") == ("audio_codec",)

    @pytest.mark.parametrize("codec", ["pcm_s16le", "pcm_s24le", "pcm_f32le", "pcm_s16be"])
    def test_every_pcm_codec_at_the_project_rate_is_left_alone(self, codec: str) -> None:
        assert judge(audio_clip(codec=codec)).outcome == "unchanged"

    @pytest.mark.parametrize("rate", [32000, 44100, 96000, 8000])
    def test_pcm_at_another_rate_is_resampled(self, rate: int) -> None:
        found = judge(audio_clip(sample_rate=rate))

        assert reasons(found, "audio_rewrite") == ("audio_rate",)
        assert found.actions[0].detail.startswith(f"pcm_s24le {rate} Hz 2 ch -> pcm_s24le 48000")

    def test_the_project_rate_decides_what_is_another_rate(self) -> None:
        found = judge(provider_clip(), rate=44100)

        assert reasons(found, "audio_rewrite") == ("aac_audio",)
        assert found.recipe is not None
        assert found.recipe.audio_rate == 44100
        assert found.recipe.audio_samples == 222338

    def test_a_sound_much_longer_than_the_picture_is_cut_to_it(self) -> None:
        found = judge(audio_clip(duration_s=6.0))

        assert reasons(found, "audio_rewrite") == ("audio_length",)
        assert found.recipe is not None
        assert found.recipe.audio_samples == SAMPLES

    def test_a_sound_much_shorter_than_the_picture_is_padded_to_it(self) -> None:
        found = judge(audio_clip(duration_s=4.0))

        assert reasons(found, "audio_rewrite") == ("audio_length",)

    def test_a_gap_just_over_the_probe_limit_is_a_problem_and_just_under_it_is_not(self) -> None:
        over = judge(audio_clip(duration_s=5.041667 + 0.2501))
        under = judge(audio_clip(duration_s=5.041667 + 0.2499))

        assert (over.outcome, under.outcome) == ("prepare", "unchanged")

    def test_every_problem_of_the_sound_is_named_once_in_a_fixed_order(self) -> None:
        clip = audio_clip(codec="aac", sample_rate=32000, duration_s=7.0)

        assert reasons(judge(clip), "audio_rewrite") == ("aac_audio", "audio_rate", "audio_length")

    @pytest.mark.parametrize("channels", [1, 2])
    def test_mono_and_stereo_keep_their_channel_count(self, channels: int) -> None:
        found = judge(audio_clip(codec="aac", channels=channels))

        assert found.recipe is not None
        assert found.recipe.audio_channels == channels
        assert f"{channels} ch -> pcm_s24le 48000 Hz {channels} ch" in found.actions[0].detail

    def test_a_second_sound_stream_is_dropped_and_the_copy_says_so(self) -> None:
        found = judge(provider_clip(audio_streams=2))

        warning = found.findings[-1]
        assert (warning.level, warning.code) == ("warn", "audio_streams_dropped")
        assert "2 sound streams and only the first is kept" in warning.message

    def test_a_clip_with_one_sound_stream_gets_no_such_warning(self) -> None:
        found = judge(provider_clip())

        assert "audio_streams_dropped" not in [finding.code for finding in found.findings]

    def test_the_probe_findings_come_before_the_warning_of_the_prepare_rules(self) -> None:
        found = judge(provider_clip(audio_streams=2))

        assert [finding.code for finding in found.findings] == [
            "aac_audio",
            "audio_rate",
            "audio_streams_dropped",
        ]


class TestSilence:
    def test_a_clip_without_sound_gets_stereo_silence_for_the_length_of_the_picture(self) -> None:
        found = judge(silent_clip())

        assert found.outcome == "prepare"
        assert found.recipe == Recipe("mov", "copy", "silence", RATE, 2, audio_samples=SAMPLES)
        assert codes(found) == ["silence_add", "video_copy"]
        assert reasons(found, "silence_add") == ("no_audio",)
        assert found.actions[0].detail == "stereo silence at 48000 Hz, 242000 samples (5.042 s)"

    def test_the_silence_follows_the_project_rate(self) -> None:
        found = judge(silent_clip(), rate=44100)

        assert found.recipe is not None
        assert (found.recipe.audio_rate, found.recipe.audio_samples) == (44100, 222338)

    def test_a_silent_clip_needs_no_sound_stream_when_silence_is_left(self) -> None:
        found = judge(
            silent_clip(video=healthy_video(avg_frame_rate=Rate(239, 10))), silence="leave"
        )

        assert found.recipe == Recipe("mov", "prores", "none", RATE, 0, fps=Rate(24, 1))
        assert codes(found) == ["video_transcode"]

    def test_silence_is_added_to_a_drifted_silent_clip_too(self) -> None:
        found = judge(silent_clip(video=healthy_video(avg_frame_rate=Rate(239, 10))))

        assert found.recipe == Recipe(
            "mov", "prores", "silence", RATE, 2, audio_samples=SAMPLES, fps=Rate(24, 1)
        )
        assert codes(found) == ["silence_add", "video_transcode"]

    def test_a_clip_that_must_have_sound_is_refused_and_not_given_silence(self) -> None:
        found = judge(silent_clip(), audio_content="speech_lipsync")

        assert found.outcome == "refused"
        assert found.reason_code == "audio_missing"
        assert found.recipe is None

    def test_a_clip_that_may_be_silent_gets_no_warning_about_streams(self) -> None:
        found = judge(silent_clip())

        assert "audio_streams_dropped" not in [finding.code for finding in found.findings]


class TestFrameRateDrift:
    def test_a_drifted_clip_with_good_sound_is_transcoded_and_keeps_its_sound(self) -> None:
        found = judge(drifted_clip())

        assert found.outcome == "prepare"
        assert found.recipe == Recipe("mov", "prores", "keep", RATE, 2, fps=Rate(24, 1))
        assert codes(found) == ["video_transcode"]
        assert reasons(found, "video_transcode") == ("frame_rate_drift",)

    def test_a_kept_sound_that_states_no_channel_count_is_recorded_with_none(self) -> None:
        found = judge(drifted_clip(audio=healthy_audio(channels=None)))

        assert found.recipe is not None
        assert (found.recipe.audio, found.recipe.audio_channels) == ("keep", 0)

    def test_the_transcode_names_the_rates_and_the_frames_it_started_from(self) -> None:
        found = judge(drifted_clip())

        assert found.actions[0].detail == (
            "constant 24 fps in ProRes 422; the average was 23.900 fps and the file had 121 frames"
        )

    def test_the_constant_rate_is_the_nominal_one_as_an_exact_fraction(self) -> None:
        video = healthy_video(r_frame_rate=Rate(30000, 1001), avg_frame_rate=Rate(29, 1))

        found = judge(drifted_clip(video=video))

        assert found.recipe is not None
        assert found.recipe.fps == Rate(30000, 1001)

    def test_a_drifted_clip_with_aac_gets_both_fixes(self) -> None:
        clip = drifted_clip(audio=healthy_audio(codec="aac", sample_rate=44100))

        found = judge(clip)

        assert found.recipe == Recipe(
            "mov", "prores", "pcm", RATE, 2, audio_samples=SAMPLES, fps=Rate(24, 1)
        )
        assert codes(found) == ["audio_rewrite", "video_transcode"]

    @pytest.mark.parametrize("codec", ["vp9", "av1", "theora"])
    def test_a_picture_codec_outside_the_copy_list_is_no_problem_when_it_is_transcoded_anyway(
        self, codec: str
    ) -> None:
        clip = drifted_clip(video=healthy_video(codec=codec, avg_frame_rate=Rate(239, 10)))

        assert judge(clip).outcome == "prepare"

    def test_a_clip_that_the_gate_calls_drifted_but_gives_no_nominal_rate_is_copied(self) -> None:
        video = healthy_video(r_frame_rate=None)
        rules = PrepareRules(_FixedFindings(QcFinding("warn", "frame_rate_drift", "drifted")))

        found = rules.judge(fine_clip(video=video, audio=None, audio_streams=0), job())

        assert found.recipe is not None
        assert (found.recipe.video, found.recipe.fps) == ("copy", None)

    def test_the_frames_of_a_clip_that_states_none_are_reported_as_unknown(self) -> None:
        video = healthy_video(avg_frame_rate=Rate(239, 10), frames=None, frames_claimed=None)
        rules = PrepareRules(_FixedFindings(QcFinding("warn", "frame_rate_drift", "drifted")))

        found = rules.judge(fine_clip(video=video), job())

        assert found.actions[0].detail.endswith("the file had unknown frames")

    def test_an_average_rate_the_file_does_not_state_is_reported_as_unknown(self) -> None:
        rules = PrepareRules(_FixedFindings(QcFinding("warn", "frame_rate_drift", "drifted")))
        video = healthy_video(avg_frame_rate=None)

        found = rules.judge(fine_clip(video=video), job())

        assert found.actions[0].detail.startswith("constant 24 fps in ProRes 422; the average was")
        assert "unknown fps" in found.actions[0].detail


class TestPictureCopy:
    def test_the_picture_is_copied_with_its_frame_count_named(self) -> None:
        found = judge(provider_clip())

        assert reasons(found, "video_copy") == ("mov_container",)
        assert found.actions[-1].detail == "h264 picture copied into a MOV file, 121 frames kept"

    def test_hevc_is_copied_with_the_tag_apple_players_read(self) -> None:
        clip = provider_clip(video=healthy_video(codec="hevc"))

        found = judge(clip)

        assert found.recipe is not None
        assert (found.recipe.video, found.recipe.hevc_tag) == ("copy", True)

    @pytest.mark.parametrize("codec", ["h264", "prores", "dnxhd", "mjpeg", "mpeg4", "mpeg2video"])
    def test_the_other_codecs_a_mov_holds_are_copied_without_the_tag(self, codec: str) -> None:
        clip = provider_clip(video=healthy_video(codec=codec))

        found = judge(clip)

        assert found.recipe is not None
        assert (found.recipe.video, found.recipe.hevc_tag) == ("copy", False)

    def test_a_drifted_hevc_clip_is_transcoded_and_needs_no_tag(self) -> None:
        video = healthy_video(codec="hevc", avg_frame_rate=Rate(239, 10))

        found = judge(drifted_clip(video=video))

        assert found.recipe is not None
        assert (found.recipe.video, found.recipe.hevc_tag) == ("prores", False)

    def test_a_picture_without_a_stated_frame_count_is_copied_all_the_same(self) -> None:
        clip = provider_clip(video=healthy_video(frames=None, frames_claimed=None))

        found = PrepareRules(_FixedFindings()).judge(clip, job())

        assert found.actions[-1].detail.endswith("unknown frames kept")

    def test_a_picture_without_a_stated_codec_is_refused_not_copied(self) -> None:
        clip = provider_clip(video=healthy_video(codec=None))

        found = judge(clip)

        assert found.reason_code == "video_codec"
        assert (
            found.reason
            == "the picture states no codec, so a copy into a MOV file cannot be promised"
        )


class TestRefusals:
    @pytest.mark.parametrize("codec", ["vp9", "av1", "theora", "vp8"])
    def test_a_picture_codec_outside_the_copy_list_is_refused_by_name_when_a_copy_is_needed(
        self, codec: str
    ) -> None:
        found = judge(provider_clip(video=healthy_video(codec=codec)))

        assert found.outcome == "refused"
        assert found.reason_code == "video_codec"
        assert found.reason == (
            f"the picture is '{codec}', which dvr-prepare does not copy into a MOV file "
            "(it copies dnxhd, h264, hevc, mjpeg, mpeg2video, mpeg4, prores); "
            "re-encoding is not offered"
        )
        assert (found.actions, found.recipe) == ((), None)

    @pytest.mark.parametrize("channels", [3, 6, 8])
    def test_a_sound_with_more_than_two_channels_is_refused_when_it_must_be_rewritten(
        self, channels: int
    ) -> None:
        found = judge(provider_clip(audio=healthy_audio(codec="aac", channels=channels)))

        assert found.outcome == "refused"
        assert found.reason_code == "audio_channels"
        assert found.reason == (
            f"the sound has {channels} channels; dvr-prepare converts mono and stereo, "
            "and surround needs a channel map made by hand"
        )

    @pytest.mark.parametrize(
        ("facts", "code"),
        [
            (provider_clip(video=healthy_video(codec="vp9")), "video_codec"),
            (provider_clip(audio=healthy_audio(codec="aac", channels=6)), "audio_channels"),
        ],
    )
    def test_a_refusal_for_the_codec_or_the_channels_keeps_the_findings_of_the_probe(
        self, facts: MediaFacts, code: str
    ) -> None:
        found = judge(facts)

        assert found.reason_code == code
        assert "aac_audio" in [finding.code for finding in found.findings]

    def test_a_sound_that_states_no_channel_count_is_refused_when_it_must_be_rewritten(
        self,
    ) -> None:
        found = judge(provider_clip(audio=healthy_audio(codec="aac", channels=None)))

        assert found.reason_code == "audio_channels"
        assert found.reason == "the sound states no channel count, so it cannot be converted"

    def test_the_codec_is_judged_before_the_channels(self) -> None:
        clip = provider_clip(
            video=healthy_video(codec="vp9"), audio=healthy_audio(codec="aac", channels=6)
        )

        assert judge(clip).reason_code == "video_codec"

    @pytest.mark.parametrize(
        ("facts", "code"),
        [
            (sound_file(), "no_video"),
            (
                healthy_media(
                    video=None, video_streams=0, audio=None, audio_streams=0, kind="none"
                ),
                "no_video",
            ),
            (fine_clip(video=healthy_video(frames=0, frames_claimed=0)), "no_frames"),
            (fine_clip(video=healthy_video(frames=None, frames_claimed=None)), "no_frames"),
        ],
        ids=["sound only", "nothing at all", "no frames", "frames unknown"],
    )
    def test_what_the_probe_fails_is_refused_with_its_own_code_and_words(
        self, facts: MediaFacts, code: str
    ) -> None:
        found = judge(facts)

        assert found.outcome == "refused"
        assert found.reason_code == code
        assert found.reason
        assert code in [finding.code for finding in found.findings]

    def test_a_refusal_keeps_all_the_findings_of_the_probe(self) -> None:
        clip = provider_clip(video=healthy_video(frames=0, frames_claimed=0, colour_primaries=None))

        found = judge(clip)

        assert [finding.code for finding in found.findings][:1] == ["no_frames"]
        assert "colour_untagged" in [finding.code for finding in found.findings]

    def test_a_picture_file_is_refused_for_a_shot_that_is_no_still(self) -> None:
        picture = fine_clip(kind="image", audio=None, audio_streams=0)

        found = judge(picture)

        assert found.reason_code == "no_video"

    def test_a_picture_file_a_still_may_use_is_still_no_clip(self) -> None:
        picture = fine_clip(kind="image", audio=None, audio_streams=0)

        found = judge(picture, origin="still")

        assert found.reason_code == "not_a_clip"
        assert found.reason == "the image file is not a clip with a length"

    @pytest.mark.parametrize("seconds", [None, 0.0])
    def test_a_clip_with_no_length_the_gate_let_through_is_refused_not_divided(
        self, seconds: float | None
    ) -> None:
        video = healthy_video(duration_s=seconds)
        clip = fine_clip(video=video, duration_s=seconds, audio=None, audio_streams=0)

        found = PrepareRules(_FixedFindings()).judge(clip, job())

        assert found.reason_code == "not_a_clip"

    def test_a_clip_without_a_picture_the_gate_let_through_is_refused_not_unpacked(self) -> None:
        clip = fine_clip(video=None, video_streams=0)

        found = PrepareRules(_FixedFindings()).judge(clip, job())

        assert found.reason_code == "not_a_clip"


class TestSoundFiles:
    def test_a_pcm_file_at_the_project_rate_is_left_alone(self) -> None:
        assert judge(sound_file(), kind="stem").outcome == "unchanged"

    @pytest.mark.parametrize("codec", ["flac", "mp3"])
    def test_flac_and_mp3_at_the_project_rate_are_left_alone(self, codec: str) -> None:
        stem = sound_file(audio=AudioFacts(codec=codec, sample_rate=RATE, channels=2))

        assert judge(stem, kind="stem").outcome == "unchanged"

    @pytest.mark.parametrize("codec", ["flac", "mp3"])
    def test_flac_and_mp3_at_another_rate_are_converted_for_the_rate_only(self, codec: str) -> None:
        stem = sound_file(audio=AudioFacts(codec=codec, sample_rate=44100, channels=2))

        found = judge(stem, kind="stem")

        assert reasons(found, "audio_rewrite") == ("audio_rate",)

    def test_aac_at_the_project_rate_is_converted_for_the_codec_only(self) -> None:
        stem = aac_stem(audio=AudioFacts(codec="aac", sample_rate=RATE, channels=2))

        assert reasons(judge(stem, kind="stem"), "audio_rewrite") == ("audio_codec",)

    def test_aac_at_another_rate_becomes_a_wav_of_the_same_channels(self) -> None:
        found = judge(aac_stem(), kind="stem")

        assert found.outcome == "prepare"
        assert found.recipe == Recipe("wav", None, "pcm", RATE, 2)
        assert codes(found) == ["audio_rewrite"]
        assert reasons(found, "audio_rewrite") == ("audio_codec", "audio_rate")
        assert found.actions[0].detail == "aac 44100 Hz 2 ch -> pcm_s24le 48000 Hz 2 ch"

    def test_a_mono_stem_stays_mono(self) -> None:
        stem = aac_stem(audio=AudioFacts(codec="aac", sample_rate=44100, channels=1))

        found = judge(stem, kind="stem")

        assert found.recipe == Recipe("wav", None, "pcm", RATE, 1)

    def test_a_stem_that_states_no_rate_is_taken_to_need_conversion(self) -> None:
        stem = sound_file(audio=AudioFacts(codec="pcm_s24le", sample_rate=None, channels=2))

        found = judge(stem, kind="stem")

        assert reasons(found, "audio_rewrite") == ("audio_rate",)
        assert found.actions[0].detail == "pcm_s24le unknown rate 2 ch -> pcm_s24le 48000 Hz 2 ch"

    def test_a_stem_that_states_no_codec_is_named_unknown(self) -> None:
        stem = sound_file(audio=AudioFacts(codec=None, sample_rate=44100, channels=2))

        found = judge(stem, kind="stem")

        assert found.actions[0].detail.startswith("unknown codec 44100 Hz 2 ch ->")

    @pytest.mark.parametrize("channels", [3, 6, None])
    def test_a_stem_of_more_than_two_channels_is_refused_when_it_must_be_converted(
        self, channels: int | None
    ) -> None:
        stem = aac_stem(audio=AudioFacts(codec="aac", sample_rate=44100, channels=channels))

        found = judge(stem, kind="stem")

        assert (found.outcome, found.reason_code) == ("refused", "audio_channels")

    def test_a_surround_stem_that_needs_nothing_is_left_alone(self) -> None:
        stem = sound_file(audio=AudioFacts(codec="pcm_s24le", sample_rate=RATE, channels=6))

        assert judge(stem, kind="stem").outcome == "unchanged"

    @pytest.mark.parametrize("make", [fine_clip, silent_clip])
    def test_a_stem_that_is_a_video_is_refused(self, make: Any) -> None:  # noqa: ANN401
        found = judge(make(), kind="stem")

        assert found.reason_code == "not_audio"
        assert found.reason == "a stem must be a sound file, this is a video file"

    def test_a_stem_with_no_streams_at_all_is_refused(self) -> None:
        empty = MediaFacts(path=sound_file().path, kind="none")

        assert judge(empty, kind="stem").reason_code == "not_audio"

    def test_a_second_sound_stream_of_a_converted_stem_is_dropped_with_a_warning(self) -> None:
        found = judge(aac_stem(audio_streams=2), kind="stem")

        assert [finding.code for finding in found.findings] == ["audio_streams_dropped"]

    def test_a_stem_gets_no_probe_findings(self) -> None:
        found = judge(aac_stem(), kind="stem")

        assert found.findings == ()

    def test_a_plain_file_that_is_sound_is_judged_like_a_stem(self) -> None:
        found = judge(aac_stem(), kind="file")

        assert found.recipe == Recipe("wav", None, "pcm", RATE, 2)

    def test_a_plain_file_that_is_a_clip_is_judged_like_a_shot(self) -> None:
        found = judge(provider_clip(), kind="file")

        assert found.recipe == Recipe("mov", "copy", "pcm", RATE, 2, audio_samples=SAMPLES)


class TestJob:
    def test_it_carries_what_the_gate_is_asked(self) -> None:
        asked = Job("shot", 44100, audio_content="ambience", origin="footage").expectation

        assert asked == Expectation(audio_rate=44100, audio_content="ambience", origin="footage")

    def test_a_job_leaves_the_plan_length_unasked(self) -> None:
        assert Job("shot", RATE).expectation.planned_s is None

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"kind": "clip"}, "kind must be one of shot, stem, file"),
            ({"silence": "mute"}, "silence must be one of add, leave"),
            ({"rate": 0}, "^rate must be a whole number, 1 or more"),
            ({"rate": -48000}, "^rate must be a whole number, 1 or more"),
            ({"rate": 48000.5}, "^rate must be a whole number, 1 or more"),
            ({"rate": True}, "^rate must be a whole number, 1 or more"),
            ({"audio_content": "music"}, "audio_content must be one of none, ambience"),
            ({"origin": "stock"}, "origin must be one of generated, footage, title, still"),
        ],
    )
    def test_a_job_that_makes_no_sense_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            job(**changes)


class TestJudgeCall:
    @pytest.mark.parametrize("kind", ["shot", "stem", "file"])
    @pytest.mark.parametrize("facts", [None, "clip.mov", {"kind": "video"}])
    def test_facts_that_are_no_media_facts_are_refused(self, facts: object, kind: str) -> None:
        with pytest.raises(ValueError, match=r"^facts must be a MediaFacts"):
            PrepareRules().judge(facts, job(kind=kind))  # type: ignore[arg-type]

    @pytest.mark.parametrize("given", [None, "shot", Expectation()])
    def test_a_job_that_is_no_job_is_refused(self, given: object) -> None:
        with pytest.raises(ValueError, match="job must be a Job"):
            PrepareRules().judge(fine_clip(), given)  # type: ignore[arg-type]

    def test_the_verdicts_are_logged_with_the_file_name_and_the_reason(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.prepare_rules")

        judge(provider_clip())
        judge(provider_clip(video=healthy_video(codec="vp9")))
        judge(fine_clip())

        assert [
            record.getMessage() for record in caplog.records if record.levelno == logging.INFO
        ] == [
            "shot 's1.mp4': prepare (audio_rewrite, video_copy)",
            "shot 's1.mp4': refused (video_codec)",
            "shot 's1.mov': unchanged",
        ]

    def test_a_refusal_is_logged_as_a_warning_with_its_reason(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.prepare_rules")

        judge(provider_clip(video=healthy_video(codec="vp9")))

        assert [record.getMessage() for record in caplog.records] == [
            "refused: video_codec: the picture is 'vp9', which dvr-prepare does not copy into "
            "a MOV file (it copies dnxhd, h264, hevc, mjpeg, mpeg2video, mpeg4, prores); "
            "re-encoding is not offered"
        ]

    def test_judging_does_not_change_the_facts_it_is_given(self) -> None:
        facts = provider_clip()
        before = replace(facts)

        judge(facts)

        assert facts == before


class TestJudgement:
    def test_a_verdict_is_a_plain_value(self) -> None:
        found = Judgement("refused", reason="x", reason_code="y")

        assert (found.actions, found.recipe, found.findings) == ((), None, ())
        assert isinstance(Action("video_copy", ("mov_container",), "x"), Action)
