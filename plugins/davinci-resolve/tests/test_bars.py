"""Bar counts and the length of whole-bar sections in milliseconds."""

from __future__ import annotations

import contextlib
import math
import re
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from dvrkit.bars import (
    chunk_durations_ms,
    require_count,
    require_list,
)

TOO_BIG = pytest.param(10**400, id="too-big-for-a-float")
NOT_WHOLE_SHOWN = [1.5, 2.0, "3", None, True, math.nan, math.inf, [1]]
NOT_WHOLE = [*NOT_WHOLE_SHOWN, TOO_BIG]
# Integers past a float, named in a refusal instead of printed digit by digit.
PAST_A_FLOAT = [10**400, -(10**400), 10**5000]
PAST = "an integer beyond the range of a float"
NOT_NUMBERS = [None, "1", True, math.nan, math.inf, -math.inf, [1.0], TOO_BIG]
# A count of bars, beats or lines is a whole number from 1 up that a float can still hold.
NOT_COUNTS = [0, -1, 2.5, 2.0, "4", None, True, math.nan, TOO_BIG]
# Text is a sequence of characters, and a set or an iterator has no order to count positions by.
NOT_LISTS = ["12", b"12", bytearray(b"12"), 5, None, {1: 2}, {1, 2}, iter([1]), 1.5]
HOSTILE: list[object] = [
    *(math.nan, math.inf, -math.inf, 1e308, -1e308, 5e-324, 10**308, -(10**308), 10**400),
    *(-(10**400), 0, -1, True, None, "1", b"1", [1], {}, 1j),
]


def refusing(name: str) -> str:
    """The complaint about a count called `name`, whichever way the count is wrong."""
    return rf"{re.escape(name)} (must be a whole number|is too large to measure with)"


class TestChunkDurations:
    def test_bars_become_milliseconds(self) -> None:
        # 120 BPM is exactly 2 s a bar.
        assert chunk_durations_ms([1, 2, 3], 120) == [2000, 4000, 6000]

    def test_each_section_is_rounded_on_its_own(self) -> None:
        assert chunk_durations_ms([2], 136.5) == [3516]

    @pytest.mark.parametrize(
        ("bpm", "bar_ms"),
        [(60, 4000), (90, 2667), (120, 2000), (128, 1875), (136.5, 1758), (140, 1714), (200, 1200)],
    )
    def test_the_length_of_a_bar_follows_the_tempo(self, bpm: float, bar_ms: int) -> None:
        assert chunk_durations_ms([1], bpm) == [bar_ms]

    @pytest.mark.parametrize(
        ("per_bar", "bar_ms"),
        [(1, 500), (2, 1000), (3, 1500), (4, 2000), (5, 2500), (6, 3000), (7, 3500)],
    )
    def test_a_bar_is_as_many_beats_as_the_meter_says(self, per_bar: int, bar_ms: int) -> None:
        assert chunk_durations_ms([1], 120, per_bar) == [bar_ms]

    def test_a_bar_has_four_beats_unless_told_otherwise(self) -> None:
        assert chunk_durations_ms([3], 90) == chunk_durations_ms([3], 90, 4)

    def test_a_length_midway_between_two_milliseconds_goes_to_the_even_one(self) -> None:
        # A 3/4 bar at 64 BPM lasts 2812.5 ms; 256 and 768 BPM leave 937.5 and 312.5 ms.
        assert chunk_durations_ms([1, 3], 64, 3) == [2812, 8438]
        assert chunk_durations_ms([1], 256) == [938]
        assert chunk_durations_ms([1], 768) == [312]

    def test_rounding_each_section_can_differ_from_rounding_the_whole(self) -> None:
        assert chunk_durations_ms([1, 1, 1], 136.5) == [1758, 1758, 1758]
        assert chunk_durations_ms([3], 136.5) == [5275]

    def test_the_lengths_come_back_in_the_order_of_the_sections(self) -> None:
        assert chunk_durations_ms([3, 1, 2], 120) == [6000, 2000, 4000]

    def test_a_section_may_be_very_long(self) -> None:
        assert chunk_durations_ms([10**6], 120) == [2 * 10**9]

    def test_a_tuple_of_sections_does_as_well_as_a_list(self) -> None:
        bars = (2, 3)
        assert chunk_durations_ms(bars, 120) == chunk_durations_ms(list(bars), 120)
        assert bars == (2, 3)

    def test_numpy_numbers_give_plain_integers(self) -> None:
        lengths = chunk_durations_ms([np.int64(2)], np.float32(120), np.int8(4))  # type: ignore[list-item,arg-type]
        assert lengths == [4000]
        assert type(lengths[0]) is int

    def test_an_empty_list_of_sections_is_refused(self) -> None:
        message = "bars_per_chunk must list at least one section"
        with pytest.raises(ValueError, match=re.escape(message)):
            chunk_durations_ms([], 120)

    @pytest.mark.parametrize("bars", NOT_COUNTS)
    def test_every_section_needs_a_whole_number_of_bars_of_at_least_one(self, bars: object) -> None:
        with pytest.raises(ValueError, match=refusing("bars_per_chunk[1]")):
            chunk_durations_ms([2, bars, 1], 120)  # type: ignore[list-item]

    @pytest.mark.parametrize("position", [0, 1, 2])
    def test_a_refused_section_is_named_by_its_place_in_the_list(self, position: int) -> None:
        bars = [2, 2, 2]
        bars[position] = 0
        with pytest.raises(ValueError, match=rf"bars_per_chunk\[{position}\] must be"):
            chunk_durations_ms(bars, 120)

    @pytest.mark.parametrize("bars", NOT_LISTS)
    def test_the_sections_must_come_in_a_list(self, bars: object) -> None:
        with pytest.raises(ValueError, match=r"bars_per_chunk must be a list or tuple"):
            chunk_durations_ms(bars, 120)  # type: ignore[arg-type]

    def test_a_range_of_bars_will_do(self) -> None:
        assert chunk_durations_ms(range(1, 4), 120) == [2000, 4000, 6000]

    @pytest.mark.parametrize("bpm", [0, -120, *NOT_NUMBERS])
    def test_a_tempo_that_is_no_positive_number_is_refused(self, bpm: object) -> None:
        with pytest.raises(ValueError, match=r"bpm must be"):
            chunk_durations_ms([1], bpm)  # type: ignore[arg-type]

    @pytest.mark.parametrize("beats", NOT_COUNTS)
    def test_a_bar_needs_a_whole_number_of_beats(self, beats: object) -> None:
        with pytest.raises(ValueError, match=refusing("beats_per_bar")):
            chunk_durations_ms([1], 120, beats)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("bars", "bpm", "position"),
        [([2, 10**308], 120, 1), ([1, 2], 1e-320, 0), ([2, 10**200], 1e-200, 1)],
        ids=["long-section", "slow-tempo", "both"],
    )
    def test_a_length_no_float_can_hold_is_refused(
        self, bars: list[int], bpm: float, position: int
    ) -> None:
        tempo = re.escape(repr(bpm))
        message = rf"bars_per_chunk\[{position}\] is too long to count in ms at {tempo} bpm"
        with pytest.raises(ValueError, match=message):
            chunk_durations_ms(bars, bpm)

    def test_so_many_beats_in_a_bar_that_a_length_overflows_are_refused(self) -> None:
        with pytest.raises(ValueError, match=r"bars_per_chunk\[0\] is too long to count in ms"):
            chunk_durations_ms([1], 120, 10**305)


