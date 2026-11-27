"""The recipe of a platform: what its rows decide, what falls back and what is refused."""

from __future__ import annotations

import json
import logging
from typing import Any, cast

import pytest
from deliver_platform_docs import (
    DELIVERY_SOURCE,
    PLATFORM,
    delivery_row,
    recipe_from,
    row,
    specs_from,
)
from dvrkit.deliver import VERTICAL_1080X1920_30 as VERTICAL
from dvrkit.deliver import ColourTags, DeliveryError, DeliverySpec
from dvrkit.deliver_platform import (
    Choice,
    PlatformRecipe,
    Source,
    accepted_format,
    recipe_for,
    spec_for_platform,
)
from dvrkit.platform_specs import PLATFORMS, PlatformPreset, PlatformSpecs
from dvrkit.spec_reading import PlatformSpecsError
from platform_docs import preset_of

PLATFORM_ROW = f"{PLATFORM}.keyframe_gap_s[S3]"
DELIVERY_ROW = f"delivery.keyframe_gap_s[{DELIVERY_SOURCE}]"
RESOLVE_TAGS = ColourTags("bt709", "bt470m", "bt709", "tv")
# The fields a video bit rate bound can come from, in the order their rows are listed.
VIDEO_BOUND_FIELDS = ("video_bitrate_min", "bitrate_range", "video_bitrate_max")
# What the six presets of the shipped data come to: gap in seconds, video rate, audio rate.
SHIPPED = {
    "instagram_reels": (0.5, "10M", "192k"),
    "facebook_reels": (2.0, "10M", "192k"),
    "tiktok": (2.0, "10M", "192k"),
    "youtube_shorts": (0.5, "8M", "384k"),
    "x": (2.0, "10M", "192k"),
    "linkedin": (2.0, "10M", "192k"),
}


def rates_of(recipe: PlatformRecipe) -> tuple[str, str, str]:
    video = recipe.spec.video
    return video.bitrate, video.max_rate, video.buffer_size


@pytest.fixture(scope="module")
def shipped() -> PlatformSpecs:
    return PlatformSpecs.load()


class TestShippedPresets:
    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_every_preset_builds_a_valid_platform_spec(
        self, shipped: PlatformSpecs, platform: str
    ) -> None:
        recipe = recipe_for(shipped, platform)

        spec = recipe.spec
        assert isinstance(spec, DeliverySpec)
        assert (spec.width, spec.height, spec.fps) == (1080, 1920, 30.0)
        assert (spec.plain_container, spec.oversampled_limiter, spec.retag_colour) == (True,) * 3
        assert (spec.level, spec.closed_gop) == ("4.2", True)
        assert spec.colour == ColourTags("bt709", "bt709", "bt709", "tv")
        assert (spec.target_lufs, spec.lufs_tolerance, spec.max_true_peak) == (-14.0, 1.0, -1.0)
        assert spec.limiter_ceiling_db == -2.0
        assert recipe.platform == platform

    @pytest.mark.parametrize(("platform", "expected"), SHIPPED.items())
    def test_each_preset_keeps_its_own_keyframe_gap_and_rates(
        self, shipped: PlatformSpecs, platform: str, expected: tuple[float, str, str]
    ) -> None:
        spec = recipe_for(shipped, platform).spec

        assert (spec.gop_seconds, spec.video.bitrate, spec.audio_bitrate) == expected

    def test_facebook_takes_the_masters_gap_and_it_lies_in_its_recommended_range(
        self, shipped: PlatformSpecs
    ) -> None:
        recipe = recipe_for(shipped, "facebook_reels")
        recommended = shipped.platform("facebook_reels").range_of("keyframe_gap_recommended_s")

        assert recipe.choice("keyframe_gap_s").source is Source.DELIVERY
        assert recommended is not None
        assert recommended.contains(recipe.spec.gop_seconds or 0.0)

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_gap_is_the_presets_own_when_it_states_one_else_the_masters(
        self, shipped: PlatformSpecs, platform: str
    ) -> None:
        own = shipped.platform(platform).keyframe_gap_s()

        recipe = recipe_for(shipped, platform)

        assert recipe.spec.gop_seconds == (
            own if own is not None else shipped.delivery.keyframe_gap_s()
        )

    def test_the_master_is_no_platform(self, shipped: PlatformSpecs) -> None:
        with pytest.raises(PlatformSpecsError, match="unknown platform 'master'"):
            recipe_for(shipped, "master")


