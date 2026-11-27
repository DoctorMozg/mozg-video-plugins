"""Numbers read off small made-up pictures: each reacts to the fault it is there to catch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError

import numpy as np
import pytest
from dvrkit import picture_metrics
from dvrkit.ink import Pixels
from dvrkit.picture_metrics import (
    PictureStats,
    clipped_percent,
    luma,
    measure,
    shadow_chroma,
    specks,
)

Color = tuple[int, int, int]
RED: Color = (255, 0, 0)
GREEN: Color = (0, 255, 0)
BLUE: Color = (0, 0, 255)
WHITE: Color = (255, 255, 255)


def flat(red: int, green: int, blue: int, size: int = 20) -> Pixels:
    pixels = np.empty((size, size, 3), dtype=np.uint8)
    pixels[:] = (red, green, blue)
    return pixels


def with_pixel(background: Pixels, color: Color, at: tuple[int, int] = (10, 10)) -> Pixels:
    dotted = background.copy()
    dotted[at] = color
    return dotted


def with_dot(background: Pixels, level: int, at: tuple[int, int] = (10, 10)) -> Pixels:
    return with_pixel(background, (level, level, level), at)


def black_with(rows: slice, columns: slice, size: int = 20) -> Pixels:
    """A black picture with a white rectangle on it."""
    pixels = flat(0, 0, 0, size)
    pixels[rows, columns] = 255
    return pixels


def checkerboard(size: int, block: int = 1) -> Pixels:
    """White and black squares `block` pixels wide, white at the top left."""
    rows, columns = np.indices((size, size))
    pixels = np.zeros((size, size, 3), dtype=np.uint8)
    pixels[(rows // block + columns // block) % 2 == 0] = 255
    return pixels


def ramp_across(channel: int = 0) -> Pixels:
    """Ten rows of 256 columns, one channel rising from 0 to 255 and the others black."""
    pixels = np.zeros((10, 256, 3), dtype=np.uint8)
    pixels[:, :, channel] = np.arange(256, dtype=np.uint8)
    return pixels


@pytest.fixture
def noisy() -> Pixels:
    return np.random.default_rng(11).integers(0, 256, (30, 40, 3), dtype=np.uint8)


@pytest.fixture
def red_is_luma(monkeypatch: pytest.MonkeyPatch) -> None:
    """Luma read off the red channel alone, so a limit can be met exactly with whole numbers."""
    monkeypatch.setattr(picture_metrics, "LUMA_WEIGHTS", np.array([1.0, 0.0, 0.0]))


class TestLuma:
    @pytest.mark.parametrize("level", [0, 1, 100, 128, 254, 255])
    def test_gray_keeps_its_level_in_every_pixel(self, level: int) -> None:
        assert luma(flat(level, level, level)) == pytest.approx(np.full((20, 20), float(level)))

    def test_green_counts_most_and_blue_least(self) -> None:
        red, green, blue = (luma(flat(*c)).mean() for c in [RED, GREEN, BLUE])
        assert red == pytest.approx(0.2126 * 255)
        assert green == pytest.approx(0.7152 * 255)
        assert blue == pytest.approx(0.0722 * 255)

    def test_a_mixed_pixel_is_the_weighted_sum_and_is_not_rounded(self) -> None:
        assert luma(flat(10, 20, 30))[0, 0] == pytest.approx(18.596)

    def test_there_is_one_value_per_pixel_with_the_rows_and_columns_kept(self) -> None:
        pixels = np.zeros((3, 5, 3), dtype=np.uint8)
        pixels[1, 4] = WHITE
        values = luma(pixels)
        assert values.shape == (3, 5)
        assert values.dtype == np.float64
        assert values[1, 4] == pytest.approx(255.0)
        assert values.sum() == pytest.approx(255.0)

    def test_the_picture_itself_is_left_alone(self, noisy: Pixels) -> None:
        before = noisy.copy()
        luma(noisy)
        assert np.array_equal(noisy, before)


class TestClippedPercent:
    def test_half_white_is_fifty_percent(self) -> None:
        assert clipped_percent(black_with(slice(0, 10), slice(None))) == pytest.approx(50.0)

    def test_250_counts_and_249_does_not(self) -> None:
        # The limits were set against stills measured at this level, so it is pinned by value.
        assert clipped_percent(flat(250, 0, 0)) == 100.0
        assert clipped_percent(flat(249, 0, 0)) == 0.0

    @pytest.mark.parametrize("channel", [0, 1, 2], ids=["red", "green", "blue"])
    def test_one_clipped_channel_is_enough_and_the_others_do_not_matter(self, channel: int) -> None:
        clipped, below = [0, 0, 0], [0, 0, 0]
        clipped[channel], below[channel] = 250, 249
        assert clipped_percent(flat(*clipped)) == 100.0
        assert clipped_percent(flat(*below)) == 0.0

    def test_a_pixel_with_all_three_channels_clipped_counts_once(self) -> None:
        assert clipped_percent(flat(255, 255, 255)) == 100.0

    @pytest.mark.parametrize("color", [(0, 0, 0), (30, 30, 30), (128, 128, 128), (249, 249, 249)])
    def test_a_picture_below_the_level_has_none(self, color: Color) -> None:
        assert clipped_percent(flat(*color)) == 0.0

    def test_one_clipped_pixel_in_four_hundred_is_a_quarter_of_a_percent(self) -> None:
        assert clipped_percent(with_dot(flat(0, 0, 0), 255)) == pytest.approx(0.25)

    def test_the_share_does_not_depend_on_the_size_of_the_picture(self) -> None:
        small = np.zeros((4, 8, 3), dtype=np.uint8)
        small[:, :2] = 255
        large = np.zeros((40, 80, 3), dtype=np.uint8)
        large[:, :20] = 255
        assert clipped_percent(small) == clipped_percent(large) == pytest.approx(25.0)

    def test_a_gradient_clips_in_its_last_six_levels(self) -> None:
        assert clipped_percent(ramp_across()) == pytest.approx(6 / 256 * 100)

    def test_the_picture_itself_is_left_alone(self, noisy: Pixels) -> None:
        before = noisy.copy()
        clipped_percent(noisy)
        assert np.array_equal(noisy, before)


class TestShadowChroma:
    def test_a_neutral_picture_has_no_color_in_its_shadows(self) -> None:
        pixels = flat(200, 200, 200)
        pixels[:10] = (20, 20, 20)
        assert shadow_chroma(pixels) == pytest.approx(0.0)

    def test_an_olive_cast_in_the_dark_half_shows(self) -> None:
        pixels = flat(200, 200, 200)
        pixels[:10] = (30, 28, 12)
        assert shadow_chroma(pixels) == pytest.approx(18.0)

    def test_the_shadows_are_the_darkest_quarter_of_the_picture(self) -> None:
        # Twenty rows from dark to light, row n spread n levels: the darkest five hold 0 to 4, so 2.
        pixels = np.empty((20, 20, 3), dtype=np.uint8)
        for row in range(20):
            level = 10 * (row + 1)
            pixels[row] = (level + row, level, level)
        assert shadow_chroma(pixels) == pytest.approx(2.0)

    def test_the_quarter_is_exactly_25_percent_of_the_pixels(self) -> None:
        # A hundred pixels, pixel n spread n levels: the darkest 25 hold 0 to 24, so 12.
        pixels = np.zeros((10, 10, 3), dtype=np.uint8)
        for n in range(100):
            pixels[n // 10, n % 10] = (2 * n, n, n)
        assert shadow_chroma(pixels) == pytest.approx(12.0)

    def test_color_in_the_bright_part_is_not_a_cast_in_the_shadows(self) -> None:
        pixels = flat(20, 20, 20)
        pixels[10:] = (250, 150, 20)
        assert shadow_chroma(pixels) == pytest.approx(0.0)

    @pytest.mark.parametrize("color", [(0, 0, 0), (50, 40, 30), (255, 255, 255), (128, 128, 128)])
    def test_a_flat_picture_gives_a_number_and_not_nothing(self, color: Color) -> None:
        assert shadow_chroma(flat(*color)) == pytest.approx(max(color) - min(color))

    @pytest.mark.parametrize(
        "channels",
        [(10, 20, 40), (10, 40, 20), (20, 10, 40), (20, 40, 10), (40, 10, 20), (40, 20, 10)],
    )
    def test_the_spread_is_strongest_minus_weakest_whichever_channels_they_are(
        self, channels: Color
    ) -> None:
        assert shadow_chroma(flat(*channels)) == pytest.approx(30.0)

    def test_a_red_ramp_has_a_cast_that_is_its_own_level_in_the_dark_quarter(self) -> None:
        # Columns 0 to 63 are the darkest quarter, and their spread is the red level itself.
        assert shadow_chroma(ramp_across()) == pytest.approx(31.5)

    def test_a_gray_ramp_has_no_cast_at_all(self) -> None:
        gray = np.repeat(ramp_across()[:, :, :1], 3, axis=2)
        assert shadow_chroma(gray) == 0.0

    def test_in_a_picture_of_two_pixels_only_the_darker_is_a_shadow(self) -> None:
        pixels = np.array([[[30, 28, 12], [200, 100, 50]]], dtype=np.uint8)
        assert shadow_chroma(pixels) == pytest.approx(18.0)

    def test_a_single_pixel_is_its_own_shadow(self) -> None:
        assert shadow_chroma(np.array([[[10, 20, 30]]], dtype=np.uint8)) == pytest.approx(20.0)

    def test_the_cast_is_the_mean_of_the_shadows_and_not_their_middle_value(self) -> None:
        # The darkest 25 of 100 are 20 black pixels and 5 dark red ones: mean 8, middle value 0.
        pixels = flat(255, 255, 255, 10)
        pixels[:2] = (0, 0, 0)
        pixels[2, :5] = (40, 0, 0)
        assert shadow_chroma(pixels) == pytest.approx(8.0)

    def test_the_picture_itself_is_left_alone(self, noisy: Pixels) -> None:
        before = noisy.copy()
        shadow_chroma(noisy)
        assert np.array_equal(noisy, before)


class TestSpecks:
    def test_a_white_dot_on_black_is_one_speck(self) -> None:
        assert specks(with_dot(flat(0, 0, 0), 255)) == 1

    @pytest.mark.parametrize("color", [(0, 0, 0), (255, 255, 255), (128, 128, 128), (30, 28, 12)])
    def test_a_clean_flat_picture_has_none(self, color: Color) -> None:
        assert specks(flat(*color)) == 0

    def test_a_gradient_has_none(self) -> None:
        assert specks(ramp_across()) == 0
        assert specks(ramp_across(channel=1)) == 0

    def test_a_dot_on_a_mid_gray_is_not_black_gone_wrong(self) -> None:
        assert specks(with_dot(flat(128, 128, 128), 255)) == 0

    def test_a_dot_on_a_dark_color_is_a_speck_too(self) -> None:
        assert specks(with_dot(flat(30, 28, 12), 255)) == 1

    def test_a_dot_must_stand_more_than_90_levels_over_its_surround(self) -> None:
        # Like the clip level, these figures are what the limits were calibrated on. Colors put
        # the lumas 0.2 either side of the figure (89.8, 90.2): gray lands on a float's last digit.
        assert specks(with_pixel(flat(0, 0, 0), (89, 90, 90))) == 0
        assert specks(with_pixel(flat(0, 0, 0), (91, 90, 90))) == 1

    def test_a_surround_of_60_is_no_longer_dark_but_59_is(self) -> None:
        assert specks(with_dot(flat(60, 59, 59), 255)) == 1
        assert specks(with_dot(flat(61, 60, 60), 255)) == 0

    def test_a_dot_is_judged_by_its_step_over_the_surround_and_not_by_its_own_level(self) -> None:
        assert specks(with_dot(flat(50, 50, 50), 120)) == 0
        assert specks(with_dot(flat(50, 50, 50), 150)) == 1

    def test_a_line_two_pixels_wide_is_still_a_speck_and_three_is_texture(self) -> None:
        assert specks(black_with(slice(None), slice(9, 11))) == 40
        assert specks(black_with(slice(None), slice(9, 12))) == 0

    def test_the_edge_of_a_bright_area_is_not_a_speck(self) -> None:
        assert specks(black_with(slice(None), slice(10, None))) == 0

    def test_a_bright_line_three_pixels_wide_is_not_a_speck_but_one_pixel_wide_is(self) -> None:
        assert specks(black_with(slice(None), slice(9, 12))) == 0
        assert specks(black_with(slice(None), slice(10, 11))) == 20

    @pytest.mark.parametrize(
        "line",
        [
            pytest.param((slice(None), slice(10, 11)), id="vertical"),
            pytest.param((slice(10, 11), slice(None)), id="horizontal"),
        ],
    )
    def test_a_bright_line_one_pixel_wide_counts_pixel_by_pixel_in_any_direction(
        self, line: tuple[slice, slice]
    ) -> None:
        assert specks(black_with(*line)) == 20

    def test_a_diagonal_one_pixel_wide_counts_pixel_by_pixel_too(self) -> None:
        pixels = flat(0, 0, 0)
        for n in range(20):
            pixels[n, n] = 255
        assert specks(pixels) == 20

    def test_every_dot_is_counted(self) -> None:
        pixels = with_dot(with_dot(flat(0, 0, 0), 255, (3, 3)), 255, (15, 15))
        assert specks(pixels) == 2

    @pytest.mark.parametrize(
        ("side", "flagged"),
        [(1, 1), (2, 4), (3, 9), (4, 12), (6, 12), (10, 12)],
    )
    def test_a_bright_square_is_flagged_all_over_up_to_3_pixels_and_at_its_corners_beyond(
        self, side: int, flagged: int
    ) -> None:
        # A corner pixel has 9 of its 25 neighbors at its level, and its two neighbors on the
        # edge 12; from the third on the median is bright. So 3 pixels at each of the 4 corners.
        pixels = flat(0, 0, 0, 30)
        pixels[10 : 10 + side, 10 : 10 + side] = 255
        assert specks(pixels) == flagged

    @pytest.mark.parametrize("size", [10, 20, 40])
    def test_a_fine_checkerboard_is_texture_inside_and_only_its_outer_rings_are_flagged(
        self, size: int
    ) -> None:
        # The median window is mirrored at the border, which tips half the white pixels there.
        assert specks(checkerboard(size)) == 2 * size - 4

    @pytest.mark.parametrize("block", [3, 4, 6])
    def test_a_checkerboard_of_squares_3_pixels_or_wider_has_no_specks(self, block: int) -> None:
        assert specks(checkerboard(48, block)) == 0

    @pytest.mark.parametrize(
        "at",
        [(0, 0), (0, 19), (19, 0), (19, 19), (0, 10), (19, 10), (10, 0), (10, 19)],
    )
    def test_a_dot_in_a_corner_or_on_an_edge_of_the_frame_is_a_speck(
        self, at: tuple[int, int]
    ) -> None:
        assert specks(with_dot(flat(0, 0, 0), 255, at)) == 1

    @pytest.mark.parametrize(
        ("columns", "flagged"),
        [
            pytest.param(slice(0, 1), 20, id="1-wide-at-the-left-edge"),
            pytest.param(slice(0, 2), 0, id="2-wide-at-the-left-edge"),
            pytest.param(slice(0, 3), 0, id="3-wide-at-the-left-edge"),
            pytest.param(slice(19, 20), 20, id="1-wide-at-the-right-edge"),
            pytest.param(slice(18, 20), 0, id="2-wide-at-the-right-edge"),
        ],
    )
    def test_a_line_against_the_edge_is_judged_with_the_edge_mirrored(
        self, columns: slice, flagged: int
    ) -> None:
        # The border pixels are repeated in the neighborhood, so a 2-wide line fills 4 of 5 places.
        assert specks(black_with(slice(None), columns)) == flagged

    def test_a_square_in_the_corner_loses_the_pixel_that_the_mirror_fills_up(self) -> None:
        assert specks(black_with(slice(0, 2), slice(0, 2))) == 3

    @pytest.mark.parametrize("shape", [(1, 1), (1, 5), (5, 1), (2, 2), (3, 3)])
    def test_pictures_smaller_than_the_window_still_measure(self, shape: tuple[int, int]) -> None:
        assert specks(np.zeros((*shape, 3), dtype=np.uint8)) == 0

    def test_a_dot_in_a_picture_smaller_than_the_window_is_still_found(self) -> None:
        assert specks(with_dot(flat(0, 0, 0, 3), 255, (1, 1))) == 1

    def test_the_count_is_a_plain_integer(self) -> None:
        assert type(specks(with_dot(flat(0, 0, 0), 255))) is int

    def test_the_picture_itself_is_left_alone(self, noisy: Pixels) -> None:
        before = noisy.copy()
        specks(noisy)
        assert np.array_equal(noisy, before)


@pytest.mark.usefixtures("red_is_luma")
class TestSpeckLimitsExactly:
    """With the red channel as luma the limits are met on the nose, which color weights cannot."""

    def test_a_dot_exactly_90_levels_over_its_surround_is_not_a_speck_and_91_is(self) -> None:
        assert specks(with_pixel(flat(0, 0, 0), (90, 0, 0))) == 0
        assert specks(with_pixel(flat(0, 0, 0), (91, 0, 0))) == 1

    def test_the_step_is_taken_from_the_level_of_the_surround(self) -> None:
        background = flat(50, 0, 0)
        assert specks(with_pixel(background, (140, 0, 0))) == 0
        assert specks(with_pixel(background, (141, 0, 0))) == 1

    def test_a_surround_exactly_60_is_not_dark_but_59_is(self) -> None:
        assert specks(with_pixel(flat(60, 0, 0), (255, 0, 0))) == 0
        assert specks(with_pixel(flat(59, 0, 0), (255, 0, 0))) == 1


class TestMeasure:
    def test_it_gathers_all_four_numbers_of_one_picture(self) -> None:
        # 20 x 20 olive pixels, a white band three rows tall at the top, and one white dot below it.
        pixels = flat(30, 28, 12)
        pixels[:3] = 255
        stats = measure(with_dot(pixels, 255, (10, 10)))
        olive = 0.2126 * 30 + 0.7152 * 28 + 0.0722 * 12
        assert stats.mean_luma == pytest.approx((61 * 255 + 339 * olive) / 400)
        assert stats.clipped_percent == pytest.approx(61 / 400 * 100)
        assert stats.shadow_chroma == pytest.approx(18.0)
        assert stats.specks == 1

    def test_flat_black_is_all_zero(self) -> None:
        assert measure(flat(0, 0, 0)) == PictureStats(0.0, 0.0, 0.0, 0)

    def test_flat_white_is_all_light_and_no_cast(self) -> None:
        stats = measure(flat(255, 255, 255))
        assert stats.mean_luma == pytest.approx(255.0)
        assert (stats.clipped_percent, stats.shadow_chroma, stats.specks) == (100.0, 0.0, 0)

    def test_flat_gray_is_mid_level_and_unclipped(self) -> None:
        stats = measure(flat(128, 128, 128))
        assert stats.mean_luma == pytest.approx(128.0)
        assert (stats.clipped_percent, stats.shadow_chroma, stats.specks) == (0.0, 0.0, 0)

    def test_a_red_gradient_has_all_four_numbers_that_follow_from_its_levels(self) -> None:
        stats = measure(ramp_across())
        assert stats.mean_luma == pytest.approx(0.2126 * 127.5)
        assert stats.clipped_percent == pytest.approx(6 / 256 * 100)
        assert stats.shadow_chroma == pytest.approx(31.5)
        assert stats.specks == 0

    def test_each_number_is_the_one_of_its_own_function(self, noisy: Pixels) -> None:
        stats = measure(noisy)
        assert stats.mean_luma == pytest.approx(float(luma(noisy).mean()))
        assert stats.clipped_percent == clipped_percent(noisy)
        assert stats.shadow_chroma == shadow_chroma(noisy)
        assert stats.specks == specks(noisy)

    @pytest.mark.parametrize("shape", [(1, 1), (1, 7), (7, 1)])
    def test_the_smallest_pictures_measure_too(self, shape: tuple[int, int]) -> None:
        stats = measure(np.full((*shape, 3), (10, 20, 30), dtype=np.uint8))
        assert stats.mean_luma == pytest.approx(18.596)
        assert stats.shadow_chroma == pytest.approx(20.0)

    def test_the_stats_are_values_that_cannot_be_changed(self) -> None:
        stats = measure(flat(0, 0, 0))
        with pytest.raises(FrozenInstanceError):
            stats.specks = 3  # type: ignore[misc]
        assert stats == PictureStats(0.0, 0.0, 0.0, 0)

    def test_the_picture_itself_is_left_alone(self, noisy: Pixels) -> None:
        before = noisy.copy()
        measure(noisy)
        assert np.array_equal(noisy, before)


PICTURE_FUNCTIONS: dict[str, Callable[[Pixels], object]] = {
    "luma": luma,
    "clipped_percent": clipped_percent,
    "shadow_chroma": shadow_chroma,
    "specks": specks,
    "measure": measure,
}
FUNCTIONS = pytest.mark.parametrize(
    "function", list(PICTURE_FUNCTIONS.values()), ids=list(PICTURE_FUNCTIONS)
)


class TestNotAPicture:
    @FUNCTIONS
    @pytest.mark.parametrize(
        "shape",
        [
            pytest.param((20, 20), id="gray"),
            pytest.param((20, 20, 1), id="one-channel"),
            pytest.param((20, 20, 4), id="with-alpha"),
            pytest.param((3, 20, 20), id="channels-first"),
            pytest.param((2, 20, 20, 3), id="a-stack"),
            pytest.param((20,), id="a-row"),
            pytest.param((0, 20, 3), id="no-rows"),
            pytest.param((20, 0, 3), id="no-columns"),
            pytest.param((0, 0, 3), id="nothing-at-all"),
        ],
    )
    def test_anything_but_a_non_empty_height_width_3_array_is_refused(
        self, function: Callable[[Pixels], object], shape: tuple[int, ...]
    ) -> None:
        with pytest.raises(ValueError, match="height x width x 3") as caught:
            function(np.zeros(shape, dtype=np.uint8))
        assert str(shape) in str(caught.value)

    @FUNCTIONS
    @pytest.mark.parametrize("dtype", [np.float64, np.float32, np.int64, np.uint16, np.bool_])
    def test_values_that_are_not_bytes_are_refused_not_read_on_some_other_scale(
        self, function: Callable[[Pixels], object], dtype: type
    ) -> None:
        with pytest.raises(ValueError, match=rf"got {np.dtype(dtype)} array"):
            function(np.zeros((20, 20, 3), dtype=dtype))

    @FUNCTIONS
    @pytest.mark.parametrize("value", [[[[0, 0, 0]]], None, "pixels", b"abc"])
    def test_something_that_is_not_an_array_is_refused_and_its_type_named(
        self, function: Callable[[Pixels], object], value: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"got {type(value).__name__}$"):
            function(value)  # type: ignore[arg-type]

    @FUNCTIONS
    def test_a_read_only_picture_and_a_strided_view_are_pictures_too(
        self, function: Callable[[Pixels], object], noisy: Pixels
    ) -> None:
        noisy.setflags(write=False)
        function(noisy)
        function(noisy[::2, ::3])
