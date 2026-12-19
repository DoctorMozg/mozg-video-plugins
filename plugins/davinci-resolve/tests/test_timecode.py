"""Frame and timecode conversions: every still and marker relies on them."""

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest
from dvrkit.timecode import (
    MAX_HOURS,
    exact_rate,
    seconds_to_frames,
    to_frames,
    to_timecode,
    whole_rate,
)

FPS = 30
# 100 hours, written out so the ceiling test does not lean on MAX_HOURS.
CEILING_SECONDS = 360_000
NOT_SECONDS = [True, False, "3", b"3", None, [1], 1 + 0j, Fraction(3, 2), Decimal("1.5")]
NOT_RATES = [0, -1, 24.0, 23.976, True, False, "24", None, float("nan")]


class Printed(float):
    """A float that prints as no decimal, the way numpy 2 prints np.float64(0.35)."""

    def __repr__(self) -> str:
        return f"Printed({float(self)})"


class Counted(int):
    """An int that prints as no number, the way an IntEnum member does."""

    def __repr__(self) -> str:
        return f"Counted({int(self)})"


class TestToFrames:
    @pytest.mark.parametrize(
        ("timecode", "frames"),
        [
            ("00:00:00:00", 0),
            ("00:00:00:29", 29),
            ("00:00:01:00", 30),
            ("00:01:00:00", 1800),
            ("01:00:00:00", 108000),
            ("01:00:25:22", 108000 + 25 * 30 + 22),
        ],
    )
    def test_each_field_counts_at_its_own_weight(self, timecode: str, frames: int) -> None:
        assert to_frames(timecode, FPS) == frames

    @pytest.mark.parametrize(("fps", "second"), [(24, 24), (25, 25), (30, 30), (60, 60)])
    def test_the_frame_rate_sets_the_weight_of_a_second(self, fps: int, second: int) -> None:
        assert to_frames("00:00:01:00", fps) == second
        assert to_frames("01:00:00:00", fps) == 3600 * fps

    @pytest.mark.parametrize(
        "timecode",
        [
            "",
            "1:00:00:00",
            "01:00:00",
            "01:00:00:0a",
            "01:60:00:00",
            "01:00:60:00",
            "01:00:00:30",
            "01:00:00:00\n",
            "\n01:00:00:00",
            "01:00:00:00 ",
            "\u0660\u0661:\u0660\u0660:\u0660\u0660:\u0660\u0660",
        ],
    )
    def test_a_malformed_or_impossible_timecode_is_refused(self, timecode: str) -> None:
        with pytest.raises(ValueError, match="timecode"):
            to_frames(timecode, FPS)

    def test_the_last_frame_of_a_second_exists_only_below_the_frame_rate(self) -> None:
        assert to_frames("00:00:00:23", 24) == 23
        with pytest.raises(ValueError, match="24 fps"):
            to_frames("00:00:00:24", 24)

    def test_a_drop_frame_timecode_is_refused_with_the_reason(self) -> None:
        with pytest.raises(ValueError, match="drop-frame timecodes are not supported"):
            to_frames("01:00:00;00", FPS)

    def test_the_frame_rate_is_never_assumed(self) -> None:
        with pytest.raises(TypeError):
            to_frames("00:00:01:00")  # type: ignore[call-arg]


class TestToTimecode:
    @pytest.mark.parametrize("frames", [0, 1, 29, 30, 1799, 1800, 108000, 108772, 359999])
    @pytest.mark.parametrize("fps", [24, 25, 30])
    def test_a_timecode_converts_back_to_the_frame_it_came_from(
        self, frames: int, fps: int
    ) -> None:
        assert to_frames(to_timecode(frames, fps), fps) == frames

    def test_the_fields_are_zero_padded(self) -> None:
        assert to_timecode(108000 + 61, FPS) == "01:00:02:01"

    def test_the_frame_rate_sets_where_a_second_ends(self) -> None:
        assert to_timecode(25, 25) == "00:00:01:00"
        assert to_timecode(25, 30) == "00:00:00:25"

    def test_a_negative_frame_is_refused(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            to_timecode(-1, FPS)

    def test_the_last_two_digit_hour_fits_and_the_next_does_not(self) -> None:
        assert to_timecode((MAX_HOURS + 1) * 3600 * FPS - 1, FPS) == "99:59:59:29"
        with pytest.raises(ValueError, match="two-digit hour"):
            to_timecode((MAX_HOURS + 1) * 3600 * FPS, FPS)

    def test_the_frame_rate_is_never_assumed(self) -> None:
        with pytest.raises(TypeError):
            to_timecode(30)  # type: ignore[call-arg]


class TestFrameRate:
    @pytest.mark.parametrize("fps", [0, -24, 29.97, 23.976, "30", None, True, False])
    def test_only_a_whole_number_of_frames_per_second_is_accepted(self, fps: object) -> None:
        with pytest.raises(ValueError, match="whole number"):
            to_frames("00:00:00:00", fps)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="whole number"):
            to_timecode(0, fps)  # type: ignore[arg-type]