class TestFallbacks:
    def test_a_value_the_preset_lacks_comes_from_the_master_and_the_choice_says_so(self) -> None:
        recipe = recipe_from([], [delivery_row("keyframe_gap_s", 2)])

        choice = recipe.choice("keyframe_gap_s")
        assert recipe.spec.gop_seconds == 2.0
        assert (choice.source, choice.evidence) == (Source.DELIVERY, (DELIVERY_ROW,))

    def test_the_presets_own_row_wins_over_the_masters(self) -> None:
        recipe = recipe_from([row("keyframe_gap_s", 0.5)], [delivery_row("keyframe_gap_s", 2)])

        choice = recipe.choice("keyframe_gap_s")
        assert recipe.spec.gop_seconds == 0.5
        assert (choice.source, choice.evidence) == (Source.PRESET, (PLATFORM_ROW,))

    def test_a_value_neither_states_stays_the_verticals_and_the_choice_says_so(self) -> None:
        recipe = recipe_from()

        assert recipe.spec.colour == RESOLVE_TAGS
        assert recipe.spec.retag_colour is False
        assert (recipe.choice("colour").source, recipe.choice("colour").evidence) == (
            Source.DEFAULT,
            (),
        )

    @pytest.mark.parametrize("name", ["keyframe_gap_s", "level", "duration_s", "file_size_max"])
    def test_a_limit_nobody_states_is_left_open(self, name: str) -> None:
        choice = recipe_from().choice(name)

        assert (choice.value, choice.source) == (None, Source.DEFAULT)

    def test_without_a_gap_or_a_level_the_encoder_is_told_neither(self) -> None:
        spec = recipe_from().spec

        assert (spec.gop_seconds, spec.level) == (None, None)

    def test_a_preset_with_part_of_the_colour_tags_leaves_them_all_to_the_master(self) -> None:
        recipe = recipe_from(
            [row("color_range", "pc")],
            [
                delivery_row("color_range", "tv"),
                delivery_row("color_primaries", "bt2020"),
                delivery_row("color_matrix", "bt2020nc"),
                delivery_row("color_transfer", "smpte2084"),
            ],
        )

        assert recipe.spec.colour == ColourTags("bt2020nc", "smpte2084", "bt2020", "tv")
        assert recipe.choice("colour").source is Source.DELIVERY

    def test_colour_rows_turn_the_retag_on_even_when_they_equal_the_masters_tags(self) -> None:
        rows = [
            row("color_range", "tv"),
            row("color_primaries", "bt709"),
            row("color_matrix", "bt709"),
            row("color_transfer", "bt470m"),
        ]

        assert recipe_from(rows).spec.retag_colour is True

    def test_a_flag_the_preset_states_false_is_respected(self) -> None:
        recipe = recipe_from([row("closed_gop", False)], [delivery_row("closed_gop", True)])

        assert (recipe.spec.closed_gop, recipe.choice("closed_gop").source) == (
            False,
            Source.PRESET,
        )

    def test_a_gop_nobody_describes_is_left_to_the_encoders_default(self) -> None:
        recipe = recipe_from()

        assert (recipe.spec.closed_gop, recipe.choice("closed_gop").source) == (
            False,
            Source.DEFAULT,
        )

    def test_every_colour_tag_comes_from_its_own_row(self) -> None:
        fields = ("color_range", "color_primaries", "color_matrix", "color_transfer")
        values = ("pc", "bt470bg", "smpte170m", "smpte2084")
        recipe = recipe_from(
            [row(field, value) for field, value in zip(fields, values, strict=True)]
        )

        choice = recipe.choice("colour")
        assert recipe.spec.colour == ColourTags("smpte170m", "smpte2084", "bt470bg", "pc")
        assert choice.value == "smpte170m/smpte2084/bt470bg/pc"
        assert choice.evidence == tuple(f"{PLATFORM}.{field}[S3]" for field in fields)

    def test_the_profile_and_the_pixel_format_come_from_their_own_rows(self) -> None:
        recipe = recipe_from([row("video_profile", "main"), row("pix_fmt", "yuv420p10le")])

        video = recipe.spec.video
        assert (video.profile, video.pix_fmt) == ("main", "yuv420p10le")
        assert recipe.choice("video_profile").evidence == (f"{PLATFORM}.video_profile[S3]",)
        assert recipe.choice("pix_fmt").evidence == (f"{PLATFORM}.pix_fmt[S3]",)

    def test_the_level_is_kept_as_the_text_ffmpeg_takes(self) -> None:
        recipe = recipe_from([row("level_max", 4)])

        assert (recipe.spec.level, recipe.choice("level").value) == ("4.0", "4.0")

    def test_the_fallbacks_are_logged_as_decisions(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.deliver_platform"):
            recipe_from([], [delivery_row("level_max", 4.1)])

        messages = [record.getMessage() for record in caplog.records]
        assert f"{PLATFORM} states no level_max: the master's row is used" in messages
        assert (
            f"{PLATFORM} and the master state no keyframe_gap_s: the vertical value stays"
            in messages
        )


class TestVideoRate:
    @pytest.mark.parametrize(
        ("rows", "rates", "source"),
        [
            pytest.param([], ("10M", "12M", "24M"), Source.DEFAULT, id="nothing stated"),
            pytest.param(
                [row("video_bitrate_recommended", 8, "Mbps")],
                ("8M", "9600k", "19200k"),
                Source.PRESET,
                id="recommended",
            ),
            pytest.param(
                [row("video_bitrate_min", 12, "Mbps")],
                ("12M", "14400k", "28800k"),
                Source.PRESET,
                id="floor above the base",
            ),
            pytest.param(
                [row("video_bitrate_max", 6, "Mbps")],
                ("6M", "6M", "12M"),
                Source.PRESET,
                id="cap below the base",
            ),
            pytest.param(
                [row("video_bitrate_max", 11, "Mbps")],
                ("10M", "11M", "22M"),
                Source.DEFAULT,
                id="cap between the base and its peak",
            ),
            pytest.param(
                [row("video_bitrate_max", 25, "Mbps"), row("video_bitrate_min", 516, "kbps")],
                ("10M", "12M", "24M"),
                Source.DEFAULT,
                id="bounds around the base",
            ),
            pytest.param(
                [row("bitrate_range", {"min": 192, "max": 30000}, "kbps")],
                ("10M", "12M", "24M"),
                Source.DEFAULT,
                id="range around the base",
            ),
            pytest.param(
                [row("bitrate_range", {"min": 12000, "max": 30000}, "kbps")],
                ("12M", "14400k", "28800k"),
                Source.PRESET,
                id="range above the base",
            ),
        ],
    )
    def test_the_rate_is_the_base_moved_into_the_bounds(
        self, rows: list[dict[str, Any]], rates: tuple[str, str, str], source: Source
    ) -> None:
        recipe = recipe_from(rows)

        assert rates_of(recipe) == rates
        assert recipe.choice("video_bitrate").source is source

    def test_a_rate_that_the_floor_decided_names_the_floor_row(self) -> None:
        recipe = recipe_from([row("video_bitrate_min", 12, "Mbps")])

        assert recipe.choice("video_bitrate").evidence == (f"{PLATFORM}.video_bitrate_min[S3]",)
        assert recipe.video_kbps == 12000

    def test_a_bound_that_is_stated_is_listed_and_one_that_is_not_is_not(self) -> None:
        recipe = recipe_from([row("video_bitrate_max", 25, "Mbps")])

        names = [choice.name for choice in recipe.choices]
        assert "video_bitrate_cap" in names
        assert "video_bitrate_floor" not in names
        assert recipe.choice("video_bitrate_cap").value == "25M"

    def test_a_floor_above_the_cap_is_refused_with_both_rows(self) -> None:
        rows = [row("video_bitrate_min", 12, "Mbps"), row("video_bitrate_max", 8, "Mbps")]

        with pytest.raises(DeliveryError) as caught:
            recipe_from(rows)

        floor_row, cap_row = (
            f"{PLATFORM}.video_bitrate_min[S3]",
            f"{PLATFORM}.video_bitrate_max[S3]",
        )
        assert str(caught.value) == (
            f"{PLATFORM} asks for a video bit rate of at least 12M ({floor_row}) "
            f"and at most 8M ({cap_row}): no rate satisfies both"
        )

    def test_a_floor_equal_to_the_cap_is_allowed(self) -> None:
        rows = [row("video_bitrate_min", 8, "Mbps"), row("video_bitrate_max", 8, "Mbps")]

        assert rates_of(recipe_from(rows)) == ("8M", "8M", "16M")

    def test_a_bound_is_rounded_toward_the_side_that_keeps_it(self) -> None:
        rows = [row("video_bitrate_min", 5000500, "bps"), row("video_bitrate_max", 7500999, "bps")]

        recipe = recipe_from(rows)

        assert recipe.choice("video_bitrate_floor").value == "5001k"
        assert recipe.choice("video_bitrate_cap").value == "7500k"

    def test_a_base_in_fractions_of_a_kilobit_goes_up_and_its_peak_to_the_nearest_kilobit(
        self,
    ) -> None:
        recipe = recipe_from([row("video_bitrate_recommended", 7500500, "bps")])

        assert rates_of(recipe) == ("7501k", "9001k", "18002k")

    @pytest.mark.parametrize(
        "rows",
        [
            pytest.param(
                [row("video_bitrate_min", 6, "Mbps"), row("bitrate_range", {"min": 9000}, "kbps")],
                id="the range is the higher",
            ),
            pytest.param(
                [row("video_bitrate_min", 9, "Mbps"), row("bitrate_range", {"min": 6000}, "kbps")],
                id="the minimum is the higher",
            ),
            pytest.param([row("bitrate_range", {"min": 9000}, "kbps")], id="the range alone"),
        ],
    )
    def test_the_floor_is_the_highest_minimum_the_rows_state(
        self, rows: list[dict[str, Any]]
    ) -> None:
        assert recipe_from(rows).choice("video_bitrate_floor").value == "9M"

    @pytest.mark.parametrize(
        "rows",
        [
            pytest.param(
                [
                    row("video_bitrate_max", 20, "Mbps"),
                    row("bitrate_range", {"max": 15000}, "kbps"),
                ],
                id="the range is the lower",
            ),
            pytest.param(
                [
                    row("video_bitrate_max", 15, "Mbps"),
                    row("bitrate_range", {"max": 20000}, "kbps"),
                ],
                id="the maximum is the lower",
            ),
            pytest.param([row("bitrate_range", {"max": 15000}, "kbps")], id="the range alone"),
        ],
    )
    def test_the_cap_is_the_lowest_maximum_the_rows_state(self, rows: list[dict[str, Any]]) -> None:
        assert recipe_from(rows).choice("video_bitrate_cap").value == "15M"

    def test_a_bound_names_the_rows_of_every_field_that_states_it(self) -> None:
        recipe = recipe_from(
            [
                row("video_bitrate_min", 6, "Mbps"),
                row("bitrate_range", {"min": 5000, "max": 15000}, "kbps"),
                row("video_bitrate_max", 20, "Mbps"),
            ]
        )

        ids = {field: f"{PLATFORM}.{field}[S3]" for field in VIDEO_BOUND_FIELDS}
        assert recipe.choice("video_bitrate_floor").evidence == (
            ids["video_bitrate_min"],
            ids["bitrate_range"],
        )
        assert recipe.choice("video_bitrate_cap").evidence == (
            ids["video_bitrate_max"],
            ids["bitrate_range"],
        )

    def test_a_refusal_lists_every_row_behind_each_bound(self) -> None:
        rows = [
            row("video_bitrate_min", 12, "Mbps"),
            row("bitrate_range", {"max": 30000}, "kbps"),
            row("video_bitrate_max", 8, "Mbps"),
        ]

        with pytest.raises(DeliveryError) as caught:
            recipe_from(rows)

        minimum, spread, maximum = (f"{PLATFORM}.{field}[S3]" for field in VIDEO_BOUND_FIELDS)
        assert str(caught.value) == (
            f"{PLATFORM} asks for a video bit rate of at least 12M ({minimum}, {spread}) "
            f"and at most 8M ({maximum}, {spread}): no rate satisfies both"
        )

    @pytest.mark.parametrize("bound", ["video_bitrate_min", "video_bitrate_max"])
    def test_a_base_that_sits_exactly_on_a_bound_is_still_what_decides(self, bound: str) -> None:
        recipe = recipe_from([row("video_bitrate_recommended", 8, "Mbps"), row(bound, 8, "Mbps")])

        assert recipe.choice("video_bitrate").evidence == (
            f"{PLATFORM}.video_bitrate_recommended[S3]",
        )


class TestAudioRate:
    @pytest.mark.parametrize(
        ("rows", "delivery_rows", "text", "source"),
        [
            pytest.param([], [], "192k", Source.DEFAULT, id="nothing stated"),
            pytest.param(
                [row("audio_bitrate_recommended", 384, "kbps")], [], "384k", Source.PRESET, id="own"
            ),
            pytest.param(
                [],
                [delivery_row("audio_bitrate_recommended", 256, "kbps")],
                "256k",
                Source.DELIVERY,
                id="the masters",
            ),
            pytest.param(
                [row("audio_bitrate_min", 256, "kbps")], [], "256k", Source.PRESET, id="floor above"
            ),
            pytest.param(
                [row("audio_bitrate_min", 128, "kbps")],
                [],
                "192k",
                Source.DEFAULT,
                id="floor below",
            ),
        ],
    )
    def test_the_rate_is_the_recommended_one_not_below_the_floor(
        self,
        rows: list[dict[str, Any]],
        delivery_rows: list[dict[str, Any]],
        text: str,
        source: Source,
    ) -> None:
        recipe = recipe_from(rows, delivery_rows)

        assert recipe.spec.audio_bitrate == text
        assert recipe.choice("audio_bitrate").source is source

    def test_the_floor_is_listed_when_it_is_stated(self) -> None:
        recipe = recipe_from([row("audio_bitrate_min", 128, "kbps")])

        assert recipe.choice("audio_bitrate_floor").value == "128k"

    def test_the_floor_names_its_own_row_and_not_the_recommended_one(self) -> None:
        recipe = recipe_from(
            [row("audio_bitrate_min", 128, "kbps"), row("audio_bitrate_recommended", 192, "kbps")]
        )

        assert recipe.choice("audio_bitrate_floor").evidence == (
            f"{PLATFORM}.audio_bitrate_min[S3]",
        )

    def test_a_floor_the_master_states_is_listed_with_the_masters_row(self) -> None:
        recipe = recipe_from([], [delivery_row("audio_bitrate_min", 128, "kbps")])

        floor = recipe.choice("audio_bitrate_floor")
        assert (floor.value, floor.source) == ("128k", Source.DELIVERY)
        assert floor.evidence == (f"delivery.audio_bitrate_min[{DELIVERY_SOURCE}]",)

    def test_a_base_in_fractions_of_a_kilobit_goes_up(self) -> None:
        recipe = recipe_from([row("audio_bitrate_recommended", 192500, "bps")])

        assert recipe.spec.audio_bitrate == "193k"


class TestLoudness:
    def test_the_loudness_rows_set_the_target_the_window_and_the_peak_ceiling(self) -> None:
        recipe = recipe_from(
            [
                row("loudness_target_lufs", -16, "LUFS"),
                row("loudness_tolerance_lu", 2, "LU"),
                row("true_peak_max_dbtp", -2, "dBTP"),
            ]
        )

        spec = recipe.spec
        assert (spec.target_lufs, spec.lufs_tolerance, spec.max_true_peak) == (-16.0, 2.0, -2.0)
        assert spec.limiter_ceiling_db == -3.0

    @pytest.mark.parametrize(
        "name", ["loudness_target_lufs", "loudness_tolerance_lu", "true_peak_max_dbtp"]
    )
    def test_each_loudness_value_names_its_own_row(self, name: str) -> None:
        rows = [
            row("loudness_target_lufs", -16, "LUFS"),
            row("loudness_tolerance_lu", 2, "LU"),
            row("true_peak_max_dbtp", -2, "dBTP"),
        ]

        assert recipe_from(rows).choice(name).evidence == (f"{PLATFORM}.{name}[S3]",)

    def test_a_peak_cap_of_zero_is_a_cap_and_not_a_missing_value(self) -> None:
        spec = recipe_from([row("true_peak_max_dbtp", 0, "dBTP")]).spec

        assert (spec.max_true_peak, spec.limiter_ceiling_db) == (0.0, -1.0)

    @pytest.mark.parametrize("cap", [-30, 1])
    def test_a_peak_cap_the_limiter_cannot_hold_is_refused_naming_the_platform(
        self, cap: float
    ) -> None:
        with pytest.raises(
            DeliveryError, match=f"^the {PLATFORM} rows make no valid delivery recipe"
        ):
            recipe_from([row("true_peak_max_dbtp", cap, "dBTP")])


class TestLimits:
    def test_the_duration_and_the_byte_cap_come_with_their_rows(self) -> None:
        recipe = recipe_from(
            [row("duration_s", {"min": 3, "max": 900}, "s"), row("file_size_max", 300, "MB")]
        )

        assert recipe.duration is not None
        assert (recipe.duration.low, recipe.duration.high, recipe.byte_cap) == (
            3.0,
            900.0,
            300_000_000,
        )
        assert recipe.choice("duration_s").value == "3 to 900 s"
        assert recipe.choice("file_size_max").evidence == (f"{PLATFORM}.file_size_max[S3]",)

    def test_a_limit_the_preset_lacks_is_the_masters(self) -> None:
        recipe = recipe_from([], [delivery_row("file_size_max", 100, "MB")])

        assert recipe.byte_cap == 100_000_000
        assert recipe.choice("file_size_max").source is Source.DELIVERY


class TestRecipeRecord:
    def test_an_unknown_choice_is_named_in_the_error(self) -> None:
        with pytest.raises(KeyError, match=f"the {PLATFORM} recipe has no choice named 'nope'"):
            recipe_from().choice("nope")

    def test_a_choice_survives_a_json_round_trip(self) -> None:
        choice = recipe_from([row("keyframe_gap_s", 0.5)]).choice("keyframe_gap_s")

        assert json.loads(json.dumps(choice.as_dict())) == {
            "name": "keyframe_gap_s",
            "value": 0.5,
            "source": "preset",
            "evidence": [PLATFORM_ROW],
        }

    def test_a_choice_without_rows_has_no_evidence(self) -> None:
        assert Choice("level", None, Source.DEFAULT).evidence == ()

    @pytest.mark.parametrize(
        ("pages", "sources"),
        [
            pytest.param(("S3", "S3"), ("S3",), id="one page twice"),
            pytest.param(("S9", "S3"), ("S9", "S3"), id="two pages in the order of the rows"),
        ],
    )
    def test_the_sources_of_a_choice_are_its_pages_each_once(
        self, pages: tuple[str, str], sources: tuple[str, ...]
    ) -> None:
        rows = [
            row("video_bitrate_min", 6, "Mbps", pages[0]),
            row("bitrate_range", {"min": 5000}, "kbps", pages[1]),
        ]

        assert recipe_from(rows).choice("video_bitrate_floor").sources == sources

    @pytest.mark.parametrize("bad", ["x", 3, None])
    @pytest.mark.parametrize("place", ["preset", "delivery"])
    def test_the_presets_must_be_presets(self, place: str, bad: object) -> None:
        real = preset_of(row("keyframe_gap_s", 1))
        arguments = {"preset": (bad, real), "delivery": (real, bad)}[place]

        with pytest.raises(ValueError, match=f"^{place} must be a PlatformPreset, got {bad!r}$"):
            spec_for_platform(*cast("tuple[PlatformPreset, PlatformPreset]", arguments))

    def test_the_vertical_recipe_itself_is_left_alone(self) -> None:
        recipe_from([row("keyframe_gap_s", 0.5)])

        assert VERTICAL.gop_seconds is None
        assert VERTICAL.video.bitrate == "10M"

    def test_a_preset_can_be_its_own_fallback(self) -> None:
        preset = specs_from([row("keyframe_gap_s", 0.5)]).platform(PLATFORM)

        recipe = spec_for_platform(preset, preset)

        assert (recipe.spec.gop_seconds, recipe.choice("keyframe_gap_s").source) == (
            0.5,
            Source.PRESET,
        )
        assert isinstance(preset, PlatformPreset)


FULL_FORMAT = [
    row("fps_range", {"min": 30, "max": 60}, "fps"),
    row("size", {"width": 1080, "height": 1920}, "px"),
    row("size_min", {"width": 540, "height": 960}, "px"),
    row("size_max", {"width": 4096, "height": 4096}, "px"),
    row("width_min", 720, "px"),
    row("width_max", 1920, "px"),
    row("audio_sample_rates", [44100, 48000], "Hz"),
    row("audio_channels", [1, 2]),
]


class TestAcceptedFormat:
    @pytest.mark.parametrize(
        ("rows", "words"),
        [
            pytest.param(
                [row("closed_gop", True)],
                "no frame rate, size or sound format",
                id="nothing stated",
            ),
            pytest.param([FULL_FORMAT[0]], "30 to 60 fps", id="rate"),
            pytest.param(
                [row("fps_range", {"min": 10, "below": 30}, "fps")],
                "10 to under 30 fps",
                id="rate with an open end",
            ),
            pytest.param([FULL_FORMAT[1]], "exactly 1080x1920 px", id="exact size"),
            pytest.param(
                FULL_FORMAT[2:4], "at least 540x960 px, up to 4096x4096 px", id="size limits"
            ),
            pytest.param([FULL_FORMAT[4]], "width at least 720 px", id="narrowest"),
            pytest.param([FULL_FORMAT[5]], "width up to 1920 px", id="widest"),
            pytest.param(FULL_FORMAT[4:6], "width 720 to 1920 px", id="widths"),
            pytest.param([FULL_FORMAT[6]], "sound at 44100 or 48000 Hz", id="sample rates"),
            pytest.param([FULL_FORMAT[7]], "1 or 2 channel(s)", id="channels"),
            pytest.param(
                FULL_FORMAT,
                "30 to 60 fps, exactly 1080x1920 px, at least 540x960 px, up to 4096x4096 px, "
                "width 720 to 1920 px, sound at 44100 or 48000 Hz, 1 or 2 channel(s)",
                id="everything",
            ),
        ],
    )
    def test_the_words_follow_the_rows_the_preset_states(
        self, rows: list[dict[str, Any]], words: str
    ) -> None:
        assert accepted_format(preset_of(*rows)) == words
