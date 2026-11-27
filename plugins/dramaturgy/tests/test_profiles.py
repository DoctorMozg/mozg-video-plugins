"""The profile model: what a generator and a voice must hold, and how profiles are looked up."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import FrozenInstanceError

import pytest
from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.profile_values import ReferenceCounts, VideoPart
from dramakit.profiles import (
    GENERATOR_ROWS,
    VOICE_ROWS,
    CameraSlot,
    GeneratorProfile,
    OutputAudio,
    OutputLength,
    Profiles,
    VoiceProfile,
)
from dramakit.profiles_media import IMAGE_ROWS, MUSIC_ROWS, ImageProfile, MusicProfile
from dramakit.rates import Rate, RatePack, Unit
from profile_docs import rows_without

pytest_plugins = ("fixtures_media_profiles",)

MakeGenerator = Callable[..., GeneratorProfile]
MakeVoice = Callable[..., VoiceProfile]
MakeImage = Callable[..., ImageProfile]
MakeMusic = Callable[..., MusicProfile]


class Counted(int):
    """An integer that is not a plain one, the way numpy integers are not."""


class TestGeneratorProfile:
    def test_a_valid_profile_keeps_its_values(self, make_generator: MakeGenerator) -> None:
        profile = make_generator()
        assert (profile.ref, profile.clip_window, profile.camera_slot) == (
            "gen-a@1",
            Band(4, 30),
            CameraSlot.TEXT,
        )

    def test_a_profile_is_read_only(self, make_generator: MakeGenerator) -> None:
        with pytest.raises(FrozenInstanceError):
            make_generator().beat_price_s = 5  # type: ignore[misc]

    def test_numbers_are_read_as_floats_and_counts_as_whole_numbers(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(scene_limit_s=60, characters_in_frame_max=3)
        assert (type(profile.scene_limit_s), type(profile.characters_in_frame_max)) == (float, int)

    def test_a_generator_without_internal_cuts_leaves_the_minimum_unset(
        self, make_generator: MakeGenerator
    ) -> None:
        assert make_generator(internal_cut_min_s=None).internal_cut_min_s is None

    def test_numbers_that_were_given_as_integers_are_kept_as_plain_ones(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(
            revision=Counted(2),
            characters_in_frame_max=Counted(3),
            in_frame_text_max_words=Counted(5),
        )
        assert [
            type(value)
            for value in (
                profile.revision,
                profile.characters_in_frame_max,
                profile.in_frame_text_max_words,
            )
        ] == [int, int, int]

    def test_the_internal_cut_minimum_is_read_as_a_float(
        self, make_generator: MakeGenerator
    ) -> None:
        assert type(make_generator(internal_cut_min_s=13).internal_cut_min_s) is float

    @pytest.mark.parametrize("name", ["seedance-2.5", "eleven_v3", "3d-gen", "a"])
    def test_a_name_may_hold_digits_dots_dashes_and_underscores(
        self, make_generator: MakeGenerator, name: str
    ) -> None:
        assert make_generator(name=name).name == name

    @pytest.mark.parametrize("row_id", ["clip_window", "a1", "tempo_2x"])
    def test_a_row_id_may_hold_digits_and_underscores(
        self,
        make_generator: MakeGenerator,
        make_evidence: Callable[..., Evidence],
        row_id: str,
    ) -> None:
        rows = {row: Fact("A row.", (make_evidence(),)) for row in (*GENERATOR_ROWS, row_id)}
        assert row_id in make_generator(facts=FactTable(rows)).facts.facts

    @pytest.mark.parametrize("row_id", ["1a", "Clip", "a-b", "a b", "_a"])
    def test_a_row_id_starts_with_a_letter_and_has_no_dash_or_space(
        self,
        make_generator: MakeGenerator,
        make_evidence: Callable[..., Evidence],
        row_id: str,
    ) -> None:
        rows = {row: Fact("A row.", (make_evidence(),)) for row in (*GENERATOR_ROWS, row_id)}
        with pytest.raises(ValueError, match="a row id of gen-a is a lower case word"):
            make_generator(facts=FactTable(rows))

    @pytest.mark.parametrize("low", [1, 2])
    def test_a_clip_window_may_start_at_one_second(
        self, make_generator: MakeGenerator, low: int
    ) -> None:
        window = Band(low, 30)
        assert make_generator(clip_window=window, internal_cut_min_s=13).clip_window == window

    @pytest.mark.parametrize("price", [5, 30])
    def test_a_beat_may_cost_up_to_a_whole_clip(
        self, make_generator: MakeGenerator, price: int
    ) -> None:
        assert make_generator(beat_price_s=price).beat_price_s == price

    @pytest.mark.parametrize("cut", [4, 13, 30])
    def test_the_internal_cut_minimum_may_sit_anywhere_in_the_window(
        self, make_generator: MakeGenerator, cut: float
    ) -> None:
        assert make_generator(internal_cut_min_s=cut).internal_cut_min_s == cut

    @pytest.mark.parametrize("slot", ["text", "parameter"])
    def test_the_camera_slot_may_be_given_as_text(
        self, make_generator: MakeGenerator, slot: str
    ) -> None:
        assert make_generator(camera_slot=slot).camera_slot is CameraSlot(slot)

    def test_the_lists_of_the_request_rows_are_kept_as_tuples(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(
            resolutions=["720p"], aspect_ratios=["9:16"], prompt_parts=[VideoPart.ACTION]
        )
        assert (profile.resolutions, profile.aspect_ratios, profile.prompt_parts) == (
            ("720p",),
            ("9:16",),
            (VideoPart.ACTION,),
        )

    def test_the_parts_of_a_shot_on_a_frame_are_an_ordered_subset_of_the_parts_of_the_prompt(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(
            prompt_parts=[VideoPart.STYLE, VideoPart.ACTION, VideoPart.CAMERA, VideoPart.AUDIO],
            prompt_parts_on_frame=[VideoPart.ACTION, VideoPart.AUDIO],
        )

        assert profile.prompt_parts_on_frame == (VideoPart.ACTION, VideoPart.AUDIO)

    def test_the_look_line_may_stand_in_the_short_list_without_the_full_one_naming_it(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(
            prompt_parts=[VideoPart.STYLE, VideoPart.ACTION],
            prompt_parts_on_frame=[VideoPart.CAST, VideoPart.ACTION],
        )

        assert profile.parts_of_prompt(on_frame=True) == (VideoPart.CAST, VideoPart.ACTION)
        assert profile.parts_of_prompt(on_frame=False) == (VideoPart.STYLE, VideoPart.ACTION)

    def test_the_prompt_may_keep_every_part_on_a_frame(self, make_generator: MakeGenerator) -> None:
        profile = make_generator(prompt_parts_on_frame=tuple(VideoPart))

        assert profile.parts_of_prompt(on_frame=True) == profile.prompt_parts

    def test_a_shot_on_a_frame_is_prompted_by_the_short_list_and_any_other_by_the_long_one(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator()

        assert profile.parts_of_prompt(on_frame=True) == (VideoPart.ACTION,)
        assert profile.parts_of_prompt(on_frame=False) == tuple(VideoPart)

    def test_a_shortest_voice_as_long_as_the_longest_is_accepted(
        self, make_generator: MakeGenerator
    ) -> None:
        assert make_generator(audio_min_s=30.2).audio_min_s == 30.2

    def test_a_reference_count_of_one_is_the_least_a_request_can_take(
        self, make_generator: MakeGenerator
    ) -> None:
        counts = ReferenceCounts(images=1, videos=1, audios=1, files=1)
        assert make_generator(reference_counts=counts).reference_counts == counts

    def test_a_clip_window_of_a_single_length_is_accepted(
        self, make_generator: MakeGenerator
    ) -> None:
        window = Band(5, 5)
        assert make_generator(clip_window=window, internal_cut_min_s=None).clip_window == window


FAULTS = [
    pytest.param(
        {"clip_window": Band(4.5, 30)},
        "the clip window of gen-a must run between whole numbers, got 4.5 to 30",
        id="fractional low end",
    ),
    pytest.param(
        {"clip_window": Band(4, 30.5)},
        "the clip window of gen-a must run between whole numbers, got 4 to 30.5",
        id="fractional high end",
    ),
    pytest.param(
        {"clip_window": Band(0, 30)},
        "the clip window of gen-a starts at 1 s or later, got 0 to 30",
        id="window from zero",
    ),
    pytest.param(
        {"speech_audio": "yes"}, "speech_audio of gen-a must be true or false", id="speech text"
    ),
    pytest.param(
        {"speech_audio": 1}, "speech_audio of gen-a must be true or false", id="speech number"
    ),
    pytest.param(
        {"lipsync_cap_s": 0},
        "lipsync_cap_s of gen-a must be a positive number, got 0",
        id="cap zero",
    ),
    pytest.param(
        {"continuation_tail_s": -3},
        "continuation_tail_s of gen-a must be a positive number, got -3",
        id="tail negative",
    ),
    pytest.param(
        {"scene_limit_s": "60"},
        "scene_limit_s of gen-a must be a positive number, got '60'",
        id="scene limit text",
    ),
    pytest.param(
        {"beat_price_s": 0},
        "beat_price_s of gen-a must be a positive number, got 0",
        id="beat price zero",
    ),
    pytest.param(
        {"arc_floor_s": float("nan")},
        "arc_floor_s of gen-a must be a positive number, got nan",
        id="floor not a number",
    ),
    pytest.param(
        {"arc_link_max_s": 0},
        "arc_link_max_s of gen-a must be a positive number, got 0",
        id="link zero",
    ),
    pytest.param(
        {"internal_cut_min_s": 3},
        "internal_cut_min_s of gen-a is 3 s, outside its clip window 4 to 30",
        id="cut below the window",
    ),
    pytest.param(
        {"internal_cut_min_s": 31},
        "internal_cut_min_s of gen-a is 31 s, outside its clip window 4 to 30",
        id="cut above the window",
    ),
    pytest.param(
        {"internal_cut_min_s": -1},
        "internal_cut_min_s of gen-a must be a positive number, got -1",
        id="cut negative",
    ),
    pytest.param(
        {"beat_price_s": 31}, "the beat price of gen-a is 31 s, longer than a clip", id="dear beat"
    ),
    pytest.param(
        {"arc_link_max_s": 13},
        "a short link of 13 s of gen-a reaches the arc floor of 13 s alone",
        id="link as long as the floor",
    ),
    pytest.param(
        {"arc_link_max_s": 14},
        "a short link of 14 s of gen-a reaches the arc floor of 13 s alone",
        id="link longer than the floor",
    ),
    pytest.param(
        {"characters_in_frame_max": 0},
        "characters_in_frame_max of gen-a must be a whole number, 1 or more, got 0",
        id="no characters",
    ),
    pytest.param(
        {"characters_in_frame_max": 2.5},
        "characters_in_frame_max of gen-a must be a whole number, 1 or more, got 2.5",
        id="characters fractional",
    ),
    pytest.param(
        {"in_frame_text_max_words": 0},
        "in_frame_text_max_words of gen-a must be a whole number, 1 or more, got 0",
        id="no words",
    ),
    pytest.param({"camera_slot": "dial"}, "not a valid CameraSlot", id="camera slot unknown"),
    pytest.param({"name": "Seedance"}, "a profile name is lower case letters", id="upper case"),
    pytest.param({"name": ""}, "a profile name is lower case letters", id="empty name"),
    pytest.param({"name": 5}, "a profile name is lower case letters", id="name not text"),
    pytest.param({"name": "a b"}, "a profile name is lower case letters", id="name with a space"),
    pytest.param(
        {"revision": 0},
        "the revision of gen-a must be a whole number, 1 or more, got 0",
        id="revision zero",
    ),
    pytest.param(
        {"what": " "}, "what the profile gen-a describes must be a non-empty text", id="no what"
    ),
    pytest.param(
        {"what": "two\nlines"},
        "what the profile gen-a describes must be a single clean line",
        id="two lines",
    ),
    pytest.param(
        {"endpoints": "vendor/gen-a"}, "endpoints of gen-a must be VideoEndpoints", id="endpoints"
    ),
    pytest.param(
        {"reference_counts": 30},
        "reference_counts of gen-a must be ReferenceCounts",
        id="reference counts",
    ),
    pytest.param(
        {"request": {"token": "@{kind}{n}"}},
        "request of gen-a must be a RequestShape",
        id="request row as a mapping",
    ),
    pytest.param(
        {"audio_needs_reference": 1},
        "audio_needs_reference of gen-a must be true or false",
        id="audio rule number",
    ),
    pytest.param(
        {"output_fps": 0}, "output_fps of gen-a must be a positive number, got 0", id="fps zero"
    ),
    pytest.param(
        {"audio_min_s": -1.8},
        "audio_min_s of gen-a must be a positive number, got -1.8",
        id="shortest voice negative",
    ),
    pytest.param(
        {"audio_min_s": 31},
        "audio_min_s of gen-a is 31 s, above the longest voice of 30.2 s",
        id="shortest voice above the longest",
    ),
    pytest.param(
        {"resolutions": ()}, "resolutions of gen-a must name at least one value", id="no tier"
    ),
    pytest.param(
        {"resolutions": ("720p", "hd")},
        "resolutions of gen-a holds 'hd', which is not written like 720p",
        id="tier spelling",
    ),
    pytest.param(
        {"resolutions": ("720p", "720p")},
        "resolutions of gen-a names a value twice: ['720p', '720p']",
        id="tier twice",
    ),
    pytest.param(
        {"aspect_ratios": ("16/9",)},
        "aspect_ratios of gen-a holds '16/9', which is not written like 9:16",
        id="ratio spelling",
    ),
    pytest.param(
        {"prompt_parts": ()}, "prompt_parts of gen-a must name at least one part", id="no part"
    ),
    pytest.param(
        {"prompt_parts": (VideoPart.STYLE, VideoPart.STYLE)},
        "prompt_parts of gen-a names a part twice: ['style', 'style']",
        id="part twice",
    ),
    pytest.param(
        {"prompt_parts": ("style",)},
        "prompt_parts of gen-a holds 'style', which is no VideoPart word",
        id="part as plain text",
    ),
    pytest.param(
        {"prompt_parts_on_frame": ()},
        "prompt_parts_on_frame of gen-a must name at least one part",
        id="no part on a frame",
    ),
    pytest.param(
        {"prompt_parts_on_frame": (VideoPart.ACTION, VideoPart.ACTION)},
        "prompt_parts_on_frame of gen-a names a part twice: ['action', 'action']",
        id="part twice on a frame",
    ),
    pytest.param(
        {"prompt_parts": (VideoPart.ACTION,), "prompt_parts_on_frame": (VideoPart.CAMERA,)},
        "prompt_parts_on_frame of gen-a holds 'camera', which its prompt_parts does not name",
        id="part on a frame the prompt does not have",
    ),
    pytest.param(
        {
            "prompt_parts": (VideoPart.ACTION, VideoPart.CAMERA, VideoPart.AUDIO),
            "prompt_parts_on_frame": (VideoPart.AUDIO, VideoPart.ACTION),
        },
        "prompt_parts_on_frame of gen-a holds 'action' out of the order of its prompt_parts: "
        "['action', 'camera', 'audio']",
        id="parts on a frame out of order",
    ),
    pytest.param(
        {
            "prompt_parts": (VideoPart.ACTION, VideoPart.CAST),
            "prompt_parts_on_frame": (VideoPart.CAST, VideoPart.ACTION),
        },
        "prompt_parts_on_frame of gen-a holds 'action' out of the order of its prompt_parts: "
        "['action', 'cast']",
        id="look line named in both lists out of order",
    ),
    pytest.param(
        {"output_lengths": ()},
        "output_lengths of gen-a is empty; leave it null instead",
        id="no measured length",
    ),
    pytest.param(
        {"output_lengths": ((5, 124),)},
        "output_lengths of gen-a must hold OutputLength values",
        id="measured length as a pair",
    ),
    pytest.param(
        {"output_lengths": (OutputLength(5, 124), OutputLength(5, 125))},
        "output_lengths of gen-a at 5 s is given twice",
        id="measured length twice",
    ),
    pytest.param(
        {"output_lengths": (OutputLength(3, 80),)},
        "output_lengths of gen-a at 3 s is outside its clip window 4 to 30",
        id="measured length outside the window",
    ),
    pytest.param(
        {"output_lengths": (OutputLength(5, 119),)},
        "output_lengths of gen-a at 5 s is 119 frames, shorter than the length asked at 24 fps",
        id="take shorter than asked",
    ),
    pytest.param(
        {"output_audio": ("aac", 32000, 2)},
        "output_audio of gen-a must be an OutputAudio",
        id="sound track as a tuple",
    ),
]


class TestMeasuredOutput:
    def test_a_measured_length_gives_the_seconds_a_take_holds_by_its_frames(
        self, make_generator: MakeGenerator
    ) -> None:
        profile = make_generator(output_lengths=[OutputLength(5, 124), OutputLength(6, 158)])

        assert profile.output_lengths == (OutputLength(5, 124), OutputLength(6, 158))
        assert (profile.output_s(5), profile.output_s(6.0)) == (124 / 24, 158 / 24)

    def test_a_length_nobody_measured_has_no_seconds(self, make_generator: MakeGenerator) -> None:
        measured = make_generator(output_lengths=(OutputLength(5, 124),))

        assert (measured.output_s(7), make_generator().output_s(5)) == (None, None)

    def test_a_take_exactly_as_long_as_asked_is_a_measured_length_too(
        self, make_generator: MakeGenerator
    ) -> None:
        assert make_generator(output_lengths=(OutputLength(5, 120),)).output_s(5) == 5

    def test_the_sound_track_is_kept_as_measured(self, make_generator: MakeGenerator) -> None:
        audio = OutputAudio("aac", 32000, 2)

        assert make_generator(output_audio=audio).output_audio == audio

    @pytest.mark.parametrize(
        ("build", "message"),
        [
            pytest.param(
                lambda: OutputLength(0, 10),
                "the asked length of an output length must be a whole number, 1 or more, got 0",
                id="asked nothing",
            ),
            pytest.param(
                lambda: OutputLength(5, 12.5),  # type: ignore[arg-type]
                "the frames of an output length must be a whole number, 1 or more, got 12.5",
                id="frames fractional",
            ),
            pytest.param(
                lambda: OutputAudio(" ", 32000, 2),
                "the codec of an output audio must be a non-empty text",
                id="codec blank",
            ),
            pytest.param(
                lambda: OutputAudio("aac", 0, 2),
                "the sample rate of an output audio must be a whole number, 1 or more, got 0",
                id="no sample rate",
            ),
            pytest.param(
                lambda: OutputAudio("aac", 32000, 0),
                "the channels of an output audio must be a whole number, 1 or more, got 0",
                id="no channel",
            ),
        ],
    )
    def test_a_measurement_that_cannot_be_is_refused(
        self, build: Callable[[], object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            build()


class TestGeneratorFaults:
    @pytest.mark.parametrize(("changes", "message"), FAULTS)
    def test_a_faulty_value_is_refused_with_its_name(
        self, make_generator: MakeGenerator, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            make_generator(**changes)

    def test_a_rate_in_the_wrong_unit_is_refused(
        self, make_generator: MakeGenerator, profile_pack: RatePack
    ) -> None:
        wrong = profile_pack.get("density.doctrine")
        message = "lipsync_words of gen-a is density.doctrine, in words per minute; it must be in"
        with pytest.raises(ValueError, match=re.escape(message + " words per 15 s")):
            make_generator(lipsync_words=wrong)

    def test_a_lip_sync_rate_that_is_no_band_is_refused(
        self, make_generator: MakeGenerator, make_rate: Callable[..., Rate]
    ) -> None:
        single = make_rate(id="lipsync.words_per_15s", unit=Unit.WORDS_PER_15_S, value=18.0)
        with pytest.raises(ValueError, match=r"lipsync_words of gen-a: .* is the single value 18"):
            make_generator(lipsync_words=single)

    @pytest.mark.parametrize("missing", GENERATOR_ROWS)
    def test_every_value_needs_a_row_behind_it(
        self, make_generator: MakeGenerator, make_evidence: Callable[..., Evidence], missing: str
    ) -> None:
        facts = rows_without(GENERATOR_ROWS, missing, make_evidence())
        with pytest.raises(ValueError, match=f"has no row '{missing}' to back its value"):
            make_generator(facts=facts)

    def test_a_row_id_is_a_lower_case_word_with_underscores(
        self, make_generator: MakeGenerator, make_evidence: Callable[..., Evidence]
    ) -> None:
        facts = FactTable({"Clip-Window": Fact("A row.", (make_evidence(),))})
        with pytest.raises(ValueError, match=r"a row id of gen-a is a lower case word"):
            make_generator(facts=facts)

    def test_a_note_beside_the_value_rows_is_allowed(
        self, make_generator: MakeGenerator, make_evidence: Callable[..., Evidence]
    ) -> None:
        ids = (*GENERATOR_ROWS, "reference_limits")
        rows = {row: Fact("A row.", (make_evidence(),)) for row in ids}
        assert "reference_limits" in make_generator(facts=FactTable(rows)).facts.facts


class TestVoiceProfile:
    def test_a_valid_profile_keeps_its_values(self, make_voice: MakeVoice) -> None:
        profile = make_voice()
        assert (profile.ref, profile.ssml_breaks, profile.tags_per_segment) == (
            "voice-a@1",
            False,
            Band(1, 3),
        )

    def test_the_fastest_documented_speed_is_the_top_of_the_speed_band(
        self, make_voice: MakeVoice
    ) -> None:
        assert make_voice().max_speed == 1.2

    def test_a_voice_that_documents_no_speed_has_no_maximum(self, make_voice: MakeVoice) -> None:
        assert make_voice(speed=None).max_speed is None

    def test_a_route_without_a_speed_input_is_kept_apart_from_the_speed_the_model_documents(
        self, make_voice: MakeVoice
    ) -> None:
        profile = make_voice(takes_speed=False)

        assert (profile.takes_speed, profile.max_speed) == (False, 1.2)

    def test_a_voice_may_start_its_tag_band_at_zero(self, make_voice: MakeVoice) -> None:
        assert make_voice(tags_per_segment=Band(0, 2)).tags_per_segment == Band(0, 2)


VOICE_FAULTS = [
    pytest.param(
        {"ssml_breaks": "no"}, "ssml_breaks of voice-a must be true or false", id="ssml text"
    ),
    pytest.param(
        {"takes_speed": "yes"}, "takes_speed of voice-a must be true or false", id="speed text"
    ),
    pytest.param(
        {"tags_per_segment": Band(1.5, 3)},
        "the tags per segment of voice-a must run between whole numbers, got 1.5 to 3",
        id="fractional tags",
    ),
    pytest.param(
        {"tags_per_segment": Band(-1, 3)},
        "the tags per segment of voice-a cannot start below 0",
        id="negative tags",
    ),
    pytest.param({"name": "Voice"}, "a profile name is lower case letters", id="upper case"),
    pytest.param(
        {"endpoint": "tts"},
        "the endpoint of voice-a must be an endpoint path such as owner/model/task, got 'tts'",
        id="endpoint without an owner",
    ),
    pytest.param(
        {"endpoint": 5},
        "the endpoint of voice-a must be an endpoint path such as owner/model/task, got 5",
        id="endpoint number",
    ),
    pytest.param(
        {"default_voice": ""},
        "the default voice of voice-a must be a non-empty text, got ''",
        id="no default voice",
    ),
]


class TestVoiceFaults:
    @pytest.mark.parametrize(("changes", "message"), VOICE_FAULTS)
    def test_a_faulty_value_is_refused_with_its_name(
        self, make_voice: MakeVoice, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            make_voice(**changes)

    def test_a_tempo_in_the_wrong_unit_is_refused(
        self, make_voice: MakeVoice, profile_pack: RatePack
    ) -> None:
        message = (
            "tempo of voice-a is speed.elevenlabs_setting, in times the natural tempo; it must"
        )
        with pytest.raises(ValueError, match=re.escape(message + " be in words per second")):
            make_voice(tempo=profile_pack.get("speed.elevenlabs_setting"))

    def test_a_tempo_that_is_only_a_band_is_refused(
        self, make_voice: MakeVoice, make_rate: Callable[..., Rate]
    ) -> None:
        band_only = make_rate(value=None, low=2.0, high=3.0)
        with pytest.raises(ValueError, match=r"tempo of voice-a: .* is a band from 2.0 to 3.0"):
            make_voice(tempo=band_only)

    def test_a_speed_in_the_wrong_unit_is_refused(
        self, make_voice: MakeVoice, profile_pack: RatePack
    ) -> None:
        message = "speed of voice-a is tempo.eleven_v3, in words per second; it must be in"
        with pytest.raises(ValueError, match=re.escape(message + " times the natural tempo")):
            make_voice(speed=profile_pack.get("tempo.eleven_v3"))

    def test_a_speed_without_limits_is_refused(
        self, make_voice: MakeVoice, make_rate: Callable[..., Rate]
    ) -> None:
        single = make_rate(id="speed.fixed", unit=Unit.TIMES_NATURAL, value=1.0)
        with pytest.raises(ValueError, match=r"speed of voice-a: .* is the single value 1.0"):
            make_voice(speed=single)

    @pytest.mark.parametrize("missing", VOICE_ROWS)
    def test_every_value_needs_a_row_behind_it(
        self, make_voice: MakeVoice, make_evidence: Callable[..., Evidence], missing: str
    ) -> None:
        facts = rows_without(VOICE_ROWS, missing, make_evidence())
        with pytest.raises(ValueError, match=f"has no row '{missing}' to back its value"):
            make_voice(facts=facts)


class TestProfiles:
    def test_a_profile_is_found_by_name_and_revision(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
    ) -> None:
        generator, voice, image, music = make_generator(), make_voice(), make_image(), make_music()
        profiles = Profiles((generator,), (voice,), (image,), (music,))
        assert (
            profiles.generator("gen-a", 1),
            profiles.voice("voice-a", 1),
            profiles.image("image-a", 1),
            profiles.music("music-a", 1),
        ) == (generator, voice, image, music)

    def test_lists_are_kept_as_tuples(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
    ) -> None:
        profiles = Profiles(
            [make_generator()],  # type: ignore[arg-type]
            [make_voice()],  # type: ignore[arg-type]
            [make_image()],  # type: ignore[arg-type]
            [make_music()],  # type: ignore[arg-type]
        )
        kept = (profiles.generators, profiles.voices, profiles.images, profiles.musics)
        assert [type(found) for found in kept] == [tuple] * 4

    def test_every_profile_comes_generators_first_then_voices_pictures_and_music(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
    ) -> None:
        profiles = Profiles((make_generator(),), (make_voice(),), (make_image(),), (make_music(),))
        assert [profile.ref for profile in profiles.every()] == [
            "gen-a@1",
            "voice-a@1",
            "image-a@1",
            "music-a@1",
        ]

    def test_a_set_of_generators_and_voices_has_no_pictures_or_music(
        self, make_generator: MakeGenerator, make_voice: MakeVoice
    ) -> None:
        profiles = Profiles((make_generator(),), (make_voice(),))
        assert (profiles.images, profiles.musics) == ((), ())

    def test_a_profile_set_may_be_empty(self) -> None:
        assert list(Profiles((), ()).rows()) == []

    @pytest.mark.parametrize(
        ("kind", "message"),
        [
            (
                "generator",
                "there is no generator profile 'nope'; the generator profiles are ['gen-a@1']",
            ),
            ("voice", "there is no voice profile 'nope'; the voice profiles are ['voice-a@1']"),
            ("image", "there is no image profile 'nope'; the image profiles are ['image-a@1']"),
            ("music", "there is no music profile 'nope'; the music profiles are ['music-a@1']"),
        ],
    )
    def test_an_unknown_name_lists_the_profiles_there_are(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
        kind: str,
        message: str,
    ) -> None:
        profiles = Profiles((make_generator(),), (make_voice(),), (make_image(),), (make_music(),))
        with pytest.raises(ValueError, match=re.escape(message)):
            getattr(profiles, kind)("nope", 1)

    @pytest.mark.parametrize(
        ("kind", "name", "message"),
        [
            ("generator", "gen-a", "the generator profile gen-a is at revision 1, not 2"),
            ("voice", "voice-a", "the voice profile voice-a is at revision 1, not 2"),
            ("image", "image-a", "the image profile image-a is at revision 1, not 2"),
            ("music", "music-a", "the music profile music-a is at revision 1, not 2"),
        ],
    )
    def test_another_revision_is_not_the_profile(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
        kind: str,
        name: str,
        message: str,
    ) -> None:
        profiles = Profiles((make_generator(),), (make_voice(),), (make_image(),), (make_music(),))
        with pytest.raises(ValueError, match=re.escape(message)):
            getattr(profiles, kind)(name, 2)

    def test_a_name_belongs_to_one_profile_whatever_its_kind(
        self, make_generator: MakeGenerator, make_voice: MakeVoice
    ) -> None:
        with pytest.raises(ValueError, match="the profile name 'same' is used twice"):
            Profiles((make_generator(name="same"),), (make_voice(name="same"),))

    def test_a_picture_may_not_take_the_name_of_a_music_model(
        self, make_image: MakeImage, make_music: MakeMusic
    ) -> None:
        with pytest.raises(ValueError, match="the profile name 'same' is used twice"):
            Profiles((), (), (make_image(name="same"),), (make_music(name="same"),))

    def test_a_music_model_may_not_take_the_name_of_a_generator(
        self, make_generator: MakeGenerator, make_music: MakeMusic
    ) -> None:
        with pytest.raises(ValueError, match="the profile name 'same' is used twice"):
            Profiles((make_generator(name="same"),), (), (), (make_music(name="same"),))

    def test_two_revisions_of_a_name_are_refused_too(self, make_generator: MakeGenerator) -> None:
        with pytest.raises(ValueError, match="the profile name 'gen-a' is used twice"):
            Profiles((make_generator(), make_generator(revision=2)), ())

    def test_rows_are_named_by_profile_and_row(
        self,
        make_generator: MakeGenerator,
        make_voice: MakeVoice,
        make_image: MakeImage,
        make_music: MakeMusic,
    ) -> None:
        profiles = Profiles((make_generator(),), (make_voice(),), (make_image(),), (make_music(),))
        assert [name for name, _ in profiles.rows()] == [
            *(f"gen-a/{row}" for row in GENERATOR_ROWS),
            *(f"voice-a/{row}" for row in VOICE_ROWS),
            *(f"image-a/{row}" for row in IMAGE_ROWS),
            *(f"music-a/{row}" for row in MUSIC_ROWS),
        ]

    def test_a_row_carries_the_evidence_of_its_fact(
        self, make_generator: MakeGenerator, make_evidence: Callable[..., Evidence]
    ) -> None:
        proof = make_evidence(source="a vendor page")
        rows = {row: Fact("A row.", (proof,)) for row in GENERATOR_ROWS}
        profiles = Profiles((make_generator(facts=FactTable(rows)),), ())
        assert dict(profiles.rows())["gen-a/clip_window"] == (proof,)
