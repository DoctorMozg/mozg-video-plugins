from __future__ import annotations

import itertools
import math

import pytest
from ffkit.colour import (
    LUMA_SHIFT_LIMIT,
    STD_RATIO_RANGE,
    ReinhardTransfer,
    Rgb,
    delta_e,
    is_skin,
    lab_stats,
    lab_to_rgb,
    rgb_to_lab,
    skin_weight,
)

SKIN: Rgb = (0.80, 0.60, 0.50)
LEVELS = (0.0, 0.2, 0.5, 0.8, 1.0)


def scatter(base: Rgb, spread: float = 0.1) -> list[Rgb]:
    """A synthetic picture: the colour `base` and its neighbours along each channel."""

    def clamp(value: float) -> float:
        return min(1.0, max(0.0, value))

    return [
        (clamp(base[0] + dr), clamp(base[1] + dg), clamp(base[2] + db))
        for dr, dg, db in itertools.product((-spread, 0, spread), repeat=3)
    ]


class TestLab:
    def test_a_colour_survives_the_round_trip_through_lab(self) -> None:
        for r, g, b in itertools.product(LEVELS, repeat=3):
            rgb = (r, g, b)
            back = lab_to_rgb(rgb_to_lab(rgb))
            assert max(abs(a - b) for a, b in zip(rgb, back, strict=True)) < 1e-4

    def test_black_and_white_sit_at_the_ends_of_lightness(self) -> None:
        black, white = rgb_to_lab((0, 0, 0)), rgb_to_lab((1, 1, 1))
        assert black[0] == pytest.approx(0, abs=1e-6)
        assert white == pytest.approx((100, 0, 0), abs=0.05)

    def test_a_colour_outside_the_gamut_lands_on_its_edge(self) -> None:
        red = lab_to_rgb((50, 120, 90))
        assert all(0.0 <= each <= 1.0 for each in red)


class TestSkin:
    def test_a_skin_tone_is_skin_and_a_blue_sky_is_not(self) -> None:
        assert is_skin(rgb_to_lab(SKIN))
        assert not is_skin(rgb_to_lab((0.3, 0.5, 0.9)))
        assert skin_weight(rgb_to_lab(SKIN)) == 1.0
        assert skin_weight(rgb_to_lab((0.3, 0.5, 0.9))) == 0.0

    def test_skin_pixels_are_left_out_of_the_statistics(self) -> None:
        sky = scatter((0.3, 0.5, 0.9))
        with_skin = lab_stats(sky + [SKIN] * len(sky))
        without = lab_stats(sky)
        assert with_skin.skin_excluded
        assert with_skin.mean == pytest.approx(without.mean)

    def test_a_picture_of_nothing_but_skin_keeps_it_and_says_so(self) -> None:
        stats = lab_stats([SKIN] * 20)
        assert not stats.skin_excluded
        assert stats.count == 20


