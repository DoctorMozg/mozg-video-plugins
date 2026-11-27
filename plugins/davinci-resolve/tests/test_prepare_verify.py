"""What dvr-prepare checks in a file it has just made, before the file gets its name."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any, ClassVar

import pytest
from dvrkit.prepare_model import Recipe
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts, Rate
from prepare_docs import (
    SAMPLES,
    aac_stem,
    copy_recipe,
    drifted_clip,
    made_copy,
    made_prores,
    made_wav,
    prores_recipe,
    provider_clip,
    silent_clip,
    wav_recipe,
)
from prepare_verify_docs import (
    coded,
    in_picture,
    in_sound,
    messages,
    unmeasured,
    verdict,
    without_picture_length,
)

CORRECT = [
    pytest.param(provider_clip(), copy_recipe(), made_copy(), id="copy"),
    pytest.param(silent_clip(), copy_recipe(audio="silence"), made_copy(), id="silence"),
    pytest.param(
        silent_clip(),
        copy_recipe(audio="none", audio_samples=None, audio_channels=0),
        replace(made_copy(), audio=None, audio_streams=0),
        id="no sound",
    ),
    pytest.param(drifted_clip(), prores_recipe(), made_prores(), id="prores"),
    pytest.param(aac_stem(), wav_recipe(), made_wav(), id="wav"),
]


class TestAFileThatKeepsItsPromises:
    @pytest.mark.parametrize(("before", "recipe", "after"), CORRECT)
    def test_it_draws_no_finding(
        self, before: MediaFacts, recipe: Recipe, after: MediaFacts
    ) -> None:
        assert Verifier().verify(before, recipe, after) == ()

    def test_a_transcode_beside_rewritten_sound_is_checked_for_the_samples_too(self) -> None:
        before = in_sound(drifted_clip(), codec="aac")
        recipe = prores_recipe(audio="pcm", audio_samples=SAMPLES)

        assert verdict(before, recipe, made_prores()) == []

    def test_it_logs_what_it_found(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.prepare_verify")
        after = in_picture(made_copy(), frames=120)

        Verifier().verify(provider_clip(), copy_recipe(), after)

        assert [record.getMessage() for record in caplog.records] == [
            "checked 's1.mov': 1 failed, 0 warned"
        ]


class TestInputs:
    @pytest.mark.parametrize(
        ("before", "recipe", "after"),
        [
            ("s1.mov", copy_recipe(), made_copy()),
            (provider_clip(), None, made_copy()),
            (provider_clip(), copy_recipe(), "s1.mov"),
        ],
        ids=["before", "recipe", "after"],
    )
    def test_a_value_of_the_wrong_kind_is_refused(
        self,
        before: Any,  # noqa: ANN401
        recipe: Any,  # noqa: ANN401
        after: Any,  # noqa: ANN401
    ) -> None:
        with pytest.raises(ValueError, match="must be"):
            Verifier().verify(before, recipe, after)

    def test_a_picture_recipe_needs_a_source_with_a_picture(self) -> None:
        with pytest.raises(ValueError, match="needs a source with a picture"):
            Verifier().verify(aac_stem(), copy_recipe(), made_copy())

    def test_a_recipe_that_keeps_the_sound_needs_a_source_with_sound(self) -> None:
        with pytest.raises(ValueError, match="keeps the sound needs a source with sound"):
            Verifier().verify(silent_clip(), prores_recipe(), made_prores())


class TestPictureOfACopy:
    def test_a_made_file_without_a_picture_fails(self) -> None:
        after = replace(made_copy(), video=None, video_streams=0)

        assert verdict(provider_clip(), copy_recipe(), after) == [("fail", "prepared_picture")]
        assert messages(provider_clip(), copy_recipe(), after) == ["the made file has no picture"]

    def test_a_changed_codec_fails_naming_both(self) -> None:
        after = in_picture(made_copy(), codec="mpeg4")

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_picture", "the picture codec changed from 'h264' to 'mpeg4'")
        ]

    @pytest.mark.parametrize(
        ("changes", "now"),
        [
            ({"width": 1280, "height": 720}, "1280x720"),
            ({"width": 1280}, "1280x1080"),
            ({"height": 720}, "1920x720"),
            ({"width": None}, "?x1080"),
            ({"height": None}, "1920x?"),
        ],
    )
    def test_a_changed_size_fails_naming_both_and_showing_an_unknown_side_as_a_question_mark(
        self, changes: dict[str, Any], now: str
    ) -> None:
        after = in_picture(made_copy(), **changes)

        assert verdict(provider_clip(), copy_recipe(), after) == [("fail", "prepared_size")]
        assert messages(provider_clip(), copy_recipe(), after) == [
            f"the picture size changed from 1920x1080 to {now}"
        ]

    @pytest.mark.parametrize("frames", [120, 122, 0])
    def test_a_copy_keeps_every_frame_and_not_one_more_or_less(self, frames: int) -> None:
        after = in_picture(made_copy(), frames=frames)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_frames", f"the made file has {frames} frames, the source had 121")
        ]

    def test_a_count_that_cannot_be_read_back_fails(self) -> None:
        after = in_picture(made_copy(), frames=None)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_frames", "the made file states no frame count, so it cannot be confirmed")
        ]

    def test_a_source_whose_count_was_never_known_cannot_be_held_to_it(self) -> None:
        before = in_picture(provider_clip(), frames=None)

        assert verdict(before, copy_recipe(), in_picture(made_copy(), frames=77)) == []

    def test_two_pictures_in_the_made_file_fail(self) -> None:
        after = replace(made_copy(), video_streams=2)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_picture", "the made file has 2 pictures, one was promised")
        ]


class TestPictureOfATranscode:
    BEFORE = drifted_clip()
    RECIPE = prores_recipe()

    @pytest.mark.parametrize("frames", [120, 121, 122])
    def test_the_count_may_be_one_off_the_length_times_the_rate(self, frames: int) -> None:
        after = in_picture(made_prores(), frames=frames)

        assert verdict(self.BEFORE, self.RECIPE, after) == []

    @pytest.mark.parametrize("frames", [119, 0])
    def test_a_count_further_below_fails_saying_what_the_length_gives(self, frames: int) -> None:
        after = in_picture(made_prores(), frames=frames)

        assert coded(self.BEFORE, self.RECIPE, after) == [
            (
                "prepared_frames",
                f"the made file has {frames} frames, 121 follow from 5.042 s at 24/1 fps",
            )
        ]
        assert verdict(self.BEFORE, self.RECIPE, after) == [("fail", "prepared_frames")]

    @pytest.mark.parametrize("frames", [123, 242])
    def test_a_count_further_above_is_only_a_warning_as_the_last_frame_may_be_held(
        self, frames: int
    ) -> None:
        after = in_picture(made_prores(), frames=frames)

        assert coded(self.BEFORE, self.RECIPE, after) == [
            (
                "prepared_frames",
                f"the made file has {frames} frames, 121 follow from 5.042 s at 24/1 fps; "
                "the source may hold its last frame longer",
            )
        ]
        assert verdict(self.BEFORE, self.RECIPE, after) == [("warn", "prepared_frames")]

    def test_the_expected_count_is_the_nearest_whole_frame(self) -> None:
        before = in_picture(self.BEFORE, duration_s=5.04)
        after = in_picture(made_prores(), frames=122)

        assert verdict(before, self.RECIPE, after) == []

    def test_the_count_is_held_to_the_length_of_the_source_and_not_to_the_made_files_own(
        self,
    ) -> None:
        after = in_picture(made_prores(), duration_s=9.0)

        assert verdict(self.BEFORE, self.RECIPE, after) == []

    def test_a_count_that_cannot_be_read_back_fails(self) -> None:
        after = in_picture(made_prores(), frames=None)

        assert coded(self.BEFORE, self.RECIPE, after) == [
            ("prepared_frames", "the made file states no frame count, so it cannot be confirmed")
        ]

    def test_a_source_with_no_length_cannot_be_held_to_a_count(self) -> None:
        assert verdict(without_picture_length(self.BEFORE), self.RECIPE, made_prores()) == []

    def test_the_picture_must_be_prores(self) -> None:
        after = in_picture(made_prores(), codec="h264")

        assert coded(self.BEFORE, self.RECIPE, after) == [
            ("prepared_picture", "the picture is 'h264', ProRes was promised")
        ]

    def test_the_picture_must_have_the_format_the_command_asked_for(self) -> None:
        after = in_picture(made_prores(), pix_fmt="yuv420p")

        assert coded(self.BEFORE, self.RECIPE, after) == [
            (
                "prepared_picture",
                "the picture format is 'yuv420p', 'yuv422p10le' was promised",
            )
        ]

    @pytest.mark.parametrize(
        "changes",
        [
            {"r_frame_rate": Rate(30, 1)},
            {"avg_frame_rate": Rate(239, 10)},
            {"r_frame_rate": None, "avg_frame_rate": None},
        ],
        ids=["nominal", "average", "unknown"],
    )
    def test_the_rate_must_be_constant_and_the_promised_one(self, changes: dict[str, Any]) -> None:
        after = in_picture(made_prores(), **changes)

        assert verdict(self.BEFORE, self.RECIPE, after) == [("fail", "prepared_frame_rate")]

    def test_the_rate_message_names_both_figures_and_the_promise(self) -> None:
        after = in_picture(made_prores(), avg_frame_rate=Rate(239, 10))

        assert messages(self.BEFORE, self.RECIPE, after) == [
            "the made file runs at 24/1 (average 239/10) fps, a constant 24/1 was promised"
        ]

    def test_a_rate_the_file_does_not_state_is_called_unknown(self) -> None:
        after = in_picture(made_prores(), r_frame_rate=None, avg_frame_rate=None)

        assert messages(self.BEFORE, self.RECIPE, after) == [
            "the made file runs at unknown (average unknown) fps, a constant 24/1 was promised"
        ]

    def test_a_rate_of_the_ntsc_kind_is_held_to_its_exact_fraction(self) -> None:
        recipe = prores_recipe(fps=Rate(30000, 1001))
        after = in_picture(
            made_prores(), r_frame_rate=Rate(30000, 1001), avg_frame_rate=Rate(30, 1)
        )

        assert verdict(
            self.BEFORE, recipe, in_picture(after, avg_frame_rate=Rate(30000, 1001))
        ) == [("fail", "prepared_frames")]
        assert verdict(self.BEFORE, recipe, after) == [
            ("fail", "prepared_frames"),
            ("fail", "prepared_frame_rate"),
        ]


class TestColour:
    @pytest.mark.parametrize(
        ("field", "word"),
        [
            ("colour_primaries", "primaries"),
            ("colour_transfer", "transfer"),
            ("colour_space", "matrix"),
        ],
    )
    @pytest.mark.parametrize("recipe", [copy_recipe, prores_recipe], ids=["copy", "prores"])
    def test_a_changed_tag_fails_naming_which_one(
        self,
        field: str,
        word: str,
        recipe: Any,  # noqa: ANN401
    ) -> None:
        before = provider_clip() if recipe is copy_recipe else drifted_clip()
        after = in_picture(
            made_copy() if recipe is copy_recipe else made_prores(), **{field: "smpte170m"}
        )

        assert coded(before, recipe(), after) == [
            ("prepared_colour", f"the colour {word} changed from 'bt709' to 'smpte170m'")
        ]

    def test_a_tag_that_was_never_there_stays_absent(self) -> None:
        before = in_picture(provider_clip(), colour_primaries=None)
        after = in_picture(made_copy(), colour_primaries=None)

        assert verdict(before, copy_recipe(), after) == []

    def test_a_copy_must_keep_the_range_tag_too(self) -> None:
        after = in_picture(made_copy(), colour_range=None)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_colour", "the colour range changed from 'tv' to None")
        ]

    def test_a_transcode_may_lose_the_range_tag_without_a_word_when_it_was_limited(self) -> None:
        assert verdict(drifted_clip(), prores_recipe(), made_prores()) == []

    def test_a_full_range_source_gets_a_warning_that_its_levels_were_rescaled(self) -> None:
        before = in_picture(drifted_clip(), colour_range="pc")

        assert verdict(before, prores_recipe(), made_prores()) == [
            ("warn", "colour_range_rescaled")
        ]
        assert messages(before, prores_recipe(), made_prores()) == [
            "the source was tagged as full range; ProRes carries no range tag, and ffmpeg "
            "rescaled the levels to the limited range it assumes, which keeps the look"
        ]

    def test_a_full_range_copy_needs_no_warning(self) -> None:
        before = in_picture(provider_clip(), colour_range="pc")
        after = in_picture(made_copy(), colour_range="pc")

        assert verdict(before, copy_recipe(), after) == []


class TestSoundWrittenAsPcm:
    def test_the_made_file_must_have_sound(self) -> None:
        after = replace(made_copy(), audio=None, audio_streams=0)

        assert messages(provider_clip(), copy_recipe(), after) == ["the made file has no sound"]

    @pytest.mark.parametrize(
        ("changes", "found"),
        [
            ({"codec": "aac"}, "'aac' 48000 Hz 2 ch"),
            ({"sample_rate": 44100}, "'pcm_s24le' 44100 Hz 2 ch"),
            ({"channels": 1}, "'pcm_s24le' 48000 Hz 1 ch"),
            ({"codec": None}, "None 48000 Hz 2 ch"),
            ({"sample_rate": None}, "'pcm_s24le' unknown rate 2 ch"),
            ({"channels": None}, "'pcm_s24le' 48000 Hz unknown channels"),
        ],
    )
    def test_its_format_must_be_the_promised_one(self, changes: dict[str, Any], found: str) -> None:
        after = in_sound(made_copy(), **changes)

        assert messages(provider_clip(), copy_recipe(), after) == [
            f"the sound is {found}, pcm_s24le 48000 Hz 2 ch was promised"
        ]

    @pytest.mark.parametrize("samples", [SAMPLES - 1, SAMPLES, SAMPLES + 1])
    def test_its_length_may_be_one_sample_off(self, samples: int) -> None:
        after = in_sound(made_copy(), duration_s=samples / 48000)

        assert verdict(provider_clip(), copy_recipe(), after) == []

    @pytest.mark.parametrize("samples", [SAMPLES - 2, SAMPLES + 2, SAMPLES - 4800, 0])
    def test_its_length_two_samples_off_fails(self, samples: int) -> None:
        after = in_sound(made_copy(), duration_s=samples / 48000)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_sound_length", f"the sound has {samples} samples, {SAMPLES} were promised")
        ]

    def test_a_length_the_file_does_not_state_fails(self) -> None:
        after = unmeasured(made_copy())

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_sound_length", "the made file states no length for its sound")
        ]

    def test_the_length_is_counted_at_the_promised_rate(self) -> None:
        recipe = copy_recipe(audio_rate=44100, audio_samples=44100)
        after = in_picture(in_sound(made_copy(), sample_rate=44100, duration_s=1.0), duration_s=1.0)

        assert verdict(provider_clip(), recipe, after) == []

    def test_a_second_sound_stream_fails(self) -> None:
        after = replace(made_copy(), audio_streams=2)

        assert coded(provider_clip(), copy_recipe(), after) == [
            ("prepared_sound", "the made file has 2 sound streams, one was promised")
        ]

    def test_silence_is_held_to_the_same_promises(self) -> None:
        after = in_sound(made_copy(), duration_s=1.0)

        assert verdict(silent_clip(), copy_recipe(audio="silence"), after) == [
            ("fail", "prepared_sound_length")
        ]


class TestSoundThatIsKept:
    BEFORE = drifted_clip()
    RECIPE = prores_recipe()

    @pytest.mark.parametrize(
        "changes", [{"codec": "pcm_s16le"}, {"sample_rate": 44100}, {"channels": 1}]
    )
    def test_the_made_file_must_have_the_very_same_sound(self, changes: dict[str, Any]) -> None:
        after = in_sound(made_prores(), **changes)

        assert verdict(self.BEFORE, self.RECIPE, after) == [("fail", "prepared_sound")]

    def test_the_message_names_the_old_and_the_new_sound(self) -> None:
        after = in_sound(made_prores(), sample_rate=44100)

        assert messages(self.BEFORE, self.RECIPE, after) == [
            "the sound changed from 'pcm_s24le' 48000 Hz 2 ch to 'pcm_s24le' 44100 Hz 2 ch"
        ]

    @pytest.mark.parametrize("change", [-0.25, 0.0, 0.25])
    def test_its_length_may_move_by_the_quarter_second_the_probe_allows(
        self, change: float
    ) -> None:
        after = in_sound(made_prores(), duration_s=5.041667 + change)

        assert verdict(self.BEFORE, self.RECIPE, after) == []

    @pytest.mark.parametrize("change", [-0.26, 0.26, -1.5])
    def test_a_length_that_moved_more_fails_naming_both(self, change: float) -> None:
        after = in_sound(made_prores(), duration_s=5.041667 + change)

        assert messages(self.BEFORE, self.RECIPE, after) == [
            f"the sound is {5.041667 + change:.3f} s long, the source's was 5.042 s"
        ]

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            (unmeasured(drifted_clip()), made_prores()),
            (drifted_clip(), unmeasured(made_prores())),
        ],
        ids=["source", "made file"],
    )
    def test_a_length_that_cannot_be_compared_fails(
        self, before: MediaFacts, after: MediaFacts
    ) -> None:
        assert coded(before, self.RECIPE, after) == [
            (
                "prepared_sound_length",
                "a length of the sound is not stated, so it cannot be compared",
            )
        ]

    def test_a_made_file_that_lost_its_sound_fails(self) -> None:
        after = replace(made_prores(), audio=None, audio_streams=0)

        assert messages(self.BEFORE, self.RECIPE, after) == ["the made file has no sound"]


class TestNoSoundPromised:
    RECIPE = copy_recipe(audio="none", audio_samples=None, audio_channels=0)

    def test_sound_in_the_made_file_fails(self) -> None:
        assert coded(silent_clip(), self.RECIPE, made_copy()) == [
            ("prepared_sound", "the made file has 1 sound stream(s), none was promised")
        ]


class TestSoundFile:
    def test_a_file_without_sound_fails(self) -> None:
        after = replace(made_wav(), audio=None, audio_streams=0)

        assert messages(aac_stem(), wav_recipe(), after) == ["the made file has no sound"]

    @pytest.mark.parametrize(
        "changes", [{"codec": "pcm_s16le"}, {"sample_rate": 44100}, {"channels": 1}]
    )
    def test_its_format_must_be_the_promised_one(self, changes: dict[str, Any]) -> None:
        after = in_sound(made_wav(), **changes)

        assert verdict(aac_stem(), wav_recipe(), after) == [("fail", "prepared_sound")]

    @pytest.mark.parametrize("change", [0.0, 0.02, -0.25, 0.25])
    def test_codec_delay_and_padding_move_the_length_but_not_beyond_the_probes_limit(
        self, change: float
    ) -> None:
        after = in_sound(made_wav(), duration_s=3.0 + change)

        assert verdict(aac_stem(), wav_recipe(), after) == []

    @pytest.mark.parametrize("change", [0.3, -0.3, -3.0])
    def test_a_length_that_moved_more_fails(self, change: float) -> None:
        after = in_sound(made_wav(), duration_s=3.0 + change)

        assert verdict(aac_stem(), wav_recipe(), after) == [("fail", "prepared_sound_length")]

    def test_the_stem_of_a_mono_file_is_held_to_one_channel(self) -> None:
        recipe = wav_recipe(audio_channels=1)

        assert verdict(aac_stem(), recipe, made_wav()) == [("fail", "prepared_sound")]


class TestContainerTags:
    TAGS: ClassVar[dict[str, str]] = {
        "AIGC": '{"Label":"1"}',
        "title": "Shot",
        "encoder": "Lavf60",
        "major_brand": "isom",
        "minor_version": "512",
        "compatible_brands": "isomiso2",
    }

    def tagged(self, **after: Any) -> list[str]:  # noqa: ANN401
        before = provider_clip(tags=self.TAGS)
        return messages(before, copy_recipe(), made_copy(**after))

    def test_tags_that_arrive_unchanged_draw_no_finding(self) -> None:
        assert self.tagged(tags=self.TAGS) == []

    def test_the_tags_a_remux_writes_itself_do_not_count(self) -> None:
        assert self.tagged(tags={"AIGC": '{"Label":"1"}', "title": "Shot"}) == []

    def test_a_tag_a_remux_writes_is_one_whatever_its_case(self) -> None:
        before = provider_clip(tags={"ENCODER": "Lavf60", "Major_Brand": "isom"})

        assert messages(before, copy_recipe(), made_copy(tags={})) == []

    def test_a_tag_that_is_gone_is_a_warning_naming_it(self) -> None:
        assert self.tagged(tags={"title": "Shot"}) == [
            "container tags that the MOV file does not carry: 'AIGC'"
        ]

    def test_a_tag_that_changed_its_value_counts_as_lost(self) -> None:
        assert self.tagged(tags={"AIGC": "other", "title": "Shot"}) == [
            "container tags that the MOV file does not carry: 'AIGC'"
        ]

    def test_names_are_compared_without_regard_to_case(self) -> None:
        assert self.tagged(tags={"aigc": '{"Label":"1"}', "Title": "Shot"}) == []

    def test_it_is_a_warning_and_not_a_failure(self) -> None:
        before = provider_clip(tags=self.TAGS)

        assert verdict(before, copy_recipe(), made_copy()) == [("warn", "container_tags_lost")]

    def test_more_than_five_lost_tags_are_shown_five_and_counted(self) -> None:
        many = {f"t{number}": "x" for number in range(8)}
        found = messages(provider_clip(tags=many), copy_recipe(), made_copy())

        assert found == [
            "container tags that the MOV file does not carry: "
            "'t0', 't1', 't2', 't3', 't4' and 3 more"
        ]

    def test_lost_tags_are_listed_in_alphabetical_order(self) -> None:
        many = {"zeta": "1", "alpha": "1", "mid": "1"}

        assert messages(provider_clip(tags=many), copy_recipe(), made_copy()) == [
            "container tags that the MOV file does not carry: 'alpha', 'mid', 'zeta'"
        ]

    def test_exactly_five_lost_tags_are_all_shown_and_none_is_left_to_count(self) -> None:
        five = {f"t{number}": "x" for number in range(5)}

        assert messages(provider_clip(tags=five), copy_recipe(), made_copy()) == [
            "container tags that the MOV file does not carry: 't0', 't1', 't2', 't3', 't4'"
        ]

    def test_a_hostile_tag_name_cannot_break_the_line(self) -> None:
        hostile = {"a\nb\x1b[31m" + "x" * 300: "v"}
        found = messages(provider_clip(tags=hostile), copy_recipe(), made_copy())

        assert len(found) == 1
        assert "\n" not in found[0]
        assert "\x1b" not in found[0]
        assert len(found[0]) < 200

    def test_a_sound_file_is_named_a_wav_file(self) -> None:
        before = aac_stem(tags={"title": "Take 3"})

        assert messages(before, wav_recipe(), made_wav()) == [
            "container tags that the WAV file does not carry: 'title'"
        ]