class TestWholeRate:
    @pytest.mark.parametrize(
        ("fps", "rate"),
        [
            (1, Fraction(1)),
            (24, Fraction(24)),
            (23.976, Fraction(24000, 1001)),
            (29.97, Fraction(30000, 1001)),
            (59.94, Fraction(60000, 1001)),
        ],
    )
    def test_exact_playback_duration(self, fps: float, rate: Fraction) -> None:
        assert 600 / exact_rate(fps) == 600 / rate

    @pytest.mark.parametrize(
        ("fps", "whole"),
        [(24, 24), (23.976, 24), (29.97, 30), (25.5, 26), (24.49, 24), (0.2, 1), (59.94, 60)],
    )
    def test_a_rate_counts_in_the_nearest_whole_rate_a_half_up(
        self, fps: float, whole: int
    ) -> None:
        assert whole_rate(fps) == whole

    @pytest.mark.parametrize("fps", [0, -24, float("nan"), float("inf"), "24", None, True])
    def test_what_is_no_rate_is_refused(self, fps: object) -> None:
        with pytest.raises(ValueError, match="positive finite number"):
            whole_rate(fps)  # type: ignore[arg-type]


class TestSecondsToFrames:
    @pytest.mark.parametrize("fps", [1, 24, 60])
    @pytest.mark.parametrize("seconds", [0, 0.0, -0.0])
    def test_no_time_at_all_is_frame_zero_at_any_rate(self, seconds: float, fps: int) -> None:
        assert seconds_to_frames(seconds, fps) == 0

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            (1, 24, 24),
            (2.0, 25, 50),
            (60, 30, 1800),
            (3600, 24, 86400),
            (0.5, 24, 12),
            (0.25, 24, 6),
            (1.5, 30, 45),
            (0.04, 25, 1),
            (0.001, 1000, 1),
            (10, 1, 10),
            (86400.0, 24, 2_073_600),
        ],
    )
    def test_a_whole_number_of_frames_converts_exactly(
        self, seconds: float, fps: int, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            # 10 fps: the tie sits at every x.x5 s, and each side of it is tried.
            (0.04, 10, 0),
            (0.05, 10, 1),
            (0.06, 10, 1),
            (0.14, 10, 1),
            (0.15, 10, 2),
            (0.16, 10, 2),
            (0.24, 10, 2),
            (0.25, 10, 3),
            (0.26, 10, 3),
            (0.34, 10, 3),
            (0.35, 10, 4),
            (0.36, 10, 4),
            (0.44, 10, 4),
            (0.45, 10, 5),
            # 1 fps: round() would send 0.5, 2.5 and 4.5 down to the even neighbour.
            (0.49, 1, 0),
            (0.5, 1, 1),
            (1.49, 1, 1),
            (1.5, 1, 2),
            (2.49, 1, 2),
            (2.5, 1, 3),
            (3.5, 1, 4),
            (4.5, 1, 5),
            # 24 fps: n / 48 s is half a frame; these are the n whose decimal is exact.
            (0.062, 24, 1),
            (0.0625, 24, 2),
            (0.187, 24, 4),
            (0.1875, 24, 5),
            (0.3125, 24, 8),
            (0.4374, 24, 10),
            (0.4375, 24, 11),
            (0.5625, 24, 14),
            (0.6875, 24, 17),
            (0.9375, 24, 23),
            # The same edge at other common rates.
            (0.02, 25, 1),
            (0.06, 25, 2),
            (0.18, 25, 5),
            (0.025, 60, 2),
            (0.075, 60, 5),
            (0.03125, 48, 2),
            (0.0004, 1000, 0),
            (0.0005, 1000, 1),
            (1e-7, 10_000_000, 1),
            (2.5e-5, 20_000, 1),
            (5e-324, 24, 0),
        ],
    )
    def test_a_half_frame_rounds_up_and_anything_under_it_rounds_down(
        self, seconds: float, fps: int, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            # In binary floats x * fps lands just under the half (0.58 * 25 is 14.499999999999998)
            # and a plain floor(x * fps + 0.5) goes down.
            (0.58, 25, 15),
            (1.14, 25, 29),
            (2.3, 25, 58),
            (0.29, 50, 15),
            (0.145, 100, 15),
            (4.1, 15, 62),
            (2.05, 30, 62),
            (8.45, 30, 254),
            (1.025, 60, 62),
            (4.225, 60, 254),
        ],
    )
    def test_a_half_frame_that_binary_floats_miss_still_rounds_up(
        self, seconds: float, fps: int, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            pytest.param(0.1 + 0.2, 10, 3, id="0.1+0.2"),
            pytest.param(0.1 + 0.2, 5, 2, id="0.1+0.2-at-a-tie"),
            pytest.param(0.7 + 0.1, 10, 8, id="0.7+0.1"),
            pytest.param(1.1 + 2.2, 10, 33, id="1.1+2.2"),
        ],
    )
    def test_a_float_with_a_long_repr_is_read_as_the_decimal_it_prints(
        self, seconds: float, fps: int, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"), [(3, 24, 72), (0, 24, 0), (1, 1, 1), (359_999, 24, 8_639_976)]
    )
    def test_an_int_counts_as_seconds(self, seconds: int, fps: int, frames: int) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            pytest.param(np.float64(0.35), 10, 4, id="numpy-float"),
            pytest.param(np.float64(2.5), 1, 3, id="numpy-float-tie"),
            pytest.param(Printed(0.58), 25, 15, id="float-subclass"),
            pytest.param(Printed(0.35), 10, 4, id="float-subclass-tie"),
            pytest.param(Counted(3), 24, 72, id="int-subclass"),
        ],
    )
    def test_a_subclass_converts_by_its_value_and_not_by_its_printed_form(
        self, seconds: float, fps: int, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, fps) == frames

    @pytest.mark.parametrize("seconds", [0.35, 0, -0.0, 2.5, np.float64(1.5), Counted(2)])
    def test_the_answer_is_a_plain_int(self, seconds: float) -> None:
        assert type(seconds_to_frames(seconds, 10)) is int

    @pytest.mark.parametrize("fps", [24, 25, 30, 60])
    @pytest.mark.parametrize("frames", [0, 1, 7, 23, 24, 1001, 86_400, 2_073_599, 8_639_999])
    def test_a_frame_count_over_the_rate_converts_back_to_itself(
        self, frames: int, fps: int
    ) -> None:
        assert seconds_to_frames(frames / fps, fps) == frames

    @pytest.mark.parametrize(
        ("seconds", "frames"),
        [(359_999.0, 8_639_976), (359_999, 8_639_976), (359_999.999, 8_640_000)],
    )
    def test_the_last_instants_below_100_hours_are_accepted(
        self, seconds: float, frames: int
    ) -> None:
        assert seconds_to_frames(seconds, 24) == frames

    def test_the_ceiling_is_on_the_seconds_so_the_frames_can_still_reach_it(self) -> None:
        frames = seconds_to_frames(359_999.99, 1)
        assert frames == 360_000
        with pytest.raises(ValueError, match="two-digit hour"):
            to_timecode(frames, 1)

    @pytest.mark.parametrize(
        "seconds",
        [
            CEILING_SECONDS,
            float(CEILING_SECONDS),
            360_000.00000000006,
            360_000.5,
            CEILING_SECONDS + 1,
            1e9,
            1e22,
            1e308,
            10**400,
        ],
    )
    def test_100_hours_or_more_are_refused(self, seconds: float) -> None:
        message = re.escape(f"{seconds!r} seconds do not fit a two-digit hour")
        with pytest.raises(ValueError, match=f"^{message}$"):
            seconds_to_frames(seconds, 24)

    @pytest.mark.parametrize("seconds", [float("nan"), float("inf"), float("-inf")])
    def test_a_value_that_is_no_finite_number_is_refused(self, seconds: float) -> None:
        message = re.escape(f"seconds must be finite, got {seconds!r}")
        with pytest.raises(ValueError, match=f"^{message}$"):
            seconds_to_frames(seconds, 24)

    @pytest.mark.parametrize(
        "seconds", [-1, -0.001, -1e-300, -5e-324, -CEILING_SECONDS, -(10**400)]
    )
    def test_a_negative_value_is_refused(self, seconds: float) -> None:
        message = re.escape(f"seconds cannot be negative, got {seconds!r}")
        with pytest.raises(ValueError, match=f"^{message}$"):
            seconds_to_frames(seconds, 24)

    @pytest.mark.parametrize("seconds", NOT_SECONDS)
    def test_anything_but_an_int_or_a_float_is_refused(self, seconds: object) -> None:
        message = re.escape(f"seconds must be an int or a float, got {seconds!r}")
        with pytest.raises(ValueError, match=f"^{message}$"):
            seconds_to_frames(seconds, 24)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", NOT_RATES)
    def test_only_a_whole_number_of_frames_per_second_is_accepted(self, fps: object) -> None:
        message = re.escape(f"fps must be a whole number of frames per second, got {fps!r}")
        with pytest.raises(ValueError, match=f"^{message}$"):
            seconds_to_frames(1.5, fps)  # type: ignore[arg-type]

    def test_a_bad_rate_is_refused_before_the_seconds_are_looked_at(self) -> None:
        with pytest.raises(ValueError, match="fps must be a whole number"):
            seconds_to_frames(-1.0, 0)

    def test_the_frame_rate_is_never_assumed(self) -> None:
        with pytest.raises(TypeError):
            seconds_to_frames(1.0)  # type: ignore[call-arg]
