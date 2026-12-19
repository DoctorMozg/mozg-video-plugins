from __future__ import annotations

from fractions import Fraction

import pytest
from ffkit.timecode import exact_rate, frames_at, seconds_to_frames, whole_rate


class TestRates:
    @pytest.mark.parametrize(
        ("fps", "exact", "whole"),
        [
            (1, Fraction(1), 1),
            (59.94, Fraction(60000, 1001), 60),
            (24, Fraction(24), 24),
            (23.976, Fraction(24000, 1001), 24),
            (29.97, Fraction(30000, 1001), 30),
        ],
    )
    def test_ntsc_rates_are_fractions_and_count_in_whole_frames(
        self, fps: float, exact: Fraction, whole: int
    ) -> None:
        assert (exact_rate(fps), whole_rate(fps)) == (exact, whole)

    def test_halves_round_up_where_round_would_take_them_to_even(self) -> None:
        assert seconds_to_frames(0.5, 5) == 3
        assert seconds_to_frames(0.35, 24) == 8

    def test_a_shot_lasts_one_frame_at_least(self) -> None:
        assert frames_at(0.001, 24) == 1

    @pytest.mark.parametrize("bad", [-1.0, float("nan"), True])
    def test_a_bad_length_is_refused(self, bad: float) -> None:
        with pytest.raises(ValueError, match="seconds"):
            seconds_to_frames(bad, 24)