class TestReinhard:
    def test_the_mean_of_the_source_lands_on_the_target_at_full_strength(self) -> None:
        source = lab_stats(scatter((0.35, 0.5, 0.6)))
        target = lab_stats(scatter((0.45, 0.5, 0.45)))
        moved = ReinhardTransfer.between(source, target, 1.0)
        assert moved.lab(source.mean) == pytest.approx(target.mean, abs=0.3)

    def test_it_closes_part_of_the_gap_by_the_strength(self) -> None:
        source = lab_stats(scatter((0.35, 0.5, 0.6)))
        target = lab_stats(scatter((0.5, 0.5, 0.4)))
        before = delta_e(source.mean, target.mean)
        half = delta_e(ReinhardTransfer.between(source, target, 0.5).lab(source.mean), target.mean)
        assert half == pytest.approx(before / 2, rel=0.1)
        assert ReinhardTransfer.between(source, target, 0.0).lab(source.mean) == source.mean

    def test_the_spread_ratio_and_the_lightness_shift_are_clamped(self) -> None:
        narrow = lab_stats(scatter((0.3, 0.3, 0.3), 0.02))
        wide = lab_stats(scatter((0.8, 0.8, 0.8), 0.3))
        moved = ReinhardTransfer.between(narrow, wide)
        assert moved.ratio == (STD_RATIO_RANGE[1],) * 3
        assert moved.shift[0] == LUMA_SHIFT_LIMIT
        back = ReinhardTransfer.between(wide, narrow)
        assert back.ratio == (STD_RATIO_RANGE[0],) * 3
        assert back.shift[0] == -LUMA_SHIFT_LIMIT

    def test_a_flat_source_is_not_stretched_without_end(self) -> None:
        flat = lab_stats([(0.4, 0.4, 0.4)] * 10)
        moved = ReinhardTransfer.between(flat, lab_stats(scatter((0.5, 0.5, 0.5), 0.3)))
        assert moved.ratio == (1.0, 1.0, 1.0)

    def test_skin_coloured_points_move_less_than_others_by_the_same_shift(self) -> None:
        source = lab_stats(scatter((0.35, 0.5, 0.6)))
        target = lab_stats(scatter((0.2, 0.5, 0.7)))
        moved = ReinhardTransfer.between(source, target, 1.0)
        skin_lab = rgb_to_lab(SKIN)
        grey_lab = rgb_to_lab((0.5, 0.5, 0.5))
        skin_move = math.dist(moved.lab(skin_lab), skin_lab)
        grey_move = math.dist(moved.lab(grey_lab), grey_lab)
        assert skin_move < grey_move * 0.5

    def test_a_strength_outside_zero_to_one_is_refused(self) -> None:
        stats = lab_stats(scatter((0.5, 0.5, 0.5)))
        with pytest.raises(ValueError, match="strength"):
            ReinhardTransfer.between(stats, stats, 1.5)


class TestRangeLimit:
    """A match must not push a picture that sat inside range onto or past its edges."""

    EDGE = 0.9995

    def push_up(self) -> ReinhardTransfer:
        dark = lab_stats(scatter((0.55, 0.55, 0.55), 0.1))
        bright = lab_stats(scatter((0.9, 0.9, 0.9), 0.1))
        return ReinhardTransfer.between(dark, bright, 1.0)

    def test_a_bright_source_is_not_pushed_onto_the_top_edge(self) -> None:
        moved = self.push_up()
        ramp = [(v, v, v) for v in (0.80, 0.85, 0.90, 0.94, 0.97, 0.99)]
        out = [moved.rgb(pixel) for pixel in ramp]
        at_edge = sum(1 for pixel in out if max(pixel) >= self.EDGE)
        assert at_edge == sum(1 for pixel in ramp if max(pixel) >= self.EDGE) == 0

    def test_the_ramp_stays_monotone_through_the_knee(self) -> None:
        moved = self.push_up()
        levels = [i / 100 for i in range(60, 101)]
        out = [moved.rgb((v, v, v))[1] for v in levels]
        assert all(later >= earlier for earlier, later in itertools.pairwise(out))
        assert len(set(round(v, 4) for v in out[-10:])) > 5

    def test_a_dark_source_is_not_pushed_onto_the_bottom_edge(self) -> None:
        bright = lab_stats(scatter((0.5, 0.5, 0.5), 0.1))
        dark = lab_stats(scatter((0.15, 0.15, 0.15), 0.1))
        moved = ReinhardTransfer.between(bright, dark, 1.0)
        out = [moved.rgb((v, v, v)) for v in (0.02, 0.05, 0.1, 0.2)]
        assert min(min(pixel) for pixel in out) > 1 - self.EDGE

    def test_a_pixel_on_the_edge_stays_there_and_none_leaves_range(self) -> None:
        moved = self.push_up()
        assert moved.rgb((1.0, 1.0, 1.0)) == (1.0, 1.0, 1.0)
        for r, g, b in itertools.product(LEVELS, repeat=3):
            assert all(0.0 <= each <= 1.0 for each in moved.rgb((r, g, b)))

    def test_moves_that_stay_clear_of_the_edges_pass_unchanged(self) -> None:
        moved = ReinhardTransfer.between(
            lab_stats(scatter((0.35, 0.5, 0.6))), lab_stats(scatter((0.45, 0.5, 0.45))), 1.0
        )
        mid = (0.4, 0.5, 0.5)
        assert moved.rgb(mid) == pytest.approx(lab_to_rgb(moved.lab(rgb_to_lab(mid))), abs=1e-9)