class TestRequireList:
    @pytest.mark.parametrize("items", [[1, "a"], (1, "a"), range(3), []])
    def test_the_items_of_a_sequence_come_back_as_a_new_list(self, items: object) -> None:
        got = require_list(items, "things")
        assert got == list(items)  # type: ignore[call-overload]
        assert got is not items

    def test_changing_the_list_that_came_back_leaves_the_original_alone(self) -> None:
        original = [1, 2]
        require_list(original, "things").append(3)
        assert original == [1, 2]

    @pytest.mark.parametrize("value", NOT_LISTS)
    def test_text_and_anything_that_is_no_sequence_is_refused(self, value: object) -> None:
        message = f"things must be a list or tuple, got {value!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            require_list(value, "things")

    @pytest.mark.parametrize("value", PAST_A_FLOAT, ids=["+", "-", "5000"])
    def test_an_integer_past_a_float_is_named_not_printed(self, value: int) -> None:
        with pytest.raises(ValueError, match=f"^things must be a list or tuple, got {PAST}$"):
            require_list(value, "things")


class TestRequireCount:
    @pytest.mark.parametrize("value", [1, 2, 13, 10**6, 10**300])
    def test_a_count_is_a_whole_number_of_at_least_one(self, value: int) -> None:
        assert require_count(value, "bars") == value

    def test_numpy_integers_come_back_as_plain_integers(self) -> None:
        assert type(require_count(np.int64(3), "bars")) is int

    @pytest.mark.parametrize("value", [0, -1, 1.5, 2.0, "2", None, True, math.nan])
    def test_anything_else_is_refused_by_the_name_it_was_given(self, value: object) -> None:
        message = f"the bars must be a whole number, 1 or more, got {value!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            require_count(value, "the bars")

    @pytest.mark.parametrize("value", [10**400, 10**5000], ids=["400", "5000"])
    def test_a_count_no_float_can_hold_is_refused_by_name(self, value: int) -> None:
        message = f"the bars is too large to measure with, got {PAST}"
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            require_count(value, "the bars")


SWEPT_CALLS: dict[str, Callable[[Any], object]] = {
    "chunk_durations_ms(section)": lambda v: chunk_durations_ms([v], 120),
    "chunk_durations_ms(sections)": lambda v: chunk_durations_ms(v, 120),
    "chunk_durations_ms(bpm)": lambda v: chunk_durations_ms([1], v),
    "chunk_durations_ms(beats_per_bar)": lambda v: chunk_durations_ms([1], 120, v),
}


class TestHostileInput:
    @pytest.mark.parametrize("name", list(SWEPT_CALLS))
    @pytest.mark.parametrize(
        "value", HOSTILE, ids=[f"{index}-{type(v).__name__}" for index, v in enumerate(HOSTILE)]
    )
    def test_a_value_beyond_reason_is_answered_or_refused_but_never_a_crash(
        self, name: str, value: object
    ) -> None:
        # Any answer will do; what counts is that ValueError is the only error that can come out.
        with contextlib.suppress(ValueError):
            SWEPT_CALLS[name](value)
