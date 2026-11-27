"""The values of a delivery: the preset, what a spec accepts and refuses, what is frozen."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from deliver_docs import (
    GOOD_FACTS,
    GOOD_LOUDNESS,
    MASTER_FACTS,
    MASTER_LOUDNESS,
    NON_NUMBERS,
    NOT_POSITIVE,
    PRESET_TAGS,
    SPEC,
    changed,
    exactly,
    rule,
)
from dvrkit.deliver import (
    DEFAULT_TIMEOUTS,
    MIN_LIMITER_CEILING_DB,
    UNSET_COLOUR,
    ColourTags,
    DeliveryError,
    DeliverySpec,
    Finish,
    MediaFacts,
    Report,
    Timeouts,
    X264Settings,
)
from dvrkit.errors import ResolveError
from dvrkit.validate import require_non_negative, require_number, require_positive, require_whole

A_FINISH = Finish(gain_db=5.0, chain="volume=5.00dB", result=GOOD_LOUDNESS)
A_REPORT = Report(
    spec=SPEC,
    master=MASTER_FACTS,
    master_loudness=MASTER_LOUDNESS,
    finish=A_FINISH,
    delivered=GOOD_FACTS,
    delivered_loudness=GOOD_LOUDNESS,
    size_bytes=1,
    cover=Path("cover.png"),
    problems=[],
)
FROZEN = [
    (SPEC, "width"),
    (SPEC.video, "preset"),
    (DEFAULT_TIMEOUTS, "probe"),
    (MASTER_FACTS, "width"),
    (MASTER_LOUDNESS, "integrated"),
    (A_FINISH, "gain_db"),
    (A_REPORT, "size_bytes"),
]


class TestPreset:
    def test_the_preset_holds_exactly_the_numbers_the_delivery_was_tuned_with(self) -> None:
        assert (
            DeliverySpec(
                width=1080,
                height=1920,
                fps=30,
                sample_rate=48000,
                channels=2,
                target_lufs=-14.0,
                lufs_tolerance=1.0,
                max_true_peak=-1.0,
                limiter_ceiling_db=-2.0,
                max_finish_gain_db=24.0,
                finish_tolerance_lu=0.2,
                max_finish_passes=8,
                duration_tolerance=0.1,
                colour=ColourTags("bt709", "bt470m", "bt709", "tv"),
                video=X264Settings(
                    preset="slow",
                    profile="high",
                    pix_fmt="yuv420p",
                    bitrate="10M",
                    max_rate="12M",
                    buffer_size="24M",
                    fps_mode="cfr",
                ),
                audio_bitrate="192k",
                oversampled_limiter=True,
                cover_at=1.0,
            )
            == SPEC
        )

    @pytest.mark.parametrize(
        ("value", "field"), FROZEN, ids=[type(value).__name__ for value, _ in FROZEN]
    )
    def test_a_value_cannot_be_changed_once_made(self, value: object, field: str) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, field, None)

    @pytest.mark.parametrize(
        ("build", "example"),
        [(DeliverySpec, SPEC), (X264Settings, SPEC.video), (Timeouts, DEFAULT_TIMEOUTS)],
        ids=["spec", "video", "timeouts"],
    )
    def test_settings_are_built_by_name_so_that_numbers_cannot_swap_places(
        self, build: Callable[..., object], example: DeliverySpec | X264Settings | Timeouts
    ) -> None:
        in_order = [getattr(example, field.name) for field in dataclasses.fields(example)]

        with pytest.raises(TypeError):
            build(*in_order)

    def test_facts_a_file_does_not_state_start_out_unknown(self) -> None:
        bare = MediaFacts(1, 2, 3.0, 4.0, "a", "b", 5, 6)

        assert (bare.video_profile, bare.pix_fmt, bare.frames, bare.audio_samples) == ("", "", 0, 0)
        assert bare.colour == UNSET_COLOUR == ColourTags("", "", "", "")

    def test_a_delivery_error_is_a_resolve_error(self) -> None:
        assert issubclass(DeliveryError, ResolveError)


NOT_WHOLE = [0, -1, 1.5, 2.0, *NON_NUMBERS]

NEGATIVE_OR_NOT_NUMBER = [-0.1, -1, *NON_NUMBERS]
WHOLE_FIELDS = ["width", "height", "sample_rate", "channels", "max_finish_passes"]
POSITIVE_FIELDS = [
    "fps",
    "lufs_tolerance",
    "max_finish_gain_db",
    "finish_tolerance_lu",
    "duration_tolerance",
]
NUMBER_FIELDS = ["target_lufs", "max_true_peak", "limiter_ceiling_db"]

WORD_FIELDS = {
    "preset": ("video preset", "slow"),
    "profile": ("video profile", "high"),
    "pix_fmt": ("pixel format", "yuv420p"),
    "fps_mode": ("frame rate mode", "cfr"),
}
RATE_FIELDS = {
    "bitrate": ("video bitrate", "10M"),
    "max_rate": ("video max rate", "12M"),
    "buffer_size": ("video buffer size", "24M"),
}
# Cyrillic, full-width and Arabic-Indic characters look like plain ones; None and 10 are no text.
STRANGE = ["слоу", "ｓｌｏｗ", "٣", "١٠M", None, 10]  # noqa: RUF001
LOOSE_SEPARATORS = ["-slow", "_slow", "slow-", "slow_", "slow--fast", "slow-_fast"]
NOT_WORDS = ["", " ", "slow fast", "Slow", "slow\n", "slow;", *LOOSE_SEPARATORS, *STRANGE]
MISSPELT_RATES = ["", "M", "10 M", "10Mb", "-10M", "10M\n", "1e3", "10,5M", ".5M", "10.M"]
REPEATED_PARTS = ["1.2.3M", "10MM", "10kM"]
NOT_RATES = [*MISSPELT_RATES, *REPEATED_PARTS, *STRANGE]
GOOD_RATES = ["10", "10M", "192k", "9.5M", "10000000", "1G", "128K"]


def whole(value: object, name: str) -> int:
    return require_whole(value, name, least=1)


def assert_refused(field: str, value: object, message: str) -> None:
    with pytest.raises(ValueError, match=exactly(message)):
        changed(SPEC, **{field: value})


class TestSpecNumbers:
    @pytest.mark.parametrize("value", NOT_WHOLE)
    @pytest.mark.parametrize("name", WHOLE_FIELDS)
    def test_a_count_must_be_a_whole_number_of_at_least_one(self, name: str, value: object) -> None:
        assert_refused(name, value, rule(whole, name, value))

    @pytest.mark.parametrize("value", NOT_POSITIVE)
    @pytest.mark.parametrize("name", POSITIVE_FIELDS)
    def test_a_rate_or_tolerance_must_be_a_positive_number(self, name: str, value: object) -> None:
        assert_refused(name, value, rule(require_positive, name, value))

    @pytest.mark.parametrize("value", NON_NUMBERS)
    @pytest.mark.parametrize("name", NUMBER_FIELDS)
    def test_a_level_that_is_no_finite_number_is_refused(self, name: str, value: object) -> None:
        assert_refused(name, value, rule(require_number, name, value))

    @pytest.mark.parametrize("value", [0, 0.0, 1.0])
    def test_the_target_loudness_must_be_below_zero(self, value: float) -> None:
        assert_refused("target_lufs", value, f"target_lufs must be below 0 LUFS, got {value!r}")

    @pytest.mark.parametrize("value", [0.1, 3])
    def test_the_true_peak_limit_must_not_be_above_zero(self, value: float) -> None:
        message = f"max_true_peak must not be above 0 dBTP, got {value!r}"

        assert_refused("max_true_peak", value, message)

    @pytest.mark.parametrize("value", [0.1, MIN_LIMITER_CEILING_DB - 0.01, -30])
    def test_the_limiter_ceiling_must_stay_where_the_limiter_works(self, value: float) -> None:
        message = f"limiter_ceiling_db must be between -24.08 and 0 dBFS, got {value!r}"

        assert_refused("limiter_ceiling_db", value, message)

    @pytest.mark.parametrize("value", NEGATIVE_OR_NOT_NUMBER)
    def test_the_cover_time_must_be_a_number_of_zero_or_more(self, value: object) -> None:
        assert_refused("cover_at", value, rule(require_non_negative, "cover_at", value))

    @pytest.mark.parametrize("value", [6.525, 0.001, 12.005, 0.1 + 0.2])
    def test_a_gain_cap_finer_than_the_rounding_of_the_gain_is_refused(self, value: float) -> None:
        message = f"max_finish_gain_db must have at most two decimals, got {value!r}"

        assert_refused("max_finish_gain_db", value, message)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("cover_at", 0),
            ("cover_at", 0.0),
            ("max_true_peak", 0),
            ("max_true_peak", -0.0),
            ("limiter_ceiling_db", 0),
            ("limiter_ceiling_db", MIN_LIMITER_CEILING_DB),
            ("target_lufs", -0.5),
            ("target_lufs", -70.0),
            ("fps", 29.97),
            ("fps", 24),
            ("channels", 1),
            ("max_finish_passes", 1),
            ("width", 2),
            ("lufs_tolerance", 0.01),
            ("max_finish_gain_db", 0.01),
            ("max_finish_gain_db", 6.51),
            ("max_finish_gain_db", 24),
        ],
    )
    def test_the_edges_of_the_valid_range_are_accepted(self, name: str, value: float) -> None:
        assert getattr(changed(SPEC, **{name: value}), name) == value

    def test_the_lowest_ceiling_is_the_one_the_limiter_still_takes(self) -> None:
        assert pytest.approx(-24.0824, abs=1e-4) == MIN_LIMITER_CEILING_DB

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("target_lufs", np.float32(-14)),
            ("lufs_tolerance", np.float32(0.5)),
            ("max_true_peak", np.float32(-1)),
            ("limiter_ceiling_db", np.float32(-4)),
            ("max_finish_gain_db", np.float32(12)),
            ("finish_tolerance_lu", np.float32(0.25)),
            ("duration_tolerance", np.float32(0.125)),
            ("cover_at", np.float32(1.5)),
            ("fps", np.float32(29.5)),
            ("fps", 30),
        ],
    )
    def test_a_number_that_is_not_a_float_is_kept_as_one(self, name: str, value: object) -> None:
        assert type(getattr(changed(SPEC, **{name: value}), name)) is float

    @pytest.mark.parametrize("name", WHOLE_FIELDS)
    def test_a_count_that_is_a_numpy_integer_is_kept_as_an_int(self, name: str) -> None:
        assert type(getattr(changed(SPEC, **{name: np.int64(4)}), name)) is int


class TestSpecWords:
    @pytest.mark.parametrize("value", NOT_WORDS)
    @pytest.mark.parametrize("name", WORD_FIELDS)
    def test_an_encoder_word_must_be_one_plain_lower_case_word(
        self, name: str, value: object
    ) -> None:
        label, example = WORD_FIELDS[name]
        message = f"{label} must look like {example}, got {value!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            changed(SPEC.video, **{name: value})

    @pytest.mark.parametrize("value", NOT_RATES)
    @pytest.mark.parametrize("name", RATE_FIELDS)
    def test_a_video_rate_must_be_a_number_with_an_optional_unit(
        self, name: str, value: object
    ) -> None:
        label, example = RATE_FIELDS[name]
        message = f"{label} must look like {example}, got {value!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            changed(SPEC.video, **{name: value})

    @pytest.mark.parametrize("value", NOT_RATES)
    def test_the_audio_bitrate_follows_the_same_rule(self, value: object) -> None:
        message = f"audio bitrate must look like 192k, got {value!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            changed(SPEC, audio_bitrate=value)

    @pytest.mark.parametrize("value", GOOD_RATES)
    def test_rates_as_ffmpeg_reads_them_are_accepted(self, value: str) -> None:
        video = replace(SPEC.video, bitrate=value, max_rate=value, buffer_size=value)

        assert (video.bitrate, video.max_rate, video.buffer_size) == (value,) * 3
        assert replace(SPEC, audio_bitrate=value).audio_bitrate == value

    @pytest.mark.parametrize("value", ["slow", "high10", "yuv420p10le", "veryslow", "a-b_c"])
    def test_words_as_ffmpeg_spells_them_are_accepted(self, value: str) -> None:
        video = replace(SPEC.video, preset=value, profile=value, pix_fmt=value, fps_mode=value)

        assert (video.preset, video.profile, video.pix_fmt, video.fps_mode) == (value,) * 4


class TestSpecColour:
    @pytest.mark.parametrize("position", [0, 1, 2])
    @pytest.mark.parametrize("value", ["", "BT709", "bt709\n", "bt 709", " bt709", "bt709;", None])
    def test_a_matrix_transfer_or_primaries_name_must_be_one_plain_word(
        self, position: int, value: object
    ) -> None:
        tags: list[Any] = list(PRESET_TAGS)
        tags[position] = value
        message = f"colour {ColourTags._fields[position]} must look like bt709, got {value!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            replace(SPEC, colour=ColourTags(*tags))

    @pytest.mark.parametrize("value", ["full", "TV", "", "pc\n", "limited", None])
    def test_the_range_is_tv_or_pc_as_ffprobe_prints_it(self, value: object) -> None:
        tags: list[Any] = ["bt709", "bt709", "bt709", value]

        with pytest.raises(
            ValueError, match=exactly(f"colour range must be tv or pc, got {value!r}")
        ):
            replace(SPEC, colour=ColourTags(*tags))

    @pytest.mark.parametrize("colour", [("bt709", "bt470m", "bt709", "tv"), "bt709", None])
    def test_the_tags_must_come_as_colour_tags(self, colour: object) -> None:
        message = f"colour must be ColourTags(matrix, ...), got {colour!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            changed(SPEC, colour=colour)

    @pytest.mark.parametrize(
        "colour",
        [
            ColourTags("smpte170m", "smpte170m", "smpte170m", "pc"),
            ColourTags("bt2020nc", "arib-std-b67", "bt2020", "tv"),
            ColourTags("bt709", "log_sqrt", "bt709", "tv"),
            ColourTags("bt709", "iec61966-2-1", "bt709", "pc"),
        ],
    )
    def test_other_tags_ffprobe_prints_are_accepted(self, colour: ColourTags) -> None:
        assert replace(SPEC, colour=colour).colour == colour
